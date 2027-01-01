"""Explicitly enabled LMS Web Push. The default policy performs no vendor requests."""

import base64
import ipaddress
import json
import os
import re
import socket
import ssl
import stat
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import digest
from http.client import HTTPSConnection
from time import time_ns
from types import SimpleNamespace
from typing import Callable
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import BigInteger, Column, ForeignKey, Index, LargeBinary, String, Table, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core import Principal, identity, metadata, new_id, users, utcnow
from app.modules.push import Actor, BrowserSubscription, Db, PushRoute, _endpoint_digest, _valid_key
from app.modules.work import _notification_data, _z, notifications

_ROLE = ("admin", "teacher", "student")
_CONTACT = re.compile(r"mailto:[A-Za-z0-9._+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PAYLOAD = json.dumps({"title": "Digital Academy", "body": "Bạn có thông báo mới."}, ensure_ascii=False)
_BATCH_SIZE = 16

live_subscriptions = Table(
    "push_live_subscriptions", metadata,
    Column("id", String(36), primary_key=True),
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("fingerprint", String(64), nullable=False, unique=True),
    Column("vapid_key_id", String(64), nullable=False),
    Column("sealed", LargeBinary, nullable=False),
    Column("opted_in_at", String(40), nullable=False),
    Column("expiration_ms", BigInteger),
    Index("ix_push_live_subscriptions_owner", "owner_id"),
)
live_claims = Table(
    "push_live_claims", metadata,
    Column("subscription_id", ForeignKey("push_live_subscriptions.id", ondelete="CASCADE"), primary_key=True),
    Column("notification_id", ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True),
    Column("claimed_at", String(40), nullable=False),
)


@dataclass(frozen=True, slots=True)
class LivePolicy:
    deployment_id: str
    origin: str
    public_key: str
    key_id: str
    contact: str = field(repr=False)
    vapid: object = field(repr=False)
    cipher: object = field(repr=False)
    fingerprint_key: bytes = field(repr=False)


def _read_secret(path: str) -> bytes:
    if not os.path.isabs(path):
        raise ValueError("Use an absolute secret file path.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid not in {0, os.geteuid()} or info.st_mode & 0o077:
            raise ValueError("Secret file must be private and owned by the service or root.")
        data = file.read(8193)
    if not 0 < len(data) <= 8192:
        raise ValueError("Invalid secret file size.")
    return data


def _production_lms(config) -> bool:
    origin = urlsplit(config.origin)
    return (
        config.profile == "lms" and not config.demo and config.cookie_secure
        and origin.scheme == "https" and bool(origin.hostname)
    )


def live_policy_from_env(config, env) -> LivePolicy | None:
    if env.get("ACADEMY_LIVE_PUSH", "0") == "0":
        return None
    if (
        env.get("ACADEMY_LIVE_PUSH") != "1"
        or env.get("ACADEMY_LIVE_PUSH_EGRESS_APPROVED") != "1"
        or not _production_lms(config)
    ):
        raise ValueError("Live Web Push requires authorized HTTPS LMS production egress.")

    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from py_vapid import Vapid
        from pywebpush import webpush  # Verify the optional sender is installed before enabling policy.

        contact = env.get("ACADEMY_LIVE_PUSH_CONTACT", "")
        if len(contact) > 256 or _CONTACT.fullmatch(contact) is None:
            raise ValueError("Invalid contact.")
        private = serialization.load_pem_private_key(
            _read_secret(env["ACADEMY_LIVE_PUSH_VAPID_FILE"]), password=None,
        )
        master = _read_secret(env["ACADEMY_LIVE_PUSH_ENCRYPTION_FILE"])
        if not isinstance(private, ec.EllipticCurvePrivateKey) or not isinstance(private.curve, ec.SECP256R1):
            raise ValueError("VAPID requires a P-256 key.")
        if len(master) != 32:
            raise ValueError("Expected a 32-byte encryption key.")
        key_material = HKDF(
            algorithm=hashes.SHA256(), length=64, salt=None,
            info=("digital-academy:web-push:v1:" + config.deployment_id).encode(),
        ).derive(master)
        public = private.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
        )
        return LivePolicy(
            config.deployment_id, config.origin, base64.urlsafe_b64encode(public).decode().rstrip("="),
            sha256(public).hexdigest(), contact, Vapid(private_key=private),
            AESGCM(key_material[:32]), key_material[32:],
        )
    except Exception:
        raise ValueError("Live Web Push configuration or optional dependencies are unavailable.") from None


def _current_policy(config, policy) -> bool:
    return (
        isinstance(policy, LivePolicy) and _production_lms(config)
        and (policy.deployment_id, policy.origin) == (config.deployment_id, config.origin)
    )


def _aad(policy: LivePolicy, row_id: str, owner: str, fingerprint: str) -> bytes:
    return json.dumps([policy.deployment_id, policy.key_id, row_id, owner, fingerprint]).encode()


router = APIRouter(prefix="/api/push/live", route_class=PushRoute)


@router.get("/config")
def config_view(request: Request, principal: Actor):
    policy = getattr(request.app.state, "live_push_policy", None)
    enabled = principal.profile == "lms" and _current_policy(request.app.state.config, policy)
    return {"enabled": enabled, "public_key": policy.public_key if enabled else None}


@router.post("/subscriptions", status_code=201)
def subscribe(body: BrowserSubscription, request: Request, db: Db, principal: Actor):
    policy = getattr(request.app.state, "live_push_policy", None)
    if principal.profile != "lms" or not _current_policy(request.app.state.config, policy):
        raise HTTPException(404, "Live push unavailable.")
    if body.expiration_ms is not None and body.expiration_ms <= time_ns() // 1_000_000:
        raise HTTPException(422, "Push subscription expired.")
    endpoint_digest = _endpoint_digest(body.endpoint)
    p256dh, auth = body.keys.p256dh.get_secret_value(), body.keys.auth.get_secret_value()
    if not (_valid_key(p256dh, 65, public=True) and _valid_key(auth, 16)):
        raise HTTPException(422, "Invalid push subscription keys.")
    # A format-correct but invalid browser point must not enter the delivery queue.
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), base64.urlsafe_b64decode(p256dh + "="))
    except ValueError:
        raise HTTPException(422, "Invalid push subscription keys.") from None

    fingerprint = digest(policy.fingerprint_key, endpoint_digest.encode("ascii"), "sha256").hex()
    sub = live_subscriptions.c
    old = db.execute(
        select(sub.id, sub.owner_id).where(sub.fingerprint == fingerprint).with_for_update()
    ).one_or_none()
    if old is not None and old.owner_id != principal.user_id:
        raise HTTPException(409, "Push subscription unavailable.")
    row_id = old.id if old is not None else new_id()
    clear = json.dumps({"endpoint": body.endpoint.get_secret_value(), "keys": {"p256dh": p256dh, "auth": auth}})
    nonce = os.urandom(12)
    sealed = nonce + policy.cipher.encrypt(nonce, clear.encode(), _aad(policy, row_id, principal.user_id, fingerprint))
    values = dict(sealed=sealed, vapid_key_id=policy.key_id, opted_in_at=_z(utcnow()), expiration_ms=body.expiration_ms)
    if old is None:
        insert_once = sqlite_insert if db.dialect.name == "sqlite" else postgres_insert
        result = db.scalar(insert_once(live_subscriptions).values(
            id=row_id, owner_id=principal.user_id, fingerprint=fingerprint, **values,
        ).on_conflict_do_nothing(index_elements=[sub.fingerprint]).returning(sub.id))
        if result is None:
            raise HTTPException(409, "Push subscription unavailable.")
    else:
        db.execute(live_subscriptions.update().where(sub.id == row_id, sub.owner_id == principal.user_id).values(**values))
    return {"id": row_id}


@router.delete("/subscriptions/{subscription_id}", status_code=204)
def unsubscribe(subscription_id: UUID, db: Db, principal: Actor):
    if principal.profile != "lms":
        raise HTTPException(404, "Live push unavailable.")
    db.execute(delete(live_subscriptions).where(
        live_subscriptions.c.id == str(subscription_id), live_subscriptions.c.owner_id == principal.user_id,
    ))
    return Response(status_code=204)


class _DirectHTTPS(HTTPSConnection):
    def __init__(self, host: str, address: str, timeout: float):
        self._tls = ssl.create_default_context()
        self._tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self._address = address
        super().__init__(host, port=443, timeout=timeout, context=self._tls)

    def connect(self):
        wire = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            wire.settimeout(self.timeout)
            wire.connect((self._address, 443))
            self.sock = self._tls.wrap_socket(wire, server_hostname=self.host)
        except BaseException:
            wire.close()
            raise


class _PinnedPost:
    """Supply pywebpush's POST interface without redirects, proxies or debug URL logging."""

    def post(self, endpoint, *, data, headers, timeout):
        from pydantic import SecretStr

        _endpoint_digest(SecretStr(endpoint))
        url = urlsplit(endpoint)
        records = socket.getaddrinfo(url.hostname, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
        addresses = [ipaddress.IPv4Address(record[4][0]) for record in records]
        if not addresses or any(
            not address.is_global or address.is_multicast or address.is_reserved for address in addresses
        ):
            raise ValueError("Push destination is outside the outbound policy.")
        connection = _DirectHTTPS(url.hostname, str(addresses[0]), timeout)
        try:
            connection.request("POST", url.path, body=data, headers={**headers, "Host": url.hostname})
            with connection.getresponse() as response:
                # Never collect the vendor response body or Location header.
                return SimpleNamespace(status_code=response.status, reason="", text="", headers={})
        finally:
            connection.close()


def _send(policy: LivePolicy, subscription: dict) -> int:
    from pywebpush import WebPushException, webpush

    try:
        response = webpush(
            subscription_info=subscription, data=_PAYLOAD, vapid_private_key=policy.vapid,
            vapid_claims={"sub": policy.contact}, requests_session=_PinnedPost(),
            content_encoding="aes128gcm", ttl=60, timeout=5, verbose=False,
            headers={"Topic": "academy-notice", "Urgency": "low"},
        )
    except WebPushException as exc:
        # The upstream error can contain capability URLs or response bodies.
        return exc.status_code or 0
    except Exception:
        return 0
    return response.status_code


def _eligible(policy: LivePolicy):
    sub, notice = live_subscriptions.c, notifications.c
    return (
        select(notifications, sub.id.label("subscription_id"), sub.fingerprint, sub.sealed, users.c.role)
        .select_from(
            live_subscriptions.join(notifications, notice.recipient_id == sub.owner_id)
            .join(users, users.c.id == sub.owner_id)
        )
        .where(
            sub.vapid_key_id == policy.key_id, notice.read_at.is_(None),
            notice.created_at > sub.opted_in_at, users.c.active.is_(True), users.c.role.in_(_ROLE),
            or_(sub.expiration_ms.is_(None), sub.expiration_ms > time_ns() // 1_000_000),
        )
    )


def _claim_batch(engine, policy: LivePolicy) -> list[tuple[str, str]]:
    sub, notice, claim = live_subscriptions.c, notifications.c, live_claims.c
    with engine.begin() as db:
        binding = db.execute(
            select(identity.c.profile, identity.c.deployment_id).where(identity.c.key == "instance")
        ).one_or_none()
        if binding != ("lms", policy.deployment_id):
            raise RuntimeError("Live push requires the configured LMS database.")
        processed = select(1).where(claim.subscription_id == sub.id, claim.notification_id == notice.id).exists()
        pending = (
            _eligible(policy).with_only_columns(sub.id, notice.id)
            .where(~processed).order_by(notice.created_at, notice.id, sub.id).limit(_BATCH_SIZE)
            .with_for_update(of=live_subscriptions, skip_locked=True)
        )
        insert_once = sqlite_insert if db.dialect.name == "sqlite" else postgres_insert
        claimed = []
        for subscription_id, notification_id in db.execute(pending).all():
            written = db.scalar(insert_once(live_claims).values(
                subscription_id=subscription_id, notification_id=notification_id, claimed_at=_z(utcnow()),
            ).on_conflict_do_nothing(index_elements=[claim.subscription_id, claim.notification_id])
                .returning(claim.subscription_id))
            if written is not None:
                claimed.append((subscription_id, notification_id))
    return claimed


def deliver_pending_live_push(
    engine, config, *, policy: LivePolicy | None = None,
    sender: Callable[[LivePolicy, dict], int] | None = None,
) -> int:
    """Claim once before delivery, then recheck the account, opt-in and source."""
    if not _current_policy(config, policy):
        return 0
    if sender is None and engine.dialect.name != "postgresql":
        return 0
    send = _send if sender is None else sender

    from cryptography.exceptions import InvalidTag

    delivered = 0
    for subscription_id, notification_id in _claim_batch(engine, policy):
        with engine.begin() as db:
            row = db.execute(
                _eligible(policy)
                .where(live_subscriptions.c.id == subscription_id, notifications.c.id == notification_id)
                .with_for_update(of=(live_subscriptions, users))
            ).mappings().one_or_none()
            if row is None:
                continue
            actor = Principal(row["recipient_id"], row["role"], "lms", policy.deployment_id, "")
            if _notification_data(db, actor, row, None) is None:
                continue
            sealed = row["sealed"]
            try:
                clear = policy.cipher.decrypt(
                    sealed[:12], sealed[12:], _aad(policy, subscription_id, actor.user_id, row["fingerprint"]),
                )
                subscription = json.loads(clear)
            except (InvalidTag, ValueError):
                continue
            status = send(policy, subscription)
            if status in {404, 410}:
                db.execute(delete(live_subscriptions).where(live_subscriptions.c.id == subscription_id))
            elif status in {200, 201, 202}:
                delivered += 1
    return delivered
