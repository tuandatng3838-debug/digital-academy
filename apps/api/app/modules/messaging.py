import asyncio
from collections import defaultdict
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Column, ForeignKey, Index, String, Table, Text, and_, func, or_, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.core import (
    Principal,
    get_db,
    get_principal,
    groups,
    memberships,
    metadata,
    new_id,
    users,
    utcnow,
)

router = APIRouter(prefix="/api")

conversations = Table(
    "chat_conversations", metadata,
    Column("id", String(36), primary_key=True),
    Column("title", String(120), nullable=False),
    Column("created_at", String(40), nullable=False),
)
conversation_members = Table(
    "chat_members", metadata,
    Column("conversation_id", ForeignKey("chat_conversations.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Index("ix_chat_members_user", "user_id", "conversation_id"),
)
messages = Table(
    "chat_messages", metadata,
    Column("id", String(36), primary_key=True),
    Column("conversation_id", ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False),
    Column("sender_id", ForeignKey("users.id"), nullable=False),
    Column("text", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    Index("ix_chat_messages_history", "conversation_id", "created_at", "id"),
)

_ROLES = {"office": ("admin", "staff"), "lms": ("admin", "teacher", "student")}
_SOCKET_POLL_SECONDS = 0.5
_SOCKET_SEND_SECONDS = 2
_SOCKET_CAPACITY = 64


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    member_ids: list[UUID] = Field(min_length=1, max_length=99)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        title = value.strip()
        if not title or "\x00" in title:
            raise ValueError("Invalid title")
        return title


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=10000)

    @field_validator("text")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Invalid message")
        return value


def _account_is_active(account, principal: Principal):
    return and_(
        account.c.active.is_(True),
        account.c.role.in_(_ROLES.get(principal.profile, ())),
    )


def _caller_is_active(principal: Principal):
    return and_(
        users.c.id == principal.user_id,
        users.c.role == principal.role,
        _account_is_active(users, principal),
    )


def _conversation_access(principal: Principal):
    participant = (
        select(1)
        .select_from(conversation_members.join(users))
        .where(
            conversation_members.c.conversation_id == conversations.c.id,
            _caller_is_active(principal),
        )
        .correlate(conversations)
        .exists()
    )
    if principal.profile != "lms":
        return participant

    # A course qualifies only when it covers every active participant.
    learner = memberships.alias("chat_course_learner")
    candidate = memberships.alias("chat_course_candidate")
    roster = conversation_members.alias("chat_roster")
    account = users.alias("chat_roster_account")
    enrolled = (
        select(1).select_from(learner)
        .where(learner.c.group_id == candidate.c.group_id, learner.c.user_id == roster.c.user_id)
        .correlate(candidate, roster)
        .exists()
    )
    missing = (
        select(1).select_from(roster.join(account, roster.c.user_id == account.c.id))
        .where(
            roster.c.conversation_id == conversations.c.id,
            or_(~_account_is_active(account, principal), ~enrolled),
        )
        .correlate(conversations, candidate)
        .exists()
    )
    common_course = (
        select(1).select_from(candidate.join(groups, groups.c.id == candidate.c.group_id))
        .where(candidate.c.user_id == principal.user_id, groups.c.kind == "course", ~missing)
        .correlate(conversations)
        .exists()
    )
    return and_(participant, common_course)


def can_access_conversation(db: Connection, principal: Principal, conversation_id: str) -> bool:
    """Check current access for messaging, file and AI callers in their transaction."""
    return db.scalar(
        select(conversations.c.id)
        .where(conversations.c.id == conversation_id, _conversation_access(principal))
    ) is not None


def _require_access(db: Connection, principal: Principal, conversation_id: str) -> None:
    if not can_access_conversation(db, principal, conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")


@router.get("/conversations")
def list_conversations(
    db: Connection = Depends(get_db), principal: Principal = Depends(get_principal),
):
    rows = [
        dict(row)
        for row in db.execute(
            select(conversations)
            .where(_conversation_access(principal))
            .order_by(conversations.c.created_at.desc(), conversations.c.id.desc())
        ).mappings()
    ]
    members_by_conversation = defaultdict(list)
    if rows:
        for conversation_id, member_id in db.execute(
            select(conversation_members.c.conversation_id, conversation_members.c.user_id)
            .join(conversations)
            .where(
                conversation_members.c.conversation_id.in_([row["id"] for row in rows]),
                _conversation_access(principal),
            )
            .order_by(conversation_members.c.user_id)
        ):
            members_by_conversation[conversation_id].append(member_id)
    return [
        dict(row, member_ids=members_by_conversation[row["id"]])
        for row in rows if row["id"] in members_by_conversation
    ]


@router.post("/conversations", status_code=201)
def create_conversation(
    body: ConversationCreate,
    db: Connection = Depends(get_db), principal: Principal = Depends(get_principal),
):
    member_ids = sorted({str(member_id) for member_id in body.member_ids} | {principal.user_id})
    if len(member_ids) < 2:
        raise HTTPException(status_code=422, detail="Select at least one other participant")

    active_ids = set(db.scalars(
        select(users.c.id).where(users.c.id.in_(member_ids), _account_is_active(users, principal))
    ))
    if active_ids != set(member_ids) or db.scalar(select(users.c.id).where(_caller_is_active(principal))) is None:
        raise HTTPException(status_code=404, detail="Participant not found")

    if principal.profile == "lms":
        common_course = db.scalar(
            select(memberships.c.group_id).join(groups)
            .where(groups.c.kind == "course", memberships.c.user_id.in_(member_ids))
            .group_by(memberships.c.group_id)
            .having(func.count() == len(member_ids)).limit(1)
        )
        if common_course is None:
            raise HTTPException(status_code=404, detail="Participant not found")

    conversation = {"id": new_id(), "title": body.title, "created_at": utcnow()}
    db.execute(conversations.insert(), conversation)
    db.execute(conversation_members.insert(), [
        {"conversation_id": conversation["id"], "user_id": member_id} for member_id in member_ids
    ])
    return dict(conversation, member_ids=member_ids)


@router.get("/conversations/{id}/messages")
def list_messages(
    id: UUID,
    db: Connection = Depends(get_db), principal: Principal = Depends(get_principal),
):
    conversation_id = str(id)
    _require_access(db, principal, conversation_id)
    return [
        dict(row)
        for row in db.execute(
            select(messages.c.id, messages.c.text, messages.c.sender_id,
                   users.c.display_name.label("sender_name"), messages.c.created_at)
            .select_from(messages.join(users).join(conversations))
            .where(messages.c.conversation_id == conversation_id, _conversation_access(principal))
            .order_by(messages.c.created_at, messages.c.id)
        ).mappings()
    ]


@router.post("/conversations/{id}/messages", status_code=201)
def send_message(
    id: UUID, body: MessageCreate,
    db: Connection = Depends(get_db), principal: Principal = Depends(get_principal),
):
    conversation_id = str(id)
    _require_access(db, principal, conversation_id)
    sender_name = db.scalar(select(users.c.display_name).where(_caller_is_active(principal)))
    if sender_name is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    message = {
        "id": new_id(), "text": body.text, "sender_id": principal.user_id, "created_at": utcnow(),
    }
    db.execute(messages.insert(), dict(message, conversation_id=conversation_id))
    return dict(message, sender_name=sender_name)


def _socket_snapshot(request: Request, conversation_id: str) -> tuple[Principal, int] | None:
    # Each check gets a fresh connection. It observes committed messages only.
    with request.app.state.engine.connect() as db:
        try:
            principal = get_principal(request, db)
        except HTTPException:
            return None
        message_count = (
            select(func.count()).select_from(messages)
            .where(messages.c.conversation_id == conversations.c.id)
            .correlate(conversations)
            .scalar_subquery()
        )
        count = db.scalar(
            select(message_count).select_from(conversations)
            .where(conversations.c.id == conversation_id, _conversation_access(principal))
        )
        return (principal, count) if count is not None else None


@router.websocket("/conversations/{id}/ws")
async def conversation_socket(websocket: WebSocket, id: UUID) -> None:
    config = websocket.app.state.config
    hosts = websocket.headers.getlist("host")
    if (
        len(hosts) != 1
        or hosts[0].lower() != urlsplit(config.origin).netloc.lower()
        or websocket.headers.getlist("origin") != [config.origin]
        or websocket.scope["query_string"]
        or not websocket.cookies.get(config.cookie_name)
    ):
        await websocket.close(code=1008)
        return

    # The app has one event loop. Initialize its connection budget before awaiting.
    state = websocket.app.state
    slots = getattr(state, "conversation_socket_slots", None)
    if slots is None:
        slots = state.conversation_socket_slots = BoundedSemaphore(_SOCKET_CAPACITY)
    if not slots.acquire(blocking=False):
        await websocket.close(code=1013)
        return

    # Reuse the HTTP GET session resolver after the upgrade-specific Host and Origin checks.
    request = Request(dict(websocket.scope, type="http", method="GET"))
    conversation_id = str(id)
    try:
        snapshot = await run_in_threadpool(_socket_snapshot, request, conversation_id)
        if snapshot is None:
            await websocket.close(code=1008)
            return
        principal, count = snapshot
        await websocket.accept()
        while True:
            try:
                incoming = await asyncio.wait_for(websocket.receive(), timeout=_SOCKET_POLL_SECONDS)
            except TimeoutError:
                incoming = None
            if incoming is not None:
                if incoming["type"] != "websocket.disconnect":
                    await websocket.close(code=1008)
                return

            snapshot = await run_in_threadpool(_socket_snapshot, request, conversation_id)
            if snapshot is None or snapshot[0] != principal:
                await websocket.close(code=1008)
                return
            if snapshot[1] != count:
                count = snapshot[1]
                await asyncio.wait_for(
                    websocket.send_json({"type": "conversation.changed"}), timeout=_SOCKET_SEND_SECONDS,
                )
    except TimeoutError:
        await websocket.close(code=1013)
    except SQLAlchemyError:
        await websocket.close(code=1011)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        slots.release()
