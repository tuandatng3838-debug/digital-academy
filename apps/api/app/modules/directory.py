"""Recovery directory and account import. Preview/confirm requires admin."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Column, String, Table, Text, select

from app.core import (
    metadata, get_db, get_principal, new_id, users, groups, memberships,
)

router = APIRouter(prefix="/api")

previews = Table(
    "directory_import_previews",
    metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False),
    Column("expires_at", String, nullable=False),
    Column("rows_json", Text, nullable=False),
    Column("result_json", Text),
)

MAX_UPLOAD = 5 * 1024 * 1024
MAX_EXPANDED = 20 * 1024 * 1024


def _admin(principal):
    if principal.role != "admin":
        raise HTTPException(403, "Forbidden")


def _now():
    return datetime.now(timezone.utc)


def _archive_safe(data: bytes) -> bool:
    if not data or len(data) > MAX_UPLOAD:
        return False
    try:
        with ZipFile(BytesIO(data)) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > 256:
                return False
            seen = set()
            total = 0
            for info in infos:
                name = info.filename.lower()
                if (
                    name in seen or "\\" in name or name.startswith("/")
                    or ".." in name.split("/") or info.flag_bits & 1
                    or info.file_size > 10 * 1024 * 1024
                    or info.file_size > 100 * max(1, info.compress_size)
                    or "vbaproject" in name
                    or name.startswith(("xl/externallinks/", "xl/embeddings/", "xl/activex/"))
                ):
                    return False
                seen.add(name)
                total += info.file_size
                if total > MAX_EXPANDED:
                    return False
                if name.endswith((".xml", ".rels")):
                    content = archive.read(info).lower()
                    if b"<!doctype" in content or b"<!entity" in content:
                        return False
                    # Fail closed on any external relationship indication.
                    if name.endswith(".rels") and b"targetmode" in content:
                        return False
                    if name == "[content_types].xml" and (
                        b"macroenabled" in content or b"vba" in content
                    ):
                        return False
            return True
    except (BadZipFile, OSError, ValueError, RuntimeError):
        return False


@router.get("/directory/users")
def list_users(db=Depends(get_db), principal=Depends(get_principal)):
    query = select(users.c.id, users.c.display_name).where(users.c.active.is_(True))
    if principal.profile == "lms" and principal.role != "admin":
        my_courses = select(memberships.c.group_id).join(
            groups, groups.c.id == memberships.c.group_id
        ).where(
            memberships.c.user_id == principal.user_id, groups.c.kind == "course"
        )
        permitted = select(memberships.c.user_id).where(
            memberships.c.group_id.in_(my_courses)
        )
        query = query.where(users.c.id.in_(permitted))
    return [dict(row._mapping) for row in db.execute(query.order_by(users.c.id).limit(100))]


@router.get("/directory/groups")
def list_groups(db=Depends(get_db), principal=Depends(get_principal)):
    kind = "unit" if principal.profile == "office" else "course"
    query = select(groups.c.id, groups.c.name).where(groups.c.kind == kind)
    if principal.role != "admin":
        query = query.where(groups.c.id.in_(
            select(memberships.c.group_id).where(
                memberships.c.user_id == principal.user_id
            )
        ))
    return [dict(row._mapping) for row in db.execute(query.order_by(groups.c.id).limit(100))]


@router.post("/directory/users/import/preview")
async def import_preview(
    file: UploadFile = File(...),
    db=Depends(get_db),
    principal=Depends(get_principal),
):
    import json

    _admin(principal)
    try:
        content = await file.read(MAX_UPLOAD + 1)
    finally:
        await file.close()
    if not _archive_safe(content):
        raise HTTPException(422, "Invalid workbook")

    try:
        book = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.worksheets) != 1 or book.worksheets[0].sheet_state != "visible":
                raise ValueError()
            sheet = book.worksheets[0]
            # Reject dimensions outside the supported area. XML preflight of
            # actual coordinates is still required before production use.
            if sheet.max_row > 501 or sheet.max_column > 4:
                raise ValueError()
            iterator = sheet.iter_rows(max_row=501, max_col=4)
            header = next(iterator)
            if tuple(cell.value for cell in header) != (
                "username", "display_name", "role", "group_ids"
            ):
                raise ValueError()
            existing = {
                str(name).strip().casefold()
                for name in db.execute(select(users.c.username)).scalars()
            }
            valid_groups = set(db.execute(select(groups.c.id).where(
                groups.c.kind == ("unit" if principal.profile == "office" else "course")
            )).scalars())
            allowed_roles = {"staff"} if principal.profile == "office" else {"teacher", "student"}
            rows, issues, seen = [], [], set()
            for index, cells in enumerate(iterator, 2):
                values = [cell.value for cell in cells]
                if all(value is None for value in values):
                    continue
                if any(cell.data_type in ("f", "e") for cell in cells):
                    issues.append({"row": index, "code": "INVALID_CELL"})
                    continue
                username, display, role, group_text = values
                if not all(isinstance(x, str) for x in (username, display, role)):
                    issues.append({"row": index, "code": "REQUIRED"})
                    continue
                username, display, role = username.strip().casefold(), display.strip(), role.strip()
                if (
                    not username or len(username) > 80 or not display
                    or len(display) > 120 or role not in allowed_roles
                    or username in seen or username in existing
                ):
                    issues.append({"row": index, "code": "INVALID_VALUE"})
                    continue
                seen.add(username)
                if group_text is None:
                    group_text = ""
                if not isinstance(group_text, str):
                    issues.append({"row": index, "code": "INVALID_VALUE"})
                    continue
                ids = [part.strip() for part in group_text.split(",")] if group_text else []
                try:
                    if len(ids) > 50 or len(ids) != len(set(ids)):
                        raise ValueError()
                    for group_id in ids:
                        if str(UUID(group_id)) != group_id or group_id not in valid_groups:
                            raise ValueError()
                except ValueError:
                    issues.append({"row": index, "code": "UNKNOWN_GROUP"})
                    continue
                rows.append({
                    "username": username, "display_name": display,
                    "role": role, "group_ids": ids,
                })
        finally:
            book.close()
    except Exception:
        raise HTTPException(422, "Invalid workbook") from None

    preview_id = new_id()
    expires = (_now() + timedelta(minutes=15)).isoformat()
    db.execute(previews.insert().values(
        id=preview_id, owner_id=principal.user_id, expires_at=expires,
        rows_json=json.dumps(rows if not issues else []), result_json=None,
    ))
    return {"id": preview_id, "rows": rows, "issues": issues,
            "can_confirm": bool(rows) and not issues}


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview_id: str


@router.post("/directory/users/import/confirm")
def import_confirm(body: Confirm, db=Depends(get_db), principal=Depends(get_principal)):
    import json

    _admin(principal)
    preview = db.execute(select(previews).where(
        previews.c.id == body.preview_id,
        previews.c.owner_id == principal.user_id,
    ).with_for_update()).mappings().first()
    if preview is None:
        raise HTTPException(404, "Not found")
    if preview["result_json"]:
        return json.loads(preview["result_json"])
    if datetime.fromisoformat(preview["expires_at"]) <= _now():
        raise HTTPException(410, "Expired")

    rows = json.loads(preview["rows_json"])
    if not rows:
        raise HTTPException(422, "Invalid preview")
    allowed = {"staff"} if principal.profile == "office" else {"teacher", "student"}
    for row in rows:
        if row["role"] not in allowed:
            raise HTTPException(409, "Preview stale")
        if db.execute(select(users.c.id).where(users.c.username == row["username"])).first():
            raise HTTPException(409, "Preview stale")
        for group_id in row["group_ids"]:
            if not db.execute(select(groups.c.id).where(
                groups.c.id == group_id,
                groups.c.kind == ("unit" if principal.profile == "office" else "course"),
            )).first():
                raise HTTPException(409, "Preview stale")

    for row in rows:
        user_id = new_id()
        db.execute(users.insert().values(
            id=user_id, username=row["username"], display_name=row["display_name"],
            role=row["role"], active=True, password_hash=None,
        ))
        for group_id in row["group_ids"]:
            db.execute(memberships.insert().values(group_id=group_id, user_id=user_id))
    result = {"id": body.preview_id, "created_count": len(rows)}
    db.execute(previews.update().where(previews.c.id == body.preview_id).values(
        result_json=json.dumps(result)
    ))
    return result
