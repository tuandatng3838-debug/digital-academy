"""Recovery directory and account import. Preview/confirm requires admin."""

import re
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser, MultiPartException
from python_multipart.exceptions import MultipartParseError
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Column, String, Table, Text, select, func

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


_CELL = re.compile(r"^([A-Z]+)([1-9][0-9]*)$")
_ROW = re.compile(r"^[1-9][0-9]*$")
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

def _worksheet_safe(content: bytes) -> bool:
    root = fromstring(content)
    if root.tag != _NS + "worksheet": return False
    seen=set()
    for row in root.iter(_NS + "row"):
        number = row.get("r", "")
        if not _ROW.fullmatch(number) or len(number)>3 or int(number) > 501: return False
        for cell in row:
            if cell.tag != _NS + "c": continue
            coord=cell.get("r", "")
            match = _CELL.fullmatch(coord)
            if not match or match.group(1) not in {"A", "B", "C", "D"} or coord in seen: return False
            if match.group(2) != number or cell.find(_NS + "f") is not None: return False
            seen.add(coord)
    return True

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
            worksheets = 0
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
                    raw_xml = archive.read(info)
                    if re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml",name):
                        worksheets += 1
                        if not _worksheet_safe(raw_xml): return False
                    content = raw_xml.lower()
                    if b"<!doctype" in content or b"<!entity" in content:
                        return False
                    # Fail closed on any external relationship indication.
                    if name.endswith(".rels") and b"targetmode" in content:
                        return False
                    if name == "[content_types].xml" and (
                        b"macroenabled" in content or b"vba" in content
                    ):
                        return False
            return worksheets == 1
    except (BadZipFile, OSError, ValueError, RuntimeError, ParseError, DefusedXmlException):
        return False


@router.get("/directory/users")
def list_users(q: str = "", db=Depends(get_db), principal=Depends(get_principal)):
    if len(q)>80: raise HTTPException(422,"Invalid search")
    query = select(users.c.id, users.c.display_name).where(users.c.active.is_(True))
    if q.strip(): query=query.where(func.lower(users.c.display_name).contains(q.strip().lower(),autoescape=True))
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
    query = select(groups.c.id, groups.c.name, groups.c.owner_id).where(groups.c.kind == kind)
    if principal.role != "admin":
        query = query.where(groups.c.id.in_(
            select(memberships.c.group_id).where(
                memberships.c.user_id == principal.user_id
            )
        ))
    return [dict(row._mapping) for row in db.execute(query.order_by(groups.c.id).limit(100))]


@router.post("/directory/users/import/preview")
async def import_preview(
    request: Request,
    db=Depends(get_db),
    principal=Depends(get_principal),
):
    import json

    _admin(principal)
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise HTTPException(415, "Multipart upload required")
    async def bounded():
        total=0
        async for chunk in request.stream():
            total+=len(chunk)
            if total>MAX_UPLOAD+16*1024: raise MultiPartException("Upload too large")
            yield chunk
    parser=MultiPartParser(request.headers,bounded(),max_files=1,max_fields=0,max_part_size=MAX_UPLOAD)
    try:
        form=await parser.parse()
    except (MultiPartException,MultipartParseError): raise HTTPException(422,"Invalid or oversized upload") from None
    try:
        if len(form.multi_items())!=1 or not isinstance(form.get("file"),UploadFile): raise HTTPException(422,"Workbook required")
        content=await form["file"].read(MAX_UPLOAD+1)
    finally:
        await form.close()
    if not _archive_safe(content):
        raise HTTPException(422, "Invalid workbook")

    try:
        book = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.worksheets) != 1 or book.worksheets[0].sheet_state != "visible":
                raise ValueError()
            sheet = book.worksheets[0]
            # Actual coordinates already checked in bounded worksheet XML.
            sheet.reset_dimensions()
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
