"""Recovery LMS: course-scoped materials, assignments and submissions."""

import re
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Column, String, Table, Text, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core import metadata, get_db, get_principal, new_id, groups, memberships, users

router = APIRouter(prefix="/api")

materials = Table(
    "lms_materials", metadata,
    Column("id", String, primary_key=True),
    Column("course_id", String, nullable=False),
    Column("author_id", String, nullable=False),
    Column("title", String, nullable=False),
    Column("body", Text, nullable=False),
)
assignments = Table(
    "lms_assignments", metadata,
    Column("id", String, primary_key=True),
    Column("course_id", String, nullable=False),
    Column("author_id", String, nullable=False),
    Column("title", String, nullable=False),
    Column("description", Text, nullable=False),
    Column("due_at", String),
)
submissions = Table(
    "lms_submissions", metadata,
    Column("id", String, primary_key=True),
    Column("assignment_id", String, nullable=False),
    Column("author_id", String, nullable=False),
    Column("body", Text, nullable=False),
    Column("feedback", Text),
    Column("grade", String),
    UniqueConstraint("assignment_id", "author_id"),
)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MaterialIn(Body):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(max_length=10000)


class AssignmentIn(Body):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)
    due_at: str | None = None

    @field_validator("due_at")
    @classmethod
    def utc_deadline(cls, value):
        if value is None: return None
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", value): raise ValueError("UTC ISO deadline required")
        datetime.fromisoformat(value[:-1] + "+00:00")
        return value


class SubmissionIn(Body):
    body: str = Field(min_length=1, max_length=10000)


class FeedbackIn(Body):
    feedback: str = Field(min_length=1, max_length=10000)
    grade: str | None = Field(default=None, max_length=40)


def course_access(db, principal, course_id, required_role=None):
    if principal.profile != "lms":
        raise HTTPException(404, "Not found")
    if required_role and principal.role != required_role:
        raise HTTPException(403, "Forbidden")
    found = db.execute(
        select(groups.c.id).join(
            memberships, memberships.c.group_id == groups.c.id
        ).where(
            groups.c.id == course_id,
            groups.c.kind == "course",
            memberships.c.user_id == principal.user_id,
        )
    ).first()
    if not found:
        raise HTTPException(404, "Not found")


def assignment(db, assignment_id):
    row = db.execute(select(assignments).where(
        assignments.c.id == assignment_id
    )).mappings().first()
    if row is None:
        raise HTTPException(404, "Not found")
    return row


@router.get("/courses")
def courses(db=Depends(get_db), principal=Depends(get_principal)):
    if principal.profile != "lms":
        raise HTTPException(404, "Not found")
    rows = db.execute(select(groups.c.id, groups.c.name).join(
        memberships, memberships.c.group_id == groups.c.id
    ).where(
        groups.c.kind == "course", memberships.c.user_id == principal.user_id
    ).order_by(groups.c.id)).mappings()
    return [dict(row) for row in rows]


@router.get("/courses/{course_id}/materials")
def list_materials(course_id: str, db=Depends(get_db), principal=Depends(get_principal)):
    course_access(db, principal, course_id)
    return [dict(row) for row in db.execute(
        select(materials).where(materials.c.course_id == course_id).order_by(materials.c.id)
    ).mappings()]


@router.post("/courses/{course_id}/materials")
def create_material(course_id: str, body: MaterialIn, db=Depends(get_db),
                    principal=Depends(get_principal)):
    course_access(db, principal, course_id, "teacher")
    data = {"id": new_id(), "course_id": course_id, "author_id": principal.user_id,
            "title": body.title, "body": body.body}
    db.execute(materials.insert().values(**data))
    return data


@router.get("/courses/{course_id}/assignments")
def list_assignments(course_id: str, db=Depends(get_db), principal=Depends(get_principal)):
    course_access(db, principal, course_id)
    return [dict(row) for row in db.execute(
        select(assignments).where(assignments.c.course_id == course_id).order_by(assignments.c.id)
    ).mappings()]


@router.post("/courses/{course_id}/assignments")
def create_assignment(course_id: str, body: AssignmentIn, db=Depends(get_db),
                      principal=Depends(get_principal)):
    course_access(db, principal, course_id, "teacher")
    data = {"id": new_id(), "course_id": course_id, "author_id": principal.user_id,
            "title": body.title, "description": body.description, "due_at": body.due_at}
    db.execute(assignments.insert().values(**data))
    from app.modules.work import notify
    recipients = db.execute(select(users.c.id).join(memberships, memberships.c.user_id == users.c.id).where(memberships.c.group_id == course_id, users.c.active.is_(True), users.c.role == "student")).scalars().all()
    for uid in recipients: notify(db, uid, "assignment.published", "assignment", data["id"])
    return data


@router.get("/assignments/{assignment_id}/submissions")
def list_submissions(assignment_id: str, db=Depends(get_db),
                     principal=Depends(get_principal)):
    item = assignment(db, assignment_id)
    course_access(db, principal, item["course_id"])
    query = select(submissions).where(submissions.c.assignment_id == assignment_id)
    if principal.role == "student":
        query = query.where(submissions.c.author_id == principal.user_id)
    elif principal.role != "teacher":
        raise HTTPException(403, "Forbidden")
    return [dict(row) for row in db.execute(query.order_by(submissions.c.id)).mappings()]


@router.post("/assignments/{assignment_id}/submissions")
def submit(assignment_id: str, body: SubmissionIn, db=Depends(get_db),
           principal=Depends(get_principal)):
    item = assignment(db, assignment_id)
    course_access(db, principal, item["course_id"], "student")
    if db.execute(select(submissions.c.id).where(
        submissions.c.assignment_id == assignment_id,
        submissions.c.author_id == principal.user_id,
    )).first():
        raise HTTPException(409, "Already submitted")
    data = {"id": new_id(), "assignment_id": assignment_id,
            "author_id": principal.user_id, "body": body.body,
            "feedback": None, "grade": None}
    insert=sqlite_insert if db.dialect.name=="sqlite" else postgres_insert
    inserted=db.scalar(insert(submissions).values(**data).on_conflict_do_nothing(index_elements=["assignment_id","author_id"]).returning(submissions.c.id))
    if inserted is None: raise HTTPException(409,"Already submitted")
    return data


@router.post("/submissions/{submission_id}/feedback")
def feedback(submission_id: str, body: FeedbackIn, db=Depends(get_db),
             principal=Depends(get_principal)):
    row = db.execute(select(submissions).where(
        submissions.c.id == submission_id
    )).mappings().first()
    if row is None:
        raise HTTPException(404, "Not found")
    item = assignment(db, row["assignment_id"])
    course_access(db, principal, item["course_id"], "teacher")
    db.execute(submissions.update().where(
        submissions.c.id == submission_id
    ).values(feedback=body.feedback, grade=body.grade))
    from app.modules.work import notify
    notify(db, row["author_id"], "submission.feedback", "assignment", item["id"])
    return {**dict(row), "feedback": body.feedback, "grade": body.grade}
