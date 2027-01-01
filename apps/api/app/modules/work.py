"""Recovery tasks, calendar, announcements and foreground notifications."""
from datetime import UTC, datetime, timedelta
from heapq import nsmallest
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import (
    Column, ForeignKey, Index, String, Table, Text, and_, func, insert, or_, select, update,
)
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.core import (
    Principal, get_db, get_principal, groups, identity, memberships, metadata, new_id, users, utcnow,
)

router = APIRouter(prefix="/api")
Db = Annotated[Connection, Depends(get_db)]
Actor = Annotated[Principal, Depends(get_principal)]
Limit = Annotated[int, Query(ge=1, le=100)]
Id = String(64)

tasks = Table(
    "tasks", metadata, Column("id", Id, primary_key=True),
    Column("creator_id", Id, ForeignKey("users.id"), nullable=False),
    Column("assignee_id", Id, ForeignKey("users.id"), nullable=False),
    Column("group_id", Id, ForeignKey("groups.id")),
    Column("title", String(160), nullable=False), Column("description", Text, nullable=False),
    Column("due_at", String(40)), Column("status", String(16), nullable=False),
    Index("ix_work_tasks_assignee", "assignee_id"),
)
events = Table(
    "calendar_events", metadata, Column("id", Id, primary_key=True),
    Column("owner_id", Id, ForeignKey("users.id"), nullable=False),
    Column("title", String(160), nullable=False), Column("description", Text, nullable=False),
    Column("start_at", String(40), nullable=False), Column("end_at", String(40)),
    Index("ix_work_calendar_owner", "owner_id"),
)
calendar_event_groups = Table(
    "calendar_event_groups", metadata,
    Column("event_id", Id, ForeignKey("calendar_events.id", ondelete="CASCADE"), primary_key=True),
    Column("group_id", Id, ForeignKey("groups.id"), nullable=False),
    Index("ix_work_calendar_group", "group_id"),
)
reminders = Table(
    "work_reminders", metadata, Column("id", Id, primary_key=True),
    Column("owner_id", Id, ForeignKey("users.id"), nullable=False),
    Column("title", String(160), nullable=False),
    Column("remind_at", String(40), nullable=False),
    Column("source_type", String(32)), Column("source_id", Id),
    Index("ix_work_reminders_owner", "owner_id", "remind_at"),
)
reminder_deliveries = Table(
    "work_reminder_deliveries", metadata,
    Column("reminder_id", Id, ForeignKey("work_reminders.id", ondelete="CASCADE"), primary_key=True),
    Column("delivered_at", String(40), nullable=False),
)
announcements = Table(
    "announcements", metadata, Column("id", Id, primary_key=True),
    Column("group_id", Id, ForeignKey("groups.id"), nullable=False),
    Column("author_id", Id, ForeignKey("users.id"), nullable=False),
    Column("title", String(160), nullable=False), Column("body", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    Index("ix_work_announcements_group", "group_id"),
)
acknowledgements = Table(
    "announcement_acknowledgements", metadata,
    Column("announcement_id", Id, ForeignKey("announcements.id"), primary_key=True),
    Column("user_id", Id, ForeignKey("users.id"), primary_key=True),
    Column("acknowledged_at", String(40), nullable=False),
)
notifications = Table(
    "notifications", metadata, Column("id", Id, primary_key=True),
    Column("recipient_id", Id, ForeignKey("users.id"), nullable=False),
    Column("kind", String(80), nullable=False), Column("source_type", String(32), nullable=False),
    Column("source_id", Id, nullable=False), Column("created_at", String(40), nullable=False),
    Column("read_at", String(40)),
    Index("ix_work_notifications_recipient", "recipient_id", "created_at"),
)


def _datetime(value):
    date = datetime.fromisoformat(value) if isinstance(value, str) else value
    if date.tzinfo is None:
        raise ValueError("Use a timezone-aware ISO timestamp.")
    return date.astimezone(UTC)


def _z(value):
    return _datetime(value).isoformat().replace("+00:00", "Z") if value is not None else None


class WriteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskCreate(WriteBody):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=5000)
    due_at: str | None = None
    assignee_id: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("due_at")
    @classmethod
    def utc(cls, value):
        return _z(value)


class TaskEdit(WriteBody):
    status: Literal["open", "in_progress", "done"]


class EventCreate(WriteBody):
    group_id: str | None = Field(default=None, min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=160)
    start_at: str
    end_at: str | None = None
    description: str = Field(default="", max_length=5000)

    @field_validator("start_at", "end_at")
    @classmethod
    def utc(cls, value):
        return _z(value)

    @model_validator(mode="after")
    def chronology(self):
        if self.end_at is not None and _datetime(self.end_at) <= _datetime(self.start_at):
            raise ValueError("The end must follow the start.")
        return self


class ReminderCreate(WriteBody):
    title: str = Field(min_length=1, max_length=160)
    remind_at: str
    source_type: Literal["calendar_event", "task", "assignment"] | None = None
    source_id: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("remind_at")
    @classmethod
    def utc(cls, value):
        return _z(value)

    @model_validator(mode="after")
    def source_pair(self):
        if (self.source_type is None) != (self.source_id is None):
            raise ValueError("A source requires both its type and ID.")
        return self


class AnnouncementCreate(WriteBody):
    group_id: str | None = Field(default=None, min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=10000, validation_alias=AliasChoices("body", "text"))


def _member(group_id, user_id):
    return select(memberships.c.group_id).where(
        memberships.c.group_id == group_id, memberships.c.user_id == user_id,
    ).exists()


def _unit_owner(principal, group_id):
    return select(groups.c.id).where(
        groups.c.id == group_id, groups.c.kind == "unit", groups.c.owner_id == principal.user_id,
        _member(groups.c.id, principal.user_id),
    ).exists()


def _task_scope(principal):
    personal = and_(
        tasks.c.group_id.is_(None), tasks.c.creator_id == principal.user_id,
        tasks.c.assignee_id == principal.user_id,
    )
    if principal.profile != "office" or principal.role != "staff":
        return personal
    assigned = and_(
        tasks.c.assignee_id == principal.user_id, _member(tasks.c.group_id, principal.user_id),
    )
    return or_(personal, and_(tasks.c.group_id.is_not(None), or_(assigned, _unit_owner(principal, tasks.c.group_id))))


def _task_data(row):
    return {name: row[name] for name in ("id", "title", "description", "status", "due_at", "assignee_id")}


def create_task(db, principal, payload):
    """Create a task in the caller's transaction, including Copilot confirmations."""
    try:
        body = TaskCreate.model_validate(payload)
    except ValidationError:
        raise HTTPException(422, "Invalid task payload.") from None
    assignee = body.assignee_id or principal.user_id
    unit = None
    if assignee != principal.user_id:
        if principal.profile != "office" or principal.role != "staff":
            raise HTTPException(403, "Task assignment is outside your scope.")
        assignee_role = db.scalar(select(users.c.role).where(users.c.id == assignee, users.c.active.is_(True)))
        if assignee_role != "staff":
            raise HTTPException(403, "Task assignment is outside your scope.")
        unit = db.scalar(select(groups.c.id).where(
            groups.c.kind == "unit", groups.c.owner_id == principal.user_id,
            _member(groups.c.id, principal.user_id), _member(groups.c.id, assignee),
        ).order_by(groups.c.id).limit(1))
        if unit is None:
            raise HTTPException(403, "Task assignment is outside your scope.")
    row = {
        "id": new_id(), "creator_id": principal.user_id, "assignee_id": assignee, "group_id": unit,
        "title": body.title, "description": body.description, "due_at": body.due_at, "status": "open",
    }
    db.execute(insert(tasks).values(**row))
    if assignee != principal.user_id:
        notify(db, assignee, "task.assigned", "task", row["id"])
    return _task_data(row)


@router.get("/tasks")
def list_tasks(db: Db, principal: Actor, limit: Limit = 100):
    rows = db.execute(select(tasks).where(_task_scope(principal)).order_by(tasks.c.id).limit(limit)).mappings()
    return [_task_data(row) for row in rows]


@router.post("/tasks", status_code=201)
def post_task(body: TaskCreate, db: Db, principal: Actor):
    return create_task(db, principal, body)


@router.patch("/tasks/{id}")
def patch_task(id: str, body: TaskEdit, db: Db, principal: Actor):
    row = db.execute(update(tasks).where(
        tasks.c.id == id, _task_scope(principal),
    ).values(status=body.status).returning(*tasks.c)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Task not found.")
    return _task_data(row)


def _group_kind(principal):
    return "unit" if principal.profile == "office" else "course"


def _ann_scope(principal):
    return select(groups.c.id).where(
        groups.c.id == announcements.c.group_id, groups.c.kind == _group_kind(principal),
        _member(groups.c.id, principal.user_id),
    ).exists()


def _announcement_select(principal):
    return select(announcements, acknowledgements.c.acknowledged_at).outerjoin(
        acknowledgements, and_(
            acknowledgements.c.announcement_id == announcements.c.id,
            acknowledgements.c.user_id == principal.user_id,
        ),
    ).where(_ann_scope(principal))


@router.get("/announcements")
def list_announcements(db: Db, principal: Actor, limit: Limit = 100):
    rows = db.execute(_announcement_select(principal).order_by(
        announcements.c.created_at.desc(), announcements.c.id,
    ).limit(limit)).mappings()
    return [dict(row) for row in rows]


@router.post("/announcements", status_code=201)
def post_announcement(body: AnnouncementCreate, db: Db, principal: Actor):
    expected_role = "staff" if principal.profile == "office" else "teacher"
    if principal.role != expected_role:
        raise HTTPException(403, "Announcement publication is outside your scope.")
    query = select(groups.c.id).where(
        groups.c.kind == _group_kind(principal), groups.c.owner_id == principal.user_id,
        _member(groups.c.id, principal.user_id),
    )
    if body.group_id is not None:
        query = query.where(groups.c.id == body.group_id)
    targets = db.scalars(query.order_by(groups.c.id).limit(2)).all()
    if not targets:
        raise HTTPException(404, "Announcement audience not found.")
    if len(targets) != 1:
        raise HTTPException(422, "Choose an announcement group.")
    row = {
        "id": new_id(), "group_id": targets[0], "author_id": principal.user_id,
        "title": body.title, "body": body.body, "created_at": _z(utcnow()),
    }
    db.execute(insert(announcements).values(**row))
    for recipient in _group_recipients(db, row["group_id"], principal.user_id):
        notify(db, recipient, "announcement.published", "announcement", row["id"])
    return {**row, "acknowledged_at": None}


@router.post("/announcements/{id}/ack")
def ack_announcement(id: str, db: Db, principal: Actor):
    row = db.execute(_announcement_select(principal).where(announcements.c.id == id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Announcement not found.")
    condition = and_(
        acknowledgements.c.announcement_id == id, acknowledgements.c.user_id == principal.user_id,
    )
    stamp = row["acknowledged_at"]
    if stamp is None:
        insert_once = sqlite_insert if db.dialect.name == "sqlite" else postgres_insert
        db.execute(insert_once(acknowledgements).values(
            announcement_id=id, user_id=principal.user_id, acknowledged_at=_z(utcnow()),
        ).on_conflict_do_nothing(index_elements=["announcement_id", "user_id"]))
        stamp = db.scalar(select(acknowledgements.c.acknowledged_at).where(condition))

    return {"id": id, "acknowledged_at": stamp}


def _assignment_query(principal):
    table = metadata.tables.get("lms_assignments")
    if principal.profile != "lms" or principal.role not in {"teacher", "student"} or table is None:
        return None
    course = select(groups.c.id).where(
        groups.c.id == table.c.course_id, groups.c.kind == "course", _member(groups.c.id, principal.user_id),
    )
    return select(table).where(course.exists())


def _calendar_select(principal):
    group_id = calendar_event_groups.c.group_id
    scoped_group = select(groups.c.id).where(
        groups.c.id == group_id, groups.c.kind == _group_kind(principal),
        _member(groups.c.id, principal.user_id),
    ).exists()
    return select(events, group_id).outerjoin(
        calendar_event_groups, calendar_event_groups.c.event_id == events.c.id,
    ).where(or_(
        and_(group_id.is_(None), events.c.owner_id == principal.user_id),
        scoped_group,
    ))


def _calendar_data(row):
    item = {key: row[key] for key in ("id", "title", "start_at", "end_at", "description", "group_id")}
    return {**item, "kind": "personal" if item["group_id"] is None else "group"}


def _calendar_candidates(db, principal):
    for row in db.execute(_calendar_select(principal)).mappings():
        yield _calendar_data(row)
    task_query = select(tasks).where(_task_scope(principal), tasks.c.due_at.is_not(None))
    for row in db.execute(task_query).mappings():
        yield _deadline(row, "task")
    assignment_query = _assignment_query(principal)
    if assignment_query is not None:
        for row in db.execute(assignment_query.where(metadata.tables["lms_assignments"].c.due_at.is_not(None))).mappings():
            try:
                item = _deadline(row, "assignment")
            except (ValueError, OverflowError):
                # An invalid or timezone-less source cannot be projected as a UTC deadline.
                continue
            yield item


def _deadline(row, source):
    return {
        "id": row["id"], "source_id": row["id"], "kind": source + "_deadline",
        "title": row["title"], "start_at": _z(row["due_at"]), "end_at": None,
        "description": row.get("description") or "",
        "group_id": row.get("group_id") if source == "task" else row["course_id"],
    }


def _calendar_key(item):
    return _datetime(item["start_at"]), item["id"], item["kind"]


@router.get("/calendar")
def list_calendar(
    db: Db, principal: Actor, limit: Limit = 100,
    start_at: Annotated[str | None, Query(alias="from")] = None,
    end_at: Annotated[str | None, Query(alias="to")] = None,
):
    try:
        start = _datetime(start_at) if start_at is not None else None
        end = _datetime(end_at) if end_at is not None else None
        if start is not None and end is not None and start >= end:
            raise ValueError()
    except (ValueError, OverflowError):
        raise HTTPException(422, "Invalid calendar time range.") from None
    candidates = (
        item for item in _calendar_candidates(db, principal)
        if (start is None or _calendar_key(item)[0] >= start)
        and (end is None or _calendar_key(item)[0] < end)
    )
    return nsmallest(limit, candidates, key=_calendar_key)


@router.post("/calendar", status_code=201)
def post_calendar(body: EventCreate, db: Db, principal: Actor):
    if body.group_id is not None:
        owner_id = db.scalar(select(groups.c.owner_id).where(
            groups.c.id == body.group_id, groups.c.kind == _group_kind(principal),
            _member(groups.c.id, principal.user_id),
        ))
        if owner_id is None:
            raise HTTPException(404, "Calendar group not found.")
        expected_role = "staff" if principal.profile == "office" else "teacher"
        if owner_id != principal.user_id or principal.role != expected_role:
            raise HTTPException(403, "Only the group owner can share a calendar event.")
    row = {"id": new_id(), **body.model_dump(exclude={"group_id"})}
    db.execute(insert(events).values(owner_id=principal.user_id, **row))
    if body.group_id is not None:
        db.execute(insert(calendar_event_groups).values(event_id=row["id"], group_id=body.group_id))
        for recipient in _group_recipients(db, body.group_id, principal.user_id):
            notify(db, recipient, "calendar.event_created", "calendar_event", row["id"])
    return _calendar_data({**row, "group_id": body.group_id})


def _group_recipients(db, group_id, sender_id):
    return db.scalars(
        select(users.c.id).join(memberships, memberships.c.user_id == users.c.id).where(
            memberships.c.group_id == group_id, users.c.id != sender_id, users.c.active.is_(True),
        )
    ).all()


def notify(db, recipient_id, kind, source_type, source_id):
    """Stage an in-app notification in the producer's transaction."""
    row = {
        "id": new_id(), "recipient_id": recipient_id, "kind": kind,
        "source_type": source_type, "source_id": source_id, "created_at": _z(utcnow()), "read_at": None,
    }
    db.execute(insert(notifications).values(**row))
    return row["id"]


def _source_visible(db, principal, row, callback):
    kind, item_id = row["source_type"], row["source_id"]
    if kind == "task":
        return db.scalar(select(tasks.c.id).where(tasks.c.id == item_id, _task_scope(principal))) is not None
    if kind == "announcement":
        return db.scalar(select(announcements.c.id).where(
            announcements.c.id == item_id, _ann_scope(principal),
        )) is not None
    if kind == "calendar_event":
        return db.scalar(_calendar_select(principal).where(events.c.id == item_id)) is not None
    if kind == "assignment":
        query = _assignment_query(principal)
        return query is not None and db.scalar(query.where(metadata.tables["lms_assignments"].c.id == item_id)) is not None
    return callback is not None and callback(db, principal, kind, item_id)


def _notification_data(db, principal, row, callback):
    result = {key: value for key, value in row.items() if key != "recipient_id"}
    if row["source_type"] == "reminder":
        reminder = db.execute(select(reminders).where(
            reminders.c.id == row["source_id"], reminders.c.owner_id == principal.user_id,
        )).mappings().one_or_none()
        if reminder is None or not _can_read_reminder(db, principal, reminder):
            return None
        return {**result, "title": reminder["title"]}
    return result if _source_visible(db, principal, row, callback) else None


def _visible_notifications(db, principal, callback, *, unread=False):
    query = select(notifications).where(notifications.c.recipient_id == principal.user_id)
    if unread:
        query = query.where(notifications.c.read_at.is_(None))
    rows = db.execute(query.order_by(notifications.c.created_at.desc(), notifications.c.id)).mappings()
    for row in rows:
        item = _notification_data(db, principal, row, callback)
        if item is not None:
            yield item


@router.get("/notifications")
def list_notifications(request: Request, db: Db, principal: Actor, limit: Limit = 100):
    from itertools import islice

    callback = getattr(request.app.state, "work_source_visible", None)
    return list(islice(_visible_notifications(db, principal, callback), limit))


@router.post("/notifications/{id}/read")
def read_notification(id: str, request: Request, db: Db, principal: Actor):
    condition = and_(notifications.c.id == id, notifications.c.recipient_id == principal.user_id)
    row = db.execute(select(notifications).where(condition)).mappings().one_or_none()
    callback = getattr(request.app.state, "work_source_visible", None)
    result = _notification_data(db, principal, row, callback) if row is not None else None
    if result is None:
        raise HTTPException(404, "Notification not found.")
    db.execute(update(notifications).where(
        condition, notifications.c.read_at.is_(None),
    ).values(read_at=_z(utcnow())))
    result["read_at"] = db.scalar(select(notifications.c.read_at).where(condition))
    return result


def _reminder_data(row, now):
    return {key: row[key] for key in ("id", "title", "remind_at", "source_type", "source_id")} | {
        "due": _datetime(row["remind_at"]) <= now,
    }


def _can_read_reminder(db, principal, row):
    return row["source_type"] is None or _source_visible(db, principal, row, None)


def _visible_reminders(db, principal, now):
    query = select(reminders).where(reminders.c.owner_id == principal.user_id)
    for row in db.execute(query).mappings():
        if _can_read_reminder(db, principal, row):
            yield _reminder_data(row, now)


@router.get("/reminders")
def list_reminders(db: Db, principal: Actor, limit: Limit = 100):
    return nsmallest(
        limit, _visible_reminders(db, principal, _datetime(utcnow())),
        key=lambda item: (_datetime(item["remind_at"]), item["id"]),
    )


@router.post("/reminders", status_code=201)
def post_reminder(body: ReminderCreate, db: Db, principal: Actor):
    row = {"id": new_id(), **body.model_dump()}
    if body.source_type is not None and not _source_visible(db, principal, row, None):
        raise HTTPException(404, "Reminder source not found.")
    db.execute(insert(reminders).values(owner_id=principal.user_id, **row))
    return _reminder_data(row, _datetime(utcnow()))


def deliver_due_reminders(engine: Engine, *, now: datetime | None = None) -> int:
    """Run one delivery pass for an initialized deployment database."""
    now = _datetime(now) if now is not None else datetime.now(UTC)
    # Stored UTC timestamps may omit fractional seconds. Filter up to the
    # next whole second in SQL, then test exact due time as a datetime.
    next_second = now.replace(microsecond=0) + timedelta(seconds=1)
    upper_bound = next_second.isoformat(timespec="seconds").removesuffix("+00:00")
    claim = sqlite_insert if engine.dialect.name == "sqlite" else postgres_insert
    delivered = 0
    with engine.begin() as db:
        instance = db.execute(select(identity.c.profile, identity.c.deployment_id).where(
            identity.c.key == "instance",
        )).one_or_none()
        if instance is None or instance.profile not in {"office", "lms"}:
            raise RuntimeError("Reminder delivery requires an initialized deployment.")
        eligible_roles = {"admin", "staff"} if instance.profile == "office" else {"admin", "teacher", "student"}
        pending = (
            select(reminders, users.c.role)
            .join(users, users.c.id == reminders.c.owner_id)
            .outerjoin(reminder_deliveries, reminder_deliveries.c.reminder_id == reminders.c.id)
            .where(
                reminders.c.remind_at < upper_bound, users.c.active.is_(True),
                users.c.role.in_(eligible_roles), reminder_deliveries.c.reminder_id.is_(None),
            )
            .order_by(reminders.c.remind_at, reminders.c.id)
            .execution_options(yield_per=100)
        )
        with db.execute(pending) as candidates:
            for row in candidates.mappings():
                if _datetime(row["remind_at"]) > now:
                    continue
                actor = Principal(row["owner_id"], row["role"], instance.profile, instance.deployment_id, "")
                if not _can_read_reminder(db, actor, row):
                    continue
                inserted = db.scalar(claim(reminder_deliveries).values(
                    reminder_id=row["id"], delivered_at=_z(now),
                ).on_conflict_do_nothing(
                    index_elements=[reminder_deliveries.c.reminder_id],
                ).returning(reminder_deliveries.c.reminder_id))
                if inserted is not None:
                    notify(db, actor.user_id, "reminder.due", "reminder", row["id"])
                    delivered += 1
    return delivered


@router.get("/dashboard")
def dashboard(request: Request, db: Db, principal: Actor):
    task_scope = _task_scope(principal)
    callback = getattr(request.app.state, "work_source_visible", None)
    now = _datetime(utcnow())
    upcoming = (
        item for item in _calendar_candidates(db, principal)
        if item["kind"] in {"task_deadline", "assignment_deadline"} and _datetime(item["start_at"]) >= now
    )
    return {
        "tasks": db.scalar(select(func.count()).select_from(tasks).where(task_scope)),
        "open_tasks": db.scalar(select(func.count()).select_from(tasks).where(task_scope, tasks.c.status != "done")),
        "events": db.scalar(select(func.count()).select_from(_calendar_select(principal).subquery())),
        "announcements": db.scalar(select(func.count()).select_from(announcements).where(_ann_scope(principal))),
        "unread_notifications": sum(1 for _ in _visible_notifications(db, principal, callback, unread=True)),
        "deadlines": nsmallest(20, upcoming, key=_calendar_key),
        "upcoming_reminders": nsmallest(
            20,
            (item for item in _visible_reminders(db, principal, now) if not item["due"]),
            key=lambda item: (_datetime(item["remind_at"]), item["id"]),
        ),
    }
