"""Admin account lifecycle and one-time password enrollment."""

from datetime import datetime, timedelta, timezone
import secrets
import time

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, ForeignKey, String, Table, delete, select, update

from app.core import (
    check_origin,
    get_db,
    get_principal,
    metadata,
    sessions,
    token_digest,
    users,
    utcnow,
)

router = APIRouter(prefix="/api")
password_hasher = PasswordHasher()

enrollments = Table(
    "account_enrollments",
    metadata,
    Column("digest", String(64), primary_key=True),
    Column("user_id", String(36), ForeignKey("users.id"), nullable=False),
    Column("expires_at", String(40), nullable=False),
)


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AccountStatus(StrictBody):
    active: bool = Field(strict=True)


class Activate(StrictBody):
    code: str = Field(min_length=43, max_length=43)
    password: str = Field(min_length=10, max_length=512, repr=False)


def _admin(principal):
    if principal.role != "admin":
        raise HTTPException(403, "Forbidden")


def _target(db, principal, user_id):
    # This lock is held until get_db's transaction commits.
    row = db.execute(
        select(users).where(users.c.id == user_id).with_for_update()
    ).mappings().first()
    if row is None:
        raise HTTPException(404, "Not found")

    roles = {"staff"} if principal.profile == "office" else {"teacher", "student"}
    # Protect all admin accounts, including self, from this lifecycle API.
    if row["role"] not in roles:
        raise HTTPException(403, "Forbidden")
    return row


@router.get("/directory/admin/users")
def admin_users(response: Response, db=Depends(get_db), principal=Depends(get_principal)):
    _admin(principal)
    response.headers["Cache-Control"] = "no-store"
    rows = db.execute(
        select(
            users.c.id, users.c.username, users.c.display_name,
            users.c.role, users.c.active,
        ).order_by(users.c.id).limit(500)
    ).mappings()
    return [dict(row) for row in rows]


@router.patch("/directory/users/{user_id}")
def set_active(
    user_id: str,
    body: AccountStatus,
    response: Response,
    db=Depends(get_db),
    principal=Depends(get_principal),
):
    _admin(principal)
    target = _target(db, principal, user_id)
    db.execute(update(users).where(users.c.id == target["id"]).values(active=body.active))
    if not body.active:
        db.execute(delete(sessions).where(sessions.c.user_id == target["id"]))
        db.execute(delete(enrollments).where(enrollments.c.user_id == target["id"]))
    response.headers["Cache-Control"] = "no-store"
    return {
        "id": target["id"],
        "username": target["username"],
        "display_name": target["display_name"],
        "role": target["role"],
        "active": body.active,
    }


@router.post("/directory/users/{user_id}/enrollment")
def issue_enrollment(
    user_id: str,
    response: Response,
    db=Depends(get_db),
    principal=Depends(get_principal),
):
    _admin(principal)
    target = _target(db, principal, user_id)
    if not target["active"]:
        raise HTTPException(409, "Account unavailable")

    # A reset revokes existing sessions and invalidates earlier codes.
    db.execute(delete(sessions).where(sessions.c.user_id == target["id"]))
    db.execute(delete(enrollments).where(enrollments.c.user_id == target["id"]))
    db.execute(update(users).where(users.c.id == target["id"]).values(password_hash=None))

    raw = secrets.token_urlsafe(32)  # 43 URL-safe characters
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    db.execute(enrollments.insert().values(
        digest=token_digest(raw),
        user_id=target["id"],
        expires_at=expiry,
    ))
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {"code": raw, "expires_at": expiry}


@router.post("/auth/activate")
def activate(
    body: Activate,
    request: Request,
    response: Response,
    db=Depends(get_db),
):
    check_origin(request)

    # Reuse the existing in-process login limiter, keyed only by peer and a
    # fixed operation label; never use the code as a log or limiter key.
    peer = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with request.app.state.login_lock:
        limiter = request.app.state.login_attempts
        for old, queue in list(limiter.items()):
            if not queue or queue[-1] < now - 60: del limiter[old]
        if len(limiter) >= 4096 and (peer, "__activation__") not in limiter:
            raise HTTPException(429, "Try later")
        attempts = limiter[(peer, "__activation__")]
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 8:
            raise HTTPException(429, "Try later", headers={"Retry-After": "60"})
        attempts.append(now)

    digest = token_digest(body.code)
    # Read entry then lock user, matching admin lock order; consume atomically below.
    entry = db.execute(select(enrollments).where(
        enrollments.c.digest == digest
    )).mappings().first()
    if entry is None or entry["expires_at"] <= utcnow():
        raise HTTPException(400, "Invalid or expired activation")

    user = db.execute(select(users).where(
        users.c.id == entry["user_id"]
    ).with_for_update()).mappings().first()
    roles = (
        {"staff"} if request.app.state.config.profile == "office"
        else {"teacher", "student"}
    )
    if user is None or not user["active"] or user["role"] not in roles:
        raise HTTPException(400, "Invalid or expired activation")

    # Atomic conditional delete prevents replay; rollback restores it on error.
    consumed = db.execute(delete(enrollments).where(
        enrollments.c.digest == digest,
        enrollments.c.expires_at > utcnow(),
    ))
    if consumed.rowcount != 1:
        raise HTTPException(400, "Invalid or expired activation")

    db.execute(update(users).where(users.c.id == user["id"]).values(
        password_hash=password_hasher.hash(body.password)
    ))
    db.execute(delete(sessions).where(sessions.c.user_id == user["id"]))
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {"activated": True}
