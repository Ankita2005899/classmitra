"""Dynamic per-Student database table provisioning & logging (MySQL + SQLite compatible).

When a new Student creates an account, automatically provisions 2 tables:
1. `stu_submissions_<student_id>_<dept>`: Whole-year assignment & activity completion log
   with date, time, day, academic year, format, link/file, video flag & late status.
2. `stu_video_perf_<student_id>_<dept>`: Performance log while watching lecture videos
   and answering interactive questions shown inside the videos.
"""
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, String, Table, Text, desc, select
from sqlalchemy.orm import Session

from .db import Student, StudentDynamicTable

IST = timezone(timedelta(hours=5, minutes=30))


def _slug(val: str, max_len: int = 16) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (val or "").strip().lower()).strip("_")
    return (s[:max_len].strip("_") or "stu")


def _safe_name(prefix: str, student_id: int, suffix: str) -> str:
    raw = f"{prefix}_{int(student_id)}_{suffix}".lower()
    raw = re.sub(r"[^a-z0-9_]+", "_", raw)
    return re.sub(r"_+", "_", raw).strip("_")[:62]


def _ist_parts(dt: datetime | None = None) -> tuple[datetime, str, str, str]:
    utc = dt or datetime.now(timezone.utc)
    if utc.tzinfo is None:
        utc = utc.replace(tzinfo=timezone.utc)
    ist = utc.astimezone(IST)
    return utc, ist.strftime("%Y-%m-%d"), ist.strftime("%H:%M:%S"), ist.strftime("%A")


def _fmt_dur(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}m {s}s" if m else f"{s}s"
    h, m = divmod(m, 60)
    return f"{h}h {m}m {s}s"


def _submissions_table(name: str, meta: MetaData) -> Table:
    return Table(
        name,
        meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("student_id", Integer, nullable=False),
        Column("student_name", String(120), default=""),
        Column("roll_number", String(30), default=""),
        Column("department", String(60), default=""),
        Column("year", String(15), default="FE"),
        Column("division", String(15), default="A"),
        Column("academic_year", String(20), default=""),
        Column("subject", String(100), default="General"),
        Column("submission_type", String(30), default="assignment"),
        Column("item_title", String(220), default=""),
        Column("teacher_name", String(120), default=""),
        Column("submission_format", String(60), default=""),
        Column("file_name", String(255), default=""),
        Column("link_url", String(500), default=""),
        Column("is_video_sent", Boolean, default=False),
        Column("is_late_submission", Boolean, default=False),
        Column("submitted_date", String(15), default=""),
        Column("submitted_time", String(15), default=""),
        Column("submitted_day", String(20), default=""),
        Column("submitted_at", DateTime, nullable=False),
        extend_existing=True,
    )


def _video_perf_table(name: str, meta: MetaData) -> Table:
    return Table(
        name,
        meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("student_id", Integer, nullable=False),
        Column("student_name", String(120), default=""),
        Column("roll_number", String(30), default=""),
        Column("department", String(60), default=""),
        Column("year", String(15), default="FE"),
        Column("division", String(15), default="A"),
        Column("subject", String(100), default="General"),
        Column("lecture_id", Integer, nullable=True),
        Column("lecture_title", String(220), default=""),
        Column("video_asset_id", Integer, nullable=True),
        Column("question_index", Integer, default=1),
        Column("question_text", Text, default=""),
        Column("selected_option", String(240), default=""),
        Column("correct_option", String(240), default=""),
        Column("is_correct", Boolean, default=False),
        Column("watch_seconds", Integer, default=0),
        Column("watch_display", String(40), default="0s"),
        Column("score_pct", Integer, default=0),
        Column("watched_date", String(15), default=""),
        Column("watched_time", String(15), default=""),
        Column("watched_day", String(20), default=""),
        Column("recorded_at", DateTime, nullable=False),
        extend_existing=True,
    )


def _create_stu_table(db: Session, stu: Student, table_name: str, table_kind: str) -> Table:
    meta = MetaData()
    tbl = _submissions_table(table_name, meta) if table_kind == "submissions_year" else _video_perf_table(table_name, meta)
    existing = db.scalar(select(StudentDynamicTable).where(StudentDynamicTable.table_name == table_name))
    db.commit()
    meta.create_all(bind=db.get_bind())
    if not existing:
        db.add(
            StudentDynamicTable(
                student_id=stu.id,
                student_name=stu.name,
                table_name=table_name,
                table_kind=table_kind,
                department=(stu.department or "COMP")[:60],
                division=(stu.division or "A")[:20],
            )
        )
        db.commit()
    return tbl


def provision_student_default_tables(db: Session, stu: Student) -> dict:
    """Create both default tables for a newly signed-up Student (year submissions + video quiz performance)."""
    d_slug = _slug(stu.department, 12)
    sub_name = _safe_name("stu_submissions", stu.id, d_slug)
    vid_name = _safe_name("stu_video_perf", stu.id, d_slug)
    _create_stu_table(db, stu, sub_name, "submissions_year")
    _create_stu_table(db, stu, vid_name, "video_performance")
    return {"submissions_table": sub_name, "video_performance_table": vid_name}


def _get_stu_table(db: Session, stu: Student, kind: str) -> Table:
    reg = db.scalar(
        select(StudentDynamicTable).where(
            StudentDynamicTable.student_id == stu.id,
            StudentDynamicTable.table_kind == kind,
        )
    )
    if not reg:
        provision_student_default_tables(db, stu)
        reg = db.scalar(
            select(StudentDynamicTable).where(
                StudentDynamicTable.student_id == stu.id,
                StudentDynamicTable.table_kind == kind,
            )
        )
    meta = MetaData()
    tbl = _submissions_table(reg.table_name, meta) if kind == "submissions_year" else _video_perf_table(reg.table_name, meta)
    db.commit()
    meta.create_all(bind=db.get_bind())
    return tbl


def log_student_year_submission(
    db: Session,
    stu: Student,
    year: str,
    subject: str,
    submission_type: str,
    item_title: str,
    teacher_name: str,
    submission_format: str,
    file_name: str,
    link_url: str,
    is_video_sent: bool,
    is_late: bool,
) -> None:
    tbl = _get_stu_table(db, stu, "submissions_year")
    utc, d_s, t_s, day_s = _ist_parts()
    acad_yr = f"{utc.year}-{str((utc.year + 1) % 100).zfill(2)}"
    db.execute(
        tbl.insert().values(
            student_id=stu.id,
            student_name=stu.name,
            roll_number=stu.roll_number,
            department=stu.department,
            year=(year or "FE")[:15],
            division=stu.division,
            academic_year=acad_yr,
            subject=(subject or "General")[:100],
            submission_type=(submission_type or "assignment")[:30],
            item_title=(item_title or "")[:220],
            teacher_name=(teacher_name or "")[:120],
            submission_format=(submission_format or "")[:60],
            file_name=(file_name or "")[:255],
            link_url=(link_url or "")[:500],
            is_video_sent=bool(is_video_sent),
            is_late_submission=bool(is_late),
            submitted_date=d_s,
            submitted_time=t_s,
            submitted_day=day_s,
            submitted_at=utc,
        )
    )
    db.commit()


def log_student_video_performance(
    db: Session,
    stu: Student,
    year: str,
    subject: str,
    lecture_id: int | None,
    lecture_title: str,
    video_asset_id: int | None,
    question_index: int,
    question_text: str,
    selected_option: str,
    correct_option: str,
    is_correct: bool,
    watch_seconds: int,
) -> dict:
    tbl = _get_stu_table(db, stu, "video_performance")
    utc, d_s, t_s, day_s = _ist_parts()
    score = 100 if is_correct else 0
    dur = max(0, int(watch_seconds or 0))
    db.execute(
        tbl.insert().values(
            student_id=stu.id,
            student_name=stu.name,
            roll_number=stu.roll_number,
            department=stu.department,
            year=(year or "FE")[:15],
            division=stu.division,
            subject=(subject or "General")[:100],
            lecture_id=lecture_id,
            lecture_title=(lecture_title or "Lecture Video")[:220],
            video_asset_id=video_asset_id,
            question_index=max(1, int(question_index or 1)),
            question_text=(question_text or "")[:1000],
            selected_option=(selected_option or "")[:240],
            correct_option=(correct_option or "")[:240],
            is_correct=bool(is_correct),
            watch_seconds=dur,
            watch_display=_fmt_dur(dur),
            score_pct=score,
            watched_date=d_s,
            watched_time=t_s,
            watched_day=day_s,
            recorded_at=utc,
        )
    )
    db.commit()
    return {
        "saved": True,
        "is_correct": bool(is_correct),
        "watch_display": _fmt_dur(dur),
        "watched_date": d_s,
        "watched_time": t_s,
        "watched_day": day_s,
    }


def read_student_tables_summary(db: Session, stu: Student) -> dict:
    regs = db.scalars(
        select(StudentDynamicTable).where(StudentDynamicTable.student_id == stu.id).order_by(StudentDynamicTable.id.asc())
    ).all()
    if not regs:
        provision_student_default_tables(db, stu)
        regs = db.scalars(
            select(StudentDynamicTable).where(StudentDynamicTable.student_id == stu.id).order_by(StudentDynamicTable.id.asc())
        ).all()

    meta = MetaData()
    sub_rows, vid_rows = [], []
    for r in regs:
        try:
            if r.table_kind == "submissions_year":
                tbl = _submissions_table(r.table_name, meta)
                for row in db.execute(select(tbl).order_by(desc(tbl.c.id)).limit(80)).mappings().all():
                    it = dict(row)
                    it["table_name"] = r.table_name
                    if it.get("submitted_at"):
                        it["submitted_at"] = it["submitted_at"].isoformat()
                    sub_rows.append(it)
            else:
                tbl = _video_perf_table(r.table_name, meta)
                for row in db.execute(select(tbl).order_by(desc(tbl.c.id)).limit(80)).mappings().all():
                    it = dict(row)
                    it["table_name"] = r.table_name
                    if it.get("recorded_at"):
                        it["recorded_at"] = it["recorded_at"].isoformat()
                    vid_rows.append(it)
        except Exception:
            continue

    correct_cnt = sum(1 for v in vid_rows if v.get("is_correct"))
    total_q = len(vid_rows)
    return {
        "tables": [{"table_name": r.table_name, "table_kind": r.table_kind} for r in regs],
        "year_submissions": sub_rows,
        "video_performance": vid_rows,
        "stats": {
            "total_submissions": len(sub_rows),
            "questions_answered": total_q,
            "correct_answers": correct_cnt,
            "accuracy_pct": round(correct_cnt * 100 / total_q) if total_q else 0,
            "total_watch_seconds": sum(int(v.get("watch_seconds") or 0) for v in vid_rows),
        },
    }
