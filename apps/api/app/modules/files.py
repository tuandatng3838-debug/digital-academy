"""DA-025 private attachments for the function-first API."""
import codecs
import os
import stat
import unicodedata
from contextlib import contextmanager, suppress
from importlib import import_module
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, Table, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from app.core import get_db, get_principal, groups, memberships, metadata, new_id, utcnow

router = APIRouter(prefix="/api")
MAX_BYTES = 20 * 1024 * 1024
CHUNK_BYTES = 64 * 1024
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_PARENT_TYPES = {"conversation", "course"}
_TYPES = {
    ".txt": ("text/plain", ()),
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".zip": ("application/zip", (b"PK\x03\x04", b"PK\x05\x06")),
}

files = Table(
    "files", metadata,
    Column("id", String(36), primary_key=True),
    Column("profile", String(10), nullable=False),
    Column("deployment_id", String(100), nullable=False),
    Column("parent_type", String(16), nullable=False),
    Column("parent_id", String(36), nullable=False),
    Column("uploader_id", String(36), ForeignKey("users.id"), nullable=False),
    Column("name", String(255), nullable=False),
    Column("media_type", String(127), nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column("created_at", String(40), nullable=False),
    CheckConstraint("parent_type IN ('conversation', 'course')"),
    CheckConstraint(f"size_bytes BETWEEN 0 AND {MAX_BYTES}"),
)


def _not_found():
    return HTTPException(404, "File or parent not found")


def _bad_upload():
    return HTTPException(422, "Invalid multipart upload")


def _uuid(value: str) -> str:
    try:
        parsed = UUID(value)
    except ValueError:
        raise _not_found() from None
    if str(parsed) != value:
        raise _not_found()
    return value


def _check_parent(db, principal, parent_type, parent_id, *, upload=False):
    if parent_type == "conversation":
        try:
            messaging = import_module("app.modules.messaging")
        except ModuleNotFoundError as exc:
            if exc.name != "app.modules.messaging":
                raise
            raise _not_found() from None
        check = getattr(messaging, "can_access_conversation", None)
        if check is not None and check(db, principal, parent_id):
            return
    elif parent_type == "course" and principal.profile == "lms":
        if not upload or principal.role == "teacher":
            enrollment = select(memberships.c.user_id).join(groups, groups.c.id == memberships.c.group_id)
            if db.scalar(enrollment.where(
                groups.c.id == parent_id, groups.c.kind == "course", memberships.c.user_id == principal.user_id,
            )) is not None:
                return
    raise _not_found()


async def _body_stream(request):
    total = 0
    async for body in request.stream():
        total += len(body)
        if total > MAX_BYTES + 16 * 1024:
            raise HTTPException(413, "Upload too large")
        for start in range(0, len(body), CHUNK_BYTES):
            yield body[start:start + CHUNK_BYTES]


class _UploadParser(MultiPartParser):
    def __init__(self, request):
        super().__init__(request.headers, _body_stream(request), max_files=1, max_fields=2, max_part_size=64)
        self.complete = False

    def on_part_begin(self):
        super().on_part_begin()
        self.part_bytes = 0
        self.header_bytes = 0

    def _count_header(self, start, end):
        self.header_bytes += end - start
        if self.header_bytes > 4096:
            raise _bad_upload()

    def on_header_field(self, data, start, end):
        self._count_header(start, end)
        super().on_header_field(data, start, end)

    def on_header_value(self, data, start, end):
        self._count_header(start, end)
        super().on_header_value(data, start, end)

    def on_headers_finished(self):
        headers = self._current_part.item_headers
        names = [value for name, value in headers if name == b"content-disposition"]
        if len(names) != 1 or b"\\" in names[0] or parse_options_header(names[0])[0] != b"form-data":
            raise _bad_upload()
        if sum(name == b"content-type" for name, _ in headers) > 1:
            raise _bad_upload()
        super().on_headers_finished()

    def on_part_data(self, data, start, end):
        self.part_bytes += end - start
        if self._current_part.file is not None and self.part_bytes > MAX_BYTES:
            raise HTTPException(413, "Upload too large")
        super().on_part_data(data, start, end)

    def on_end(self):
        self.complete = True


@contextmanager
def _directory(root):
    # Open components relative to directory descriptors, refusing symlinks.
    root = Path(root)
    if not root.is_absolute() or len(root.parts) < 2 or ".." in root.parts:
        raise OSError("Invalid storage root")
    descriptor = os.open(root.anchor, _DIR_FLAGS)
    try:
        for part in root.parts[1:]:
            child = os.open(part, _DIR_FLAGS, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


def _store(db, principal, root, parent_type, parent_id, upload):
    _check_parent(db, principal, parent_type, parent_id, upload=True)
    name = upload.filename or ""
    if (
        not 1 <= len(name) <= 255 or name != name.strip() or name.startswith(".") or name.endswith(".")
        or any(c in '/\\:"' or unicodedata.category(c).startswith("C") for c in name)
    ):
        raise _bad_upload()
    media, signatures = _TYPES.get(Path(name).suffix.lower(), (None, ()))
    declared = (upload.content_type or "").split(";", 1)[0].strip().lower()
    if media is None or declared not in {"", media, "application/octet-stream"}:
        raise HTTPException(415, "Unsupported media")
    if media == "application/zip" and parent_type != "course":
        raise HTTPException(415, "Unsupported media")
    file_id = new_id()
    pending = f".{file_id}.upload"
    decoder = codecs.getincrementaldecoder("utf-8")() if media == "text/plain" else None
    size = 0

    try:
        with _directory(root) as directory:
            descriptor = os.open(
                pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory,
            )
            published = False
            try:
                with os.fdopen(descriptor, "wb") as target:
                    while chunk := upload.file.read(CHUNK_BYTES):
                        if size + len(chunk) > MAX_BYTES:
                            raise HTTPException(413, "Upload too large")
                        if decoder is not None:
                            text = decoder.decode(chunk)
                            if "\x00" in text:
                                raise HTTPException(415, "Unsupported media")
                        elif size == 0 and not chunk.startswith(signatures):
                            raise HTTPException(415, "Unsupported media")
                        target.write(chunk)
                        size += len(chunk)
                    if decoder is not None:
                        decoder.decode(b"", final=True)
                    elif size == 0:
                        raise HTTPException(415, "Unsupported media")
                    target.flush()
                    os.fsync(target.fileno())
                os.link(pending, file_id, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
                published = True
                os.unlink(pending, dir_fd=directory)
                os.fsync(directory)
                data = dict(
                    id=file_id, parent_type=parent_type, parent_id=parent_id, name=name, media_type=media,
                    size_bytes=size, created_at=utcnow(),
                )
                db.execute(files.insert().values(
                    **data, profile=principal.profile, deployment_id=principal.deployment_id,
                    uploader_id=principal.user_id,
                ))
                return data
            except BaseException:
                with suppress(FileNotFoundError):
                    os.unlink(pending, dir_fd=directory)
                if published:
                    os.unlink(file_id, dir_fd=directory)
                os.fsync(directory)
                raise
    except UnicodeDecodeError:
        raise HTTPException(415, "Unsupported media") from None
    except (OSError, SQLAlchemyError):
        raise HTTPException(500, "File storage unavailable") from None


@router.post("/files", status_code=201)
async def upload_file(request: Request, db=Depends(get_db), principal=Depends(get_principal)):
    values = request.headers.getlist("content-type")
    if len(values) != 1 or len(values[0]) > 512:
        raise HTTPException(415, "Multipart upload required")
    media, options = parse_options_header(values[0])
    if media != b"multipart/form-data":
        raise HTTPException(415, "Multipart upload required")
    boundary = options.get(b"boundary", b"")
    if not 1 <= len(boundary) <= 70 or any(byte < 33 or byte > 126 for byte in boundary):
        raise _bad_upload()
    parser = _UploadParser(request)
    try:
        form = await parser.parse()
    except (MultiPartException, MultipartParseError, ClientDisconnect):
        raise _bad_upload() from None
    except OSError:
        raise HTTPException(500, "File storage unavailable") from None
    try:
        if not parser.complete or sorted(key for key, _ in form.multi_items()) != ["file", "parent_id", "parent_type"]:
            raise _bad_upload()
        parent_type, parent_id, upload = form["parent_type"], form["parent_id"], form["file"]
        if (
            not isinstance(parent_type, str) or parent_type not in _PARENT_TYPES
            or not isinstance(parent_id, str) or not isinstance(upload, UploadFile)
        ):
            raise _bad_upload()
        return await run_in_threadpool(
            _store, db, principal, request.app.state.storage_root, parent_type, _uuid(parent_id), upload,
        )
    finally:
        for _, field in form.multi_items():
            if isinstance(field, UploadFile):
                field.file.close()


class _Download(StreamingResponse):
    def __init__(self, source, row):
        self.source = source
        super().__init__(
            iter(lambda: source.read(CHUNK_BYTES), b""), media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["name"], safe=""),
                "Content-Length": str(row["size_bytes"]),
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.source.close()


@router.get("/files")
def list_files(parent_type: str,parent_id: str,db=Depends(get_db),principal=Depends(get_principal)):
    parent_id=_uuid(parent_id)
    _check_parent(db,principal,parent_type,parent_id)
    fields=[files.c.id,files.c.parent_type,files.c.parent_id,files.c.name,files.c.media_type,files.c.size_bytes,files.c.created_at]
    query=select(*fields).where(files.c.profile==principal.profile,files.c.deployment_id==principal.deployment_id,files.c.parent_type==parent_type,files.c.parent_id==parent_id).order_by(files.c.created_at.desc()).limit(100)
    return [dict(row) for row in db.execute(query).mappings()]


@router.get("/files/{id}")
def download_file(id: str, request: Request, db=Depends(get_db), principal=Depends(get_principal)):
    file_id = _uuid(id)
    row = db.execute(select(files).where(
        files.c.id == file_id, files.c.profile == principal.profile,
        files.c.deployment_id == principal.deployment_id,
    )).mappings().first()
    if row is None:
        raise _not_found()
    _check_parent(db, principal, row["parent_type"], row["parent_id"])
    try:
        with _directory(request.app.state.storage_root) as directory:
            descriptor = os.open(file_id, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != row["size_bytes"]:
                raise OSError("Invalid stored content")
            source = os.fdopen(descriptor, "rb")
        except BaseException:
            os.close(descriptor)
            raise
        return _Download(source, row)
    except OSError:
        raise HTTPException(500, "File storage unavailable") from None
