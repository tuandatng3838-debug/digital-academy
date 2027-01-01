"""DA037 opt-in subscription boundary and network-free LMS push delivery."""

import base64
import binascii
import re
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from time import time_ns
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import BigInteger, CheckConstraint, Column, ForeignKey, Index, String, Table, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.core import Config, Principal, get_db, get_principal, identity, metadata, new_id, users, utcnow
from app.modules.work import _notification_data, _z, notifications

_LMS_ROLES = ("admin", "teacher", "student")
_DELIVERY_TITLE = "Digital Academy"
_DELIVERY_BODY = "Bạn có thông báo mới."
_BATCH_SIZE = 100
_URL_CHARS = re.compile(r"[A-Za-z0-9_-]+")
_VENDOR_PATHS = {
    "fcm.googleapis.com": re.compile(r"/(?:fcm/send|wp)/[A-Za-z0-9_:-]+"),
    "updates.push.services.mozilla.com": re.compile(r"/wpush/v2/[A-Za-z0-9_-]+"),
    "web.push.apple.com": re.compile(r"/[A-Za-z0-9_-]+"),
}

push_subscriptions = Table(
    "push_subscriptions", metadata,
    Column("id", String(36), primary_key=True),
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("endpoint_digest", String(64), nullable=False, unique=True),
    Column("opted_in_at", String(40), nullable=False),
    Column("expiration_ms", BigInteger),
    Index("ix_push_subscriptions_owner", "owner_id"),
)
push_deliveries = Table(
    "push_deliveries", metadata,
    Column("subscription_id", ForeignKey("push_subscriptions.id", ondelete="CASCADE"), primary_key=True),
    Column("notification_id", ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True),
    Column("outcome", String(16), nullable=False),
    Column("processed_at", String(40), nullable=False),
    CheckConstraint("outcome IN ('mock_sent', 'suppressed')", name="ck_push_deliveries_outcome"),
)


def _valid_key(value: str, size: int, *, public: bool = False) -> bool:
    if len(value) != (size * 8 + 5) // 6 or not _URL_CHARS.fullmatch(value):
        return False
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, binascii.Error):
        return False
    canonical = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return len(raw) == size and value == canonical and (not public or raw[0] == 4)


@dataclass(frozen=True, slots=True)
class PushPolicy:
    public_key: str

    def __post_init__(self):
        if not _valid_key(self.public_key, 65, public=True):
            raise ValueError("Invalid Web Push public key format.")


def policy_from_env(profile: str, demo: bool, env: Mapping[str, str]) -> PushPolicy | None:
    mode = env.get("ACADEMY_PUSH_MODE", "disabled")
    if mode == "disabled":
        return None
    if mode != "mock" or profile != "lms" or not demo:
        raise ValueError("Web Push mock mode requires the LMS demo profile.")
    return PushPolicy(env.get("ACADEMY_PUSH_PUBLIC_KEY", ""))


def _is_enabled(config: Config, policy: PushPolicy | None) -> bool:
    return isinstance(policy, PushPolicy) and config.profile == "lms" and config.demo


def _endpoint_digest(value: SecretStr) -> str:
    endpoint = value.get_secret_value()
    try:
        url = urlsplit(endpoint)
    except ValueError:
        raise HTTPException(422, "Invalid push endpoint.") from None
    allowed = _VENDOR_PATHS.get(url.netloc)
    # Compare with the canonical spelling to reject parser normalization, query strings and fragments.
    if allowed is None or not allowed.fullmatch(url.path) or endpoint != f"https://{url.netloc}{url.path}":
        raise HTTPException(422, "Invalid push endpoint.")
    return sha256(endpoint.encode("ascii")).hexdigest()


class BrowserKeys(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    p256dh: SecretStr = Field(min_length=87, max_length=87)
    auth: SecretStr = Field(min_length=22, max_length=22)


class EndpointBody(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    endpoint: SecretStr = Field(min_length=1, max_length=2048)


class BrowserSubscription(EndpointBody):
    expiration_ms: int | None = Field(
        default=None, alias="expirationTime", strict=True, ge=0, le=253402300799999,
    )
    keys: BrowserKeys


class PushRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validated(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Invalid push request.") from None

        return validated


router = APIRouter(prefix="/api/push", route_class=PushRoute)
Db = Annotated[Connection, Depends(get_db)]
Actor = Annotated[Principal, Depends(get_principal)]


@router.get("/config")
def push_config(request: Request, principal: Actor):
    policy = getattr(request.app.state, "push_policy", None)
    enabled = principal.profile == "lms" and _is_enabled(request.app.state.config, policy)
    return {"enabled": enabled, "public_key": policy.public_key if enabled else None}


@router.post("/subscriptions")
def subscribe(body: BrowserSubscription, request: Request, db: Db, principal: Actor):
    policy = getattr(request.app.state, "push_policy", None)
    if principal.profile != "lms" or not _is_enabled(request.app.state.config, policy):
        raise HTTPException(404, "Web Push unavailable.")
    if not (
        _valid_key(body.keys.p256dh.get_secret_value(), 65, public=True)
        and _valid_key(body.keys.auth.get_secret_value(), 16)
    ):
        raise HTTPException(422, "Invalid push subscription keys.")
    if body.expiration_ms is not None and body.expiration_ms <= time_ns() // 1_000_000:
        raise HTTPException(422, "Push subscription expired.")

    endpoint_digest = _endpoint_digest(body.endpoint)
    insert_once = sqlite_insert if db.dialect.name == "sqlite" else postgres_insert
    statement = insert_once(push_subscriptions).values(
        id=new_id(), owner_id=principal.user_id, endpoint_digest=endpoint_digest,
        opted_in_at=_z(utcnow()), expiration_ms=body.expiration_ms,
    )
    existing = push_subscriptions.c
    row_id = db.scalar(
        statement.on_conflict_do_update(
            index_elements=[existing.endpoint_digest],
            set_={"expiration_ms": statement.excluded.expiration_ms},
            where=existing.owner_id == principal.user_id,
        ).returning(existing.id)
    )
    if row_id is None:
        raise HTTPException(409, "Push subscription unavailable.")
    return {"id": row_id}


@router.delete("/subscriptions", status_code=204)
def unsubscribe(body: EndpointBody, db: Db, principal: Actor):
    # Allow an LMS owner to delete their opt-in after the operator disables the feature.
    if principal.profile != "lms":
        raise HTTPException(404, "Web Push unavailable.")
    db.execute(delete(push_subscriptions).where(
        push_subscriptions.c.endpoint_digest == _endpoint_digest(body.endpoint),
        push_subscriptions.c.owner_id == principal.user_id,
    ))
    return Response(status_code=204)


@dataclass(frozen=True, slots=True)
class MockDelivery:
    subscription_id: str
    title: str = _DELIVERY_TITLE
    body: str = _DELIVERY_BODY


def deliver_pending_push(
    engine: Engine, config: Config, *, policy: PushPolicy | None = None,
) -> tuple[MockDelivery, ...]:
    """Stage mock results for committed, visible unread notifications; this function has no transport."""
    if not _is_enabled(config, policy):
        return ()

    results: list[MockDelivery] = []
    with engine.begin() as db:
        binding = db.execute(
            select(identity.c.profile, identity.c.deployment_id).where(identity.c.key == "instance")
        ).one_or_none()
        if binding != ("lms", config.deployment_id):
            raise RuntimeError("Push delivery requires the configured LMS deployment.")

        sub = push_subscriptions.c
        notice = notifications.c
        processed = push_deliveries.c
        already_processed = select(1).where(
            processed.subscription_id == sub.id, processed.notification_id == notice.id,
        ).exists()
        pending = (
            select(notifications, sub.id.label("subscription_id"), users.c.role)
            .select_from(
                push_subscriptions.join(notifications, notice.recipient_id == sub.owner_id)
                .join(users, users.c.id == sub.owner_id)
            )
            .where(
                users.c.active.is_(True), users.c.role.in_(_LMS_ROLES),
                notice.read_at.is_(None), notice.created_at > sub.opted_in_at,
                or_(sub.expiration_ms.is_(None), sub.expiration_ms > time_ns() // 1_000_000),
                ~already_processed,
            )
            .order_by(notice.created_at, notice.id, sub.id)
            .limit(_BATCH_SIZE)
            .with_for_update(of=push_subscriptions, skip_locked=True)
        )
        insert_once = sqlite_insert if db.dialect.name == "sqlite" else postgres_insert
        for row in db.execute(pending).mappings().all():
            recipient = Principal(row["recipient_id"], row["role"], "lms", config.deployment_id, "")
            visible = _notification_data(db, recipient, row, None) is not None
            claimed = db.scalar(insert_once(push_deliveries).values(
                subscription_id=row["subscription_id"], notification_id=row["id"],
                outcome="mock_sent" if visible else "suppressed", processed_at=_z(utcnow()),
            ).on_conflict_do_nothing(index_elements=["subscription_id", "notification_id"])
                .returning(processed.subscription_id))
            if visible and claimed is not None:
                results.append(MockDelivery(claimed))
    return tuple(results)
