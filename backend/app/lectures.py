"""Lecture Studio & Smart Board Storage + Publishing to Student Dashboard."""
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import jwt
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import auth
from .config import get_settings
from .db import Admin, Base, LectureAsset, PublishedLecture, Student, engine, get_db

router = APIRouter(prefix="/api/lectures", tags=["lectures"])
LECTURE_DIR = Path(__file__).resolve().parents[1] / "uploads" / "lectures"
_tables_ready = False


def _ensure_tables():
    global _tables_ready
    if not _tables_ready:
        Base.metadata.create_all(bind=engine)
        _tables_ready = True


def _now():
    return datetime.now(timezone.utc)


def _decode_user(authorization: str, token_q: str, db: Session):
    raw = (authorization.removeprefix("Bearer ").strip() if authorization else "") or token_q.strip()
    if not raw:
        return None, None
    try:
        data = jwt.decode(raw, auth.SECRET, algorithms=["HS256"])
        role = data.get("role")
        uid = int(data["sub"])
        if role == "admin":
            return "admin", db.get(Admin, uid)
        if role == "student":
            return "student", db.get(Student, uid)
    except (jwt.PyJWTError, KeyError, ValueError):
        pass
    return None, None


def current_admin(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> Admin:
    _ensure_tables()
    role, user = _decode_user(authorization, "", db)
    if role != "admin" or not user:
        raise HTTPException(401, "Please log in as an admin.")
    return user


def current_student(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> Student:
    _ensure_tables()
    role, user = _decode_user(authorization, "", db)
    if role != "student" or not user:
        raise HTTPException(401, "Please log in as a student.")
    return user


def _norm_scope(val: str | None, default: str = "ALL") -> str:
    s = re.sub(r"[^A-Za-z0-9]", "", (val or "").strip()).upper()[:10]
    return s or default


def _safe_filename(name: str, fallback: str = "lecture-file") -> str:
    base = Path(name or fallback).name
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", base).strip(" .")
    return (cleaned[:200] or fallback)


def _asset_out(a: LectureAsset, admin_name: str = "") -> dict:
    return {
        "id": a.id,
        "title": a.title,
        "subject": a.subject,
        "department": a.department,
        "year": a.year,
        "division": a.division,
        "asset_kind": a.asset_kind,
        "name": a.original_name,
        "size": a.size_bytes,
        "content_type": a.content_type,
        "is_published": bool(a.is_published),
        "lecture_id": a.lecture_id,
        "teacher_name": admin_name,
        "created_at": a.created_at.isoformat() if a.created_at else "",
    }


def _lecture_out(lec: PublishedLecture, assets_by_id: dict[int, LectureAsset], admin_name: str = "") -> dict:
    def pick(aid):
        a = assets_by_id.get(aid) if aid else None
        return _asset_out(a, admin_name) if a else None

    slides = None
    if lec.slides_json:
        try:
            slides = json.loads(lec.slides_json)
        except Exception:
            slides = None

    return {
        "id": lec.id,
        "title": lec.title,
        "subject": lec.subject,
        "department": lec.department,
        "year": lec.year,
        "division": lec.division,
        "source_kind": lec.source_kind,
        "summary": lec.summary or "",
        "slides": slides,
        "is_published": bool(lec.is_published),
        "published_at": lec.published_at.isoformat() if lec.published_at else "",
        "created_at": lec.created_at.isoformat() if lec.created_at else "",
        "teacher_name": admin_name,
        "pptx": pick(lec.pptx_asset_id),
        "video": pick(lec.video_asset_id),
        "zip": pick(lec.zip_asset_id),
    }


@router.post("/assets/upload", status_code=201)
async def upload_asset(
    file: UploadFile = File(...),
    title: str = Form(default="Lecture File"),
    subject: str = Form(default="General"),
    department: str = Form(default="ALL"),
    year: str = Form(default="ALL"),
    division: str = Form(default="ALL"),
    asset_kind: str = Form(default="pptx"),
    publish: str = Form(default="false"),
    lecture_id: str = Form(default=""),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
):
    """Save a generated/downloaded PPTX, Lecture Video, or Smart Board ZIP into Admin Storage (and Student Storage if published)."""
    limit_mb = max(get_settings().max_upload_mb, 100)
    LECTURE_DIR.mkdir(parents=True, exist_ok=True)
    original = _safe_filename(file.filename or f"{title}.bin")
    suffix = re.sub(r"[^A-Za-z0-9]", "", Path(original).suffix)[:10]
    stored = uuid.uuid4().hex + (f".{suffix}" if suffix else "")
    path, size = LECTURE_DIR / stored, 0
    try:
        with open(path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit_mb * 1024 * 1024:
                    raise HTTPException(413, f"File exceeds {limit_mb} MB limit.")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Cannot save an empty file.")
    except HTTPException:
        path.unlink(missing_ok=True)
        raise

    is_pub = str(publish).strip().lower() in ("1", "true", "yes", "on")
    lid = int(lecture_id) if str(lecture_id).strip().isdigit() else None
    row = LectureAsset(
        admin_id=admin.id,
        college=admin.college,
        department=_norm_scope(department),
        year=_norm_scope(year),
        division=_norm_scope(division),
        subject=(subject or "General").strip()[:80] or "General",
        title=(title or Path(original).stem).strip()[:200] or "Lecture",
        asset_kind=(asset_kind or "pptx").strip()[:30],
        original_name=original,
        stored_name=stored,
        content_type=(file.content_type or "application/octet-stream")[:120],
        size_bytes=size,
        is_published=is_pub,
        lecture_id=lid,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    if lid:
        lec = db.get(PublishedLecture, lid)
        if lec and lec.college == admin.college:
            if row.asset_kind == "pptx":
                lec.pptx_asset_id = row.id
            elif row.asset_kind == "video":
                lec.video_asset_id = row.id
            elif row.asset_kind in ("slides_zip", "board_zip"):
                lec.zip_asset_id = row.id
            if lec.is_published:
                row.is_published = True
            db.commit()

    try:
        from .staff_tables import log_staff_work
        log_staff_work(db, admin, f"upload_{row.asset_kind}", f"{row.title} ({row.original_name})",
                       department=row.department, year=row.year, division=row.division, subject=row.subject)
    except Exception:
        pass
    return _asset_out(row, admin.name)


class PublishLectureIn(BaseModel):
    lecture_id: int | None = None
    title: str
    subject: str = "General"
    department: str = "ALL"
    year: str = "ALL"
    division: str = "ALL"
    source_kind: str = "studio_ppt"
    summary: str = ""
    slides: list | dict | None = None
    pptx_asset_id: int | None = None
    video_asset_id: int | None = None
    zip_asset_id: int | None = None
    asset_ids: list[int] = []
    publish: bool = True


@router.post("/publish", status_code=201)
def publish_lecture(b: PublishLectureIn, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)):
    """Publish a created lecture (PPT + Video + Smart Board) to the Student Dashboard Lecture section and link its storage files."""
    dept, yr, div = _norm_scope(b.department), _norm_scope(b.year), _norm_scope(b.division)
    lec = db.get(PublishedLecture, b.lecture_id) if b.lecture_id else None
    if lec and lec.college != admin.college:
        raise HTTPException(404, "Lecture not found.")
    if not lec:
        lec = PublishedLecture(
            admin_id=admin.id,
            college=admin.college,
            department=dept,
            year=yr,
            division=div,
            subject=(b.subject or "General").strip()[:80] or "General",
            title=(b.title or "ClassMitra Lecture").strip()[:200],
            source_kind=(b.source_kind or "studio_ppt")[:30],
        )
        db.add(lec)

    lec.department = dept
    lec.year = yr
    lec.division = div
    lec.subject = (b.subject or "General").strip()[:80] or "General"
    lec.title = (b.title or lec.title or "ClassMitra Lecture").strip()[:200]
    lec.source_kind = (b.source_kind or lec.source_kind or "studio_ppt")[:30]
    lec.summary = (b.summary or "")[:4000]
    if b.slides is not None:
        lec.slides_json = json.dumps(b.slides, ensure_ascii=False)[:400_000]
    if b.pptx_asset_id:
        lec.pptx_asset_id = b.pptx_asset_id
    if b.video_asset_id:
        lec.video_asset_id = b.video_asset_id
    if b.zip_asset_id:
        lec.zip_asset_id = b.zip_asset_id

    lec.is_published = bool(b.publish)
    lec.published_at = _now() if b.publish else lec.published_at
    db.commit()
    db.refresh(lec)
    try:
        from .staff_tables import log_staff_work
        log_staff_work(db, admin, f"publish_{lec.source_kind}", lec.title,
                       department=lec.department, year=lec.year, division=lec.division, subject=lec.subject)
    except Exception:
        pass

    linked_ids = {x for x in [lec.pptx_asset_id, lec.video_asset_id, lec.zip_asset_id, *b.asset_ids] if x}
    if linked_ids:
        rows = db.scalars(select(LectureAsset).where(LectureAsset.id.in_(linked_ids), LectureAsset.college == admin.college)).all()
        for a in rows:
            a.lecture_id = lec.id
            a.department = dept
            a.year = yr
            a.division = div
            a.subject = lec.subject
            a.title = lec.title
            if b.publish:
                a.is_published = True
        db.commit()

    all_assets = db.scalars(select(LectureAsset).where(LectureAsset.college == admin.college)).all()
    by_id = {a.id: a for a in all_assets}
    return _lecture_out(lec, by_id, admin.name)


@router.get("/admin/storage")
def admin_storage(
    department: str = "", year: str = "", division: str = "",
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
):
    """Return all Lecture Storage files & published/draft Lectures for Admin."""
    dept = _norm_scope(department, "") if department else ""
    yr = _norm_scope(year, "") if year else ""
    div = _norm_scope(division, "") if division else ""

    admins = {a.id: a.name for a in db.scalars(select(Admin).where(Admin.college == admin.college)).all()}
    a_q = select(LectureAsset).where(LectureAsset.college == admin.college).order_by(LectureAsset.id.desc())
    l_q = select(PublishedLecture).where(PublishedLecture.college == admin.college).order_by(PublishedLecture.id.desc())

    assets = db.scalars(a_q).all()
    lectures = db.scalars(l_q).all()
    if dept:
        assets = [a for a in assets if a.department in ("ALL", dept)]
        lectures = [l for l in lectures if l.department in ("ALL", dept)]
    if yr:
        assets = [a for a in assets if a.year in ("ALL", yr)]
        lectures = [l for l in lectures if l.year in ("ALL", yr)]
    if div:
        assets = [a for a in assets if a.division in ("ALL", div)]
        lectures = [l for l in lectures if l.division in ("ALL", div)]

    by_id = {a.id: a for a in assets}
    return {
        "assets": [_asset_out(a, admins.get(a.admin_id, admin.name)) for a in assets],
        "lectures": [_lecture_out(l, by_id, admins.get(l.admin_id, admin.name)) for l in lectures],
    }


@router.post("/{lecture_id}/toggle-publish")
def toggle_publish_lecture(lecture_id: int, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)):
    lec = db.get(PublishedLecture, lecture_id)
    if not lec or lec.college != admin.college:
        raise HTTPException(404, "Lecture not found.")
    lec.is_published = not bool(lec.is_published)
    if lec.is_published:
        lec.published_at = _now()
    linked = db.scalars(select(LectureAsset).where(
        LectureAsset.college == admin.college,
        or_(LectureAsset.lecture_id == lec.id, LectureAsset.id.in_([x for x in (lec.pptx_asset_id, lec.video_asset_id, lec.zip_asset_id) if x] or [-1])),
    )).all()
    for a in linked:
        a.is_published = lec.is_published
    db.commit()
    return {"id": lec.id, "is_published": lec.is_published}


@router.post("/assets/{asset_id}/toggle-publish")
def toggle_publish_asset(asset_id: int, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)):
    a = db.get(LectureAsset, asset_id)
    if not a or a.college != admin.college:
        raise HTTPException(404, "File not found.")
    a.is_published = not bool(a.is_published)
    db.commit()
    return {"id": a.id, "is_published": a.is_published}


@router.delete("/{lecture_id}")
def delete_lecture(lecture_id: int, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)):
    lec = db.get(PublishedLecture, lecture_id)
    if not lec or lec.college != admin.college:
        raise HTTPException(404, "Lecture not found.")
    db.delete(lec)
    db.commit()
    return {"deleted": lecture_id}


@router.delete("/assets/{asset_id}")
def delete_asset(asset_id: int, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)):
    a = db.get(LectureAsset, asset_id)
    if not a or a.college != admin.college:
        raise HTTPException(404, "File not found.")
    (LECTURE_DIR / a.stored_name).unlink(missing_ok=True)
    db.delete(a)
    db.commit()
    return {"deleted": asset_id}


@router.get("/student")
def student_lectures(student: Student = Depends(current_student), db: Session = Depends(get_db)):
    """Return published lectures and downloadable files visible to this Student."""
    s_dept = _norm_scope(student.department, "ALL")
    s_yr = _norm_scope(getattr(student, "year", None), "ALL")
    s_div = _norm_scope(student.division, "ALL")

    admins = {a.id: a.name for a in db.scalars(select(Admin).where(Admin.college == student.college)).all()}
    all_assets = db.scalars(
        select(LectureAsset).where(LectureAsset.college == student.college, LectureAsset.is_published.is_(True))
        .order_by(LectureAsset.id.desc())
    ).all()
    all_lecs = db.scalars(
        select(PublishedLecture).where(PublishedLecture.college == student.college, PublishedLecture.is_published.is_(True))
        .order_by(PublishedLecture.id.desc())
    ).all()

    def matches(obj) -> bool:
        d_ok = obj.department in ("ALL", s_dept)
        y_ok = obj.year in ("ALL", s_yr) or s_yr == "ALL"
        v_ok = obj.division in ("ALL", s_div)
        return d_ok and y_ok and v_ok

    pub_assets = [a for a in all_assets if matches(a)]
    pub_lecs = [l for l in all_lecs if matches(l)]
    by_id = {a.id: a for a in all_assets}

    return {
        "lectures": [_lecture_out(l, by_id, admins.get(l.admin_id, "Teacher")) for l in pub_lecs],
        "assets": [_asset_out(a, admins.get(a.admin_id, "Teacher")) for a in pub_assets],
    }


def _authorized_asset(asset_id: int, authorization: str, token: str, db: Session) -> LectureAsset:
    role, user = _decode_user(authorization, token, db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    a = db.get(LectureAsset, asset_id)
    if not a or a.college != user.college:
        raise HTTPException(404, "Lecture file not found.")
    if role == "student" and not a.is_published:
        raise HTTPException(403, "This lecture file is not published yet.")
    return a


@router.get("/assets/{asset_id}/download")
def download_asset(
    asset_id: int, token: str = Query(default=""),
    authorization: str = Header(default=""), db: Session = Depends(get_db),
):
    a = _authorized_asset(asset_id, authorization, token, db)
    path = LECTURE_DIR / a.stored_name
    if not path.is_file():
        raise HTTPException(404, "The file is missing on the server.")
    return FileResponse(path, filename=a.original_name, media_type="application/octet-stream")


@router.get("/assets/{asset_id}/stream")
def stream_asset(
    asset_id: int, token: str = Query(default=""),
    authorization: str = Header(default=""), db: Session = Depends(get_db),
):
    a = _authorized_asset(asset_id, authorization, token, db)
    path = LECTURE_DIR / a.stored_name
    if not path.is_file():
        raise HTTPException(404, "The video file is missing on the server.")
    mt = a.content_type or ("video/webm" if path.suffix.lower() == ".webm" else "video/mp4")
    return FileResponse(path, media_type=mt)
