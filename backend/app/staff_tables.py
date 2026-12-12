"""Dynamic per-Admin database table provisioning & logging (MySQL + SQLite compatible).

When an Admin account is created (or a class & subject is assigned to staff):
1. Creates a class/subject records table (`staff_<admin_id>_<class_subject>_records`) storing:
   - Staff activities, assignments, announcements & messages with exact date, time, and day
   - Student responses & submissions in ALL file/link formats
   - Explicit video flags (`is_video_sent`, `video_details`)
   - Dedicated `is_late_submission` + `late_submission_student_data` column when submitted after deadline
2. Creates a daily work table (`staff_<admin_id>_daily_work`) storing:
   - Every activity completed on the website that day (PPT creation, audio/video generation,
     SmartBoard teaching, announcements, attendance, instructions, etc.)
   - Exact time spent (`duration_seconds`, `duration_display`), work date, time, and day.
"""
import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, Integer, MetaData, String, Table, Text,
    select, desc,
)
from sqlalchemy.orm import Session

from .db import Admin, StaffAllocation, StaffDynamicTable, engine

IST = timezone(timedelta(hours=5, minutes=30))
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp", ".flv"}


def _slug(val: str, max_len: int = 18) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (val or "").strip().lower()).strip("_")
    return (s[:max_len].strip("_") or "all")


def _safe_table_name(prefix: str, admin_id: int, suffix: str) -> str:
    raw = f"{prefix}_{int(admin_id)}_{suffix}".lower()
    raw = re.sub(r"[^a-z0-9_]+", "_", raw)
    raw = re.sub(r"_+", "_", raw).strip("_")
    return raw[:62]


def _ist_parts(dt: datetime | None = None) -> tuple[datetime, str, str, str]:
    utc = dt or datetime.now(timezone.utc)
    if utc.tzinfo is None:
        utc = utc.replace(tzinfo=timezone.utc)
    ist = utc.astimezone(IST)
    return utc, ist.strftime("%Y-%m-%d"), ist.strftime("%H:%M:%S"), ist.strftime("%A")


def _fmt_duration(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    if sec < 60:
        return f"{sec}s"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"{mins}m {rem}s" if rem else f"{mins}m"
    hrs, mins = divmod(mins, 60)
    return f"{hrs}h {mins}m {rem}s"


def _class_records_table(name: str, meta: MetaData) -> Table:
    return Table(
        name,
        meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("admin_id", Integer, nullable=False),
        Column("staff_name", String(120), default=""),
        Column("class_name", String(60), default="ALL"),
        Column("subject", String(100), default="General"),
        Column("record_type", String(30), default="assignment"),
        Column("instruction_title", String(220), default=""),
        Column("instruction_detail", Text, default=""),
        Column("due_at", DateTime, nullable=True),
        Column("instruction_date", String(15), default=""),
        Column("instruction_time", String(15), default=""),
        Column("instruction_day", String(20), default=""),
        Column("student_id", Integer, nullable=True),
        Column("student_name", String(120), default=""),
        Column("student_roll_number", String(30), default=""),
        Column("student_response", Text, default=""),
        Column("submission_format", String(60), default=""),
        Column("submission_file_name", String(255), default=""),
        Column("submission_link", String(500), default=""),
        Column("is_video_sent", Boolean, default=False),
        Column("video_details", String(255), default="No video"),
        Column("submission_date", String(15), default=""),
        Column("submission_time", String(15), default=""),
        Column("submission_day", String(20), default=""),
        Column("submitted_at", DateTime, nullable=True),
        Column("is_late_submission", Boolean, default=False),
        Column("late_submission_student_data", Text, default=""),
        Column("created_at", DateTime, nullable=False),
        extend_existing=True,
    )


def _daily_work_table(name: str, meta: MetaData) -> Table:
    return Table(
        name,
        meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("admin_id", Integer, nullable=False),
        Column("staff_name", String(120), default=""),
        Column("activity_type", String(60), nullable=False),
        Column("department", String(60), default="ALL"),
        Column("year", String(20), default="ALL"),
        Column("division", String(20), default="ALL"),
        Column("subject", String(100), default="General"),
        Column("activity_detail", Text, default=""),
        Column("duration_seconds", Integer, default=0),
        Column("duration_display", String(40), default="0s"),
        Column("work_date", String(15), default=""),
        Column("work_time", String(15), default=""),
        Column("work_day", String(20), default=""),
        Column("created_at", DateTime, nullable=False),
        extend_existing=True,
    )


def _register_and_create(
    db: Session,
    admin: Admin,
    table_name: str,
    table_kind: str,
    department: str = "ALL",
    year: str = "ALL",
    division: str = "ALL",
    subject: str = "General",
) -> Table:
    meta = MetaData()
    tbl = _daily_work_table(table_name, meta) if table_kind == "daily_work" else _class_records_table(table_name, meta)
    existing = db.scalar(select(StaffDynamicTable).where(StaffDynamicTable.table_name == table_name))
    # Commit read transaction before DDL so SQLite never holds a shared/write lock across create_all
    db.commit()
    meta.create_all(bind=db.get_bind())
    if not existing:
        db.add(
            StaffDynamicTable(
                admin_id=admin.id,
                staff_name=admin.name,
                table_name=table_name,
                table_kind=table_kind,
                department=department[:60],
                year=year[:20],
                division=division[:20],
                subject=subject[:100],
            )
        )
        db.commit()
    return tbl


def provision_admin_default_tables(db: Session, admin: Admin) -> dict:
    """Create the default class-records table and daily-work table for a newly created Admin."""
    first_dept = re.split(r"[,/&]+", (admin.departments or "general"))[0]
    d_slug = _slug(first_dept, 16)
    rec_name = _safe_table_name("staff_records", admin.id, d_slug)
    work_name = _safe_table_name("staff_daily_work", admin.id, d_slug)

    _register_and_create(db, admin, rec_name, "class_records", department=first_dept.strip()[:60] or "ALL", subject="General")
    _register_and_create(db, admin, work_name, "daily_work", department=first_dept.strip()[:60] or "ALL", subject="General")
    return {"class_records_table": rec_name, "daily_work_table": work_name}


def provision_class_subject_table(db: Session, admin: Admin, department: str, year: str, division: str, subject: str) -> str:
    """Create a dedicated table for an Admin's assigned class & subject."""
    suffix = f"{_slug(department, 10)}_{_slug(year, 6)}_{_slug(division, 4)}_{_slug(subject, 16)}"
    tname = _safe_table_name("staff_class", admin.id, suffix)
    _register_and_create(db, admin, tname, "class_records", department=department, year=year, division=division, subject=subject)
    db.commit()
    return tname


def log_staff_work(
    db: Session,
    admin: Admin,
    activity_type: str,
    activity_detail: str = "",
    department: str = "ALL",
    year: str = "ALL",
    division: str = "ALL",
    subject: str = "General",
    duration_seconds: int = 0,
) -> None:
    """Record a staff website work item (with time spent, date, time, and day) into that Admin's daily_work table."""
    work_row = db.scalar(
        select(StaffDynamicTable).where(
            StaffDynamicTable.admin_id == admin.id,
            StaffDynamicTable.table_kind == "daily_work",
        )
    )
    if not work_row:
        provision_admin_default_tables(db, admin)
        work_row = db.scalar(
            select(StaffDynamicTable).where(
                StaffDynamicTable.admin_id == admin.id,
                StaffDynamicTable.table_kind == "daily_work",
            )
        )
    if not work_row:
        return

    meta = MetaData()
    tbl = _daily_work_table(work_row.table_name, meta)
    db.commit()
    meta.create_all(bind=db.get_bind())
    utc, d_str, t_str, day_str = _ist_parts()
    dur = max(0, int(duration_seconds or 0))
    db.execute(
        tbl.insert().values(
            admin_id=admin.id,
            staff_name=admin.name,
            activity_type=activity_type[:60],
            department=(department or "ALL")[:60],
            year=(year or "ALL")[:20],
            division=(division or "ALL")[:20],
            subject=(subject or "General")[:100],
            activity_detail=(activity_detail or "")[:1000],
            duration_seconds=dur,
            duration_display=_fmt_duration(dur),
            work_date=d_str,
            work_time=t_str,
            work_day=day_str,
            created_at=utc,
        )
    )
    db.commit()


def _target_class_tables(db: Session, admin: Admin, department: str = "ALL", year: str = "ALL", division: str = "ALL", subject: str = "General") -> list[Table]:
    rows = db.scalars(
        select(StaffDynamicTable).where(
            StaffDynamicTable.admin_id == admin.id,
            StaffDynamicTable.table_kind == "class_records",
        )
    ).all()
    if not rows:
        provision_admin_default_tables(db, admin)
        rows = db.scalars(
            select(StaffDynamicTable).where(
                StaffDynamicTable.admin_id == admin.id,
                StaffDynamicTable.table_kind == "class_records",
            )
        ).all()

    dept_l = (department or "ALL").strip().lower()
    subj_l = (subject or "General").strip().lower()
    div_l = (division or "ALL").strip().lower()
    matched = []
    for r in rows:
        rd, rs, rv = r.department.lower(), r.subject.lower(), r.division.lower()
        dept_ok = rd in ("all", dept_l) or dept_l in ("all", "") or rd in dept_l or dept_l in rd
        div_ok = rv in ("all", div_l) or div_l in ("all", "")
        subj_ok = rs in ("general", "all", subj_l) or subj_l in ("general", "all", "")
        if dept_ok and div_ok and subj_ok:
            matched.append(r)
    if not matched:
        matched = rows[:1]

    meta = MetaData()
    tbls = [_class_records_table(r.table_name, meta) for r in matched]
    db.commit()
    meta.create_all(bind=db.get_bind())
    return tbls


def log_class_instruction(
    db: Session,
    admin: Admin,
    record_type: str,
    title: str,
    detail: str,
    department: str = "ALL",
    year: str = "FE",
    division: str = "A",
    subject: str = "General",
    due_at: datetime | None = None,
) -> None:
    """Log staff-issued activity, assignment, announcement, or message into matching Admin dynamic tables."""
    utc, d_str, t_str, day_str = _ist_parts()
    class_lbl = f"{department}-{year}-{division}"
    for tbl in _target_class_tables(db, admin, department, year, division, subject):
        db.execute(
            tbl.insert().values(
                admin_id=admin.id,
                staff_name=admin.name,
                class_name=class_lbl[:60],
                subject=(subject or "General")[:100],
                record_type=record_type[:30],
                instruction_title=(title or "")[:220],
                instruction_detail=(detail or "")[:2000],
                due_at=due_at,
                instruction_date=d_str,
                instruction_time=t_str,
                instruction_day=day_str,
                student_id=None,
                student_name="",
                student_roll_number="",
                student_response="",
                submission_format="",
                submission_file_name="",
                submission_link="",
                is_video_sent=False,
                video_details="No video",
                submission_date="",
                submission_time="",
                submission_day="",
                submitted_at=None,
                is_late_submission=False,
                late_submission_student_data="",
                created_at=utc,
            )
        )
    db.commit()


def detect_video_info(file_name: str, content_type: str, link_url: str) -> tuple[bool, str]:
    fn = (file_name or "").strip()
    ct = (content_type or "").lower()
    lnk = (link_url or "").strip().lower()
    ext = ("." + fn.rsplit(".", 1)[-1].lower()) if "." in fn else ""
    if ext in VIDEO_EXTS or ct.startswith("video/"):
        return True, f"Video file sent: {fn} ({ct or ext})"
    if any(k in lnk for k in ("youtube.com", "youtu.be", "vimeo.com", "loom.com", ".mp4", ".webm", ".mov")):
        return True, f"Video link sent: {link_url[:180]}"
    return False, "No video"


def log_student_interaction_to_staff_tables(
    db: Session,
    admin_id: int | None,
    college: str,
    department: str,
    year: str,
    division: str,
    subject: str,
    record_type: str,
    instruction_title: str,
    student_id: int,
    student_name: str,
    roll_number: str,
    student_response: str = "",
    submission_format: str = "",
    file_name: str = "",
    link_url: str = "",
    content_type: str = "",
    due_at: datetime | None = None,
) -> tuple[bool, str]:
    """Store student response or submission (all formats, video indicator, late column) into the assigned teacher's dynamic tables."""
    utc, d_str, t_str, day_str = _ist_parts()
    is_video, video_details = detect_video_info(file_name, content_type, link_url)

    is_late = False
    late_data = ""
    if due_at is not None:
        due_utc = due_at if due_at.tzinfo else due_at.replace(tzinfo=timezone.utc)
        if utc > due_utc:
            is_late = True
            _, due_d, due_t, due_day = _ist_parts(due_utc)
            late_data = json.dumps(
                {
                    "status": "LATE_SUBMISSION",
                    "student_id": student_id,
                    "student_name": student_name,
                    "roll_number": roll_number,
                    "college": college,
                    "department": department,
                    "year": year,
                    "division": division,
                    "subject": subject,
                    "item_title": instruction_title,
                    "submission_format": submission_format,
                    "file_name": file_name,
                    "link_url": link_url,
                    "is_video_sent": is_video,
                    "video_details": video_details,
                    "due_ist": f"{due_d} {due_t} ({due_day})",
                    "submitted_ist": f"{d_str} {t_str} ({day_str})",
                },
                ensure_ascii=False,
            )

    admins = []
    if admin_id:
        a = db.get(Admin, admin_id)
        if a:
            admins = [a]
    if not admins:
        admins = db.scalars(select(Admin).where(Admin.college == college).limit(2)).all()

    class_lbl = f"{department}-{year}-{division}"
    for adm in admins:
        for tbl in _target_class_tables(db, adm, department, year, division, subject):
            db.execute(
                tbl.insert().values(
                    admin_id=adm.id,
                    staff_name=adm.name,
                    class_name=class_lbl[:60],
                    subject=(subject or "General")[:100],
                    record_type=record_type[:30],
                    instruction_title=(instruction_title or "")[:220],
                    instruction_detail="",
                    due_at=due_at,
                    instruction_date=d_str,
                    instruction_time=t_str,
                    instruction_day=day_str,
                    student_id=student_id,
                    student_name=(student_name or "")[:120],
                    student_roll_number=(roll_number or "")[:30],
                    student_response=(student_response or "")[:2000],
                    submission_format=(submission_format or "")[:60],
                    submission_file_name=(file_name or "")[:255],
                    submission_link=(link_url or "")[:500],
                    is_video_sent=is_video,
                    video_details=video_details[:255],
                    submission_date=d_str,
                    submission_time=t_str,
                    submission_day=day_str,
                    submitted_at=utc,
                    is_late_submission=is_late,
                    late_submission_student_data=late_data,
                    created_at=utc,
                )
            )
    db.commit()
    return is_late, late_data


def read_admin_tables_summary(db: Session, admin: Admin) -> dict:
    """Read all dynamically created SQL tables & recent rows for this Admin."""
    regs = db.scalars(
        select(StaffDynamicTable).where(StaffDynamicTable.admin_id == admin.id).order_by(StaffDynamicTable.id.asc())
    ).all()
    if not regs:
        provision_admin_default_tables(db, admin)
        regs = db.scalars(
            select(StaffDynamicTable).where(StaffDynamicTable.admin_id == admin.id).order_by(StaffDynamicTable.id.asc())
        ).all()

    meta = MetaData()
    class_records, daily_work = [], []
    for r in regs:
        try:
            if r.table_kind == "daily_work":
                tbl = _daily_work_table(r.table_name, meta)
                rows = db.execute(select(tbl).order_by(desc(tbl.c.id)).limit(40)).mappings().all()
                for row in rows:
                    item = dict(row)
                    item["table_name"] = r.table_name
                    if item.get("created_at"):
                        item["created_at"] = item["created_at"].isoformat()
                    daily_work.append(item)
            else:
                tbl = _class_records_table(r.table_name, meta)
                rows = db.execute(select(tbl).order_by(desc(tbl.c.id)).limit(40)).mappings().all()
                for row in rows:
                    item = dict(row)
                    item["table_name"] = r.table_name
                    for dk in ("due_at", "submitted_at", "created_at"):
                        if item.get(dk):
                            item[dk] = item[dk].isoformat()
                    class_records.append(item)
        except Exception:
            continue

    return {
        "tables": [
            {
                "table_name": r.table_name,
                "table_kind": r.table_kind,
                "department": r.department,
                "year": r.year,
                "division": r.division,
                "subject": r.subject,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in regs
        ],
        "class_records": class_records[:50],
        "daily_work": daily_work[:50],
    }
