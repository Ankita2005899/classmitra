"""Strict Admin vs Student Management:
- Student attendance (view-only for students; Admins update/increment attendance)
- Universal Assignment & Activity submissions (any file format and/or link, tagged with full student identity)
- Staff Subject Allocation & routed Staff Inbox
- Admin Deep Student Lookup (Department / Year / Division / Name / Roll search)
"""
import html as _html
import json
import re
import urllib.parse
import urllib.request
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import (
    Admin, AnnouncementResponse, Base, ClassAnnouncement, HodSlotAllotment, LessonFile,
    PublishedLecture, StaffAllocation, StaffInstruction, Student,
    StudentAttendance, StudentSubmission, SubjectLectureLog, SubjectProject,
    SubjectSyllabusUnit, TimetableImage, UserProfile, UserProfilePhoto, engine,
    ensure_announcement_columns, ensure_student_year_column, get_db,
)
from .lectures import _decode_user
from .staff_tables import (
    detect_video_info, log_class_instruction, log_staff_work,
    log_student_interaction_to_staff_tables, provision_class_subject_table,
    read_admin_tables_summary,
)
from .student_tables import (
    log_student_video_performance, log_student_year_submission,
    read_student_tables_summary,
)

router = APIRouter(prefix="/api/manage", tags=["management"])
SUBMISSION_DIR = Path(__file__).resolve().parents[1] / "uploads" / "submissions"
PROFILE_DIR = Path(__file__).resolve().parents[1] / "uploads" / "profiles"
TIMETABLE_DIR = Path(__file__).resolve().parents[1] / "uploads" / "timetables"
PROJECT_DIR = Path(__file__).resolve().parents[1] / "uploads" / "projects"
_tables_ok = False

DEPT_ALIASES = {
    "COMP": "COMP", "COMPUTER": "COMP", "CS": "COMP",
    "IT": "IT",
    "AIDS": "AIDS", "AI": "AIDS", "DS": "AIDS",
    "ENTC": "ENTC", "ETC": "ENTC", "ELECTRONICS": "ENTC",
    "MECH": "MECH", "MECHANICAL": "MECH",
    "CIVIL": "CIVIL",
    "ELEC": "ELEC", "ELECTRICAL": "ELEC",
}
YEAR_SET = {"FE", "SE", "TE", "BE"}
DIV_SET = {"A", "B", "C", "D"}
DEFAULT_SUBS = ["Subject 1", "Subject 2", "Subject 3", "Subject 4", "Subject 5", "Subject 6"]


def _now():
    return datetime.now(timezone.utc)


def _ensure():
    global _tables_ok
    if not _tables_ok:
        Base.metadata.create_all(bind=engine)
        ensure_student_year_column()
        ensure_announcement_columns()
        _tables_ok = True


def _as_utc(dt: datetime | None) -> datetime:
    if not dt:
        return _now()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_hod_admin(admin: Admin) -> bool:
    d = (getattr(admin, "designation", "") or "").strip().lower()
    return "hod" in d or "head of department" in d or "head of dept" in d


def _normalize_year(val: str | None, fallback: str = "FE") -> str:
    s = (val or "").strip().upper()
    if not s:
        return fallback
    for code, tokens in (
        ("BE", ("BE", "B.E", "BTECH", "B.TECH", "BY", "BT", "FINAL", "FOURTH", "4TH")),
        ("TE", ("TE", "T.E", "TY", "THIRD", "3RD")),
        ("SE", ("SE", "S.E", "SY", "SECOND", "2ND")),
        ("FE", ("FE", "F.E", "FY", "FIRST", "1ST")),
    ):
        if any(t in s for t in tokens):
            return code
    return s[:10] if s in YEAR_SET else fallback


def _student_year(db: Session, student: Student) -> str:
    ext = db.scalar(select(UserProfile).where(UserProfile.role == "student", UserProfile.user_id == student.id))
    if ext and ext.qualification:
        parsed = _normalize_year(ext.qualification, "")
        if parsed in YEAR_SET:
            return parsed
    return _normalize_year(getattr(student, "year", "FE"), "FE")


def _admin(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> Admin:
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if role != "admin" or not user:
        raise HTTPException(401, "Please log in as an admin.")
    return user


def _student(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> Student:
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if role != "student" or not user:
        raise HTTPException(401, "Please log in as a student.")
    return user


def _dept_code(val: str | None) -> str:
    s = re.sub(r"[^A-Za-z]", "", (val or "").upper())
    if s in DEPT_ALIASES:
        return DEPT_ALIASES[s]
    for k, v in DEPT_ALIASES.items():
        if k in s:
            return v
    return (val or "COMP").strip()[:20].upper()


def _sub_out(s: StudentSubmission) -> dict:
    return {
        "id": s.id,
        "student_id": s.student_id,
        "student_name": s.student_name,
        "roll_number": s.roll_number,
        "college": s.college,
        "department": s.department,
        "year": s.year,
        "division": s.division,
        "submission_type": s.submission_type,
        "item_title": s.item_title,
        "subject": s.subject,
        "allocated_admin_id": s.allocated_admin_id,
        "allocated_teacher_name": s.allocated_teacher_name,
        "link_url": s.link_url,
        "file_name": s.original_name,
        "size": s.size_bytes,
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else "",
    }


def _find_allocated_staff(db: Session, college: str, subject: str, dept: str, div: str):
    allocs = db.scalars(select(StaffAllocation).where(StaffAllocation.college == college)).all()
    subj_l = (subject or "").strip().lower()
    d_code = _dept_code(dept)
    dv = (div or "A").strip().upper()
    best = None
    best_score = -1
    for al in allocs:
        if al.subject.strip().lower() != subj_l:
            continue
        score = 1
        al_d = _dept_code(al.department) if al.department != "ALL" else "ALL"
        if al_d == d_code:
            score += 4
        elif al.department != "ALL":
            continue
        if al.division.upper() == dv:
            score += 2
        elif al.division.upper() != "ALL":
            continue
        if score > best_score:
            best_score, best = score, al
    if best:
        return best.admin_id, best.staff_name
    # Fallback: match any Admin in the same college whose departments include this dept/subject
    admins = db.scalars(select(Admin).where(Admin.college == college)).all()
    for a in admins:
        if subj_l in (a.departments or "").lower() or d_code.lower() in (a.departments or "").lower():
            return a.id, a.name
    return None, "Unassigned Staff"


# ================= STUDENT ENDPOINTS (Attendance View-Only + Universal Submissions) =================
@router.get("/student/overview")
def student_overview(student: Student = Depends(_student), db: Session = Depends(get_db)):
    """Read-only attendance + student profile + submitted assignments/activities."""
    stu_yr = _student_year(db, student)
    stu_dept = _dept_code(student.department)
    stu_div = (student.division or "A").strip().upper()
    att_rows = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == student.id)).all()
    by_sub = {r.subject: {"subject": r.subject, "present": r.present_count, "total": r.total_count} for r in att_rows}
    slot_subjs = []
    for sl in db.scalars(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == student.college,
            HodSlotAllotment.department == stu_dept,
            HodSlotAllotment.year == stu_yr,
            HodSlotAllotment.division == stu_div,
        )
    ).all():
        if sl.subject and sl.subject not in slot_subjs:
            slot_subjs.append(sl.subject)
    base_subs = slot_subjs if slot_subjs else DEFAULT_SUBS
    attendance = [by_sub.get(s, {"subject": s, "present": 0, "total": 0}) for s in base_subs]
    for k, v in by_sub.items():
        if k not in base_subs:
            attendance.append(v)

    subs = db.scalars(
        select(StudentSubmission).where(StudentSubmission.student_id == student.id).order_by(StudentSubmission.id.desc())
    ).all()
    return {
        "student": {
            "id": student.id,
            "name": student.name,
            "roll_number": student.roll_number,
            "college": student.college,
            "department": student.department,
            "year": _student_year(db, student),
            "division": student.division,
            "email": student.email,
        },
        "attendance": attendance,
        "submissions": [_sub_out(s) for s in subs],
    }


@router.post("/student/submit", status_code=201)
async def student_submit(
    submission_type: str = Form(default="assignment"),
    subject: str = Form(...),
    item_title: str = Form(...),
    link_url: str = Form(default=""),
    year: str = Form(default="FE"),
    file: UploadFile | None = File(default=None),
    student: Student = Depends(_student),
    db: Session = Depends(get_db),
):
    """Allow student to submit ANY file format and/or link for an Assignment or Activity, routed to subject staff."""
    link_clean = (link_url or "").strip()[:500]
    has_file = bool(file and file.filename)
    if not link_clean and not has_file:
        raise HTTPException(422, "Please attach any file or paste a submission link.")

    orig_name, stored_name, ctype, size = "", "", "", 0
    if has_file:
        SUBMISSION_DIR.mkdir(parents=True, exist_ok=True)
        orig_name = (Path(file.filename).name)[:200] or "submission"
        suffix = Path(orig_name).suffix[:16]
        stored_name = uuid.uuid4().hex + suffix
        path = SUBMISSION_DIR / stored_name
        limit_mb = get_settings().max_upload_mb
        try:
            with open(path, "wb") as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit_mb * 1024 * 1024:
                        raise HTTPException(413, f"File is larger than {limit_mb} MB.")
                    out.write(chunk)
            if size == 0:
                raise HTTPException(422, "Uploaded file is empty.")
        except HTTPException:
            path.unlink(missing_ok=True)
            raise
        ctype = (file.content_type or "application/octet-stream")[:120]

    stype = "activity" if (submission_type or "").strip().lower() == "activity" else "assignment"
    alloc_id, alloc_name = _find_allocated_staff(db, student.college, subject, student.department, student.division)

    ext = Path(orig_name).suffix.lower() if orig_name else ""
    fmt_parts = []
    if link_clean:
        fmt_parts.append("link")
    if orig_name:
        fmt_parts.append(ext or (ctype or "file"))
    sub_format = " + ".join(fmt_parts) or "text"

    # Look up matching staff instruction deadline (if issued for this item/subject)
    yr_clean = (year or "FE").strip().upper()[:10] or "FE"
    clean_title = (item_title or f"{subject} {stype}").strip()[:200]
    clean_subj = (subject or "Subject 1").strip()[:100]
    matched_inst = db.scalar(
        select(StaffInstruction)
        .where(
            StaffInstruction.college == student.college,
            StaffInstruction.subject == clean_subj,
            StaffInstruction.title == clean_title,
            StaffInstruction.due_at.is_not(None),
        )
        .order_by(StaffInstruction.id.desc())
    )
    if not matched_inst:
        matched_inst = db.scalar(
            select(StaffInstruction)
            .where(
                StaffInstruction.college == student.college,
                StaffInstruction.subject == clean_subj,
                StaffInstruction.record_type == stype,
                StaffInstruction.due_at.is_not(None),
            )
            .order_by(StaffInstruction.id.desc())
        )
    due_dt = matched_inst.due_at if matched_inst else None

    row = StudentSubmission(
        student_id=student.id,
        student_name=student.name,
        roll_number=student.roll_number,
        college=student.college,
        department=student.department,
        year=yr_clean,
        division=student.division,
        submission_type=stype,
        item_title=clean_title,
        subject=clean_subj,
        allocated_admin_id=alloc_id,
        allocated_teacher_name=alloc_name,
        link_url=link_clean,
        original_name=orig_name,
        stored_name=stored_name,
        content_type=ctype,
        size_bytes=size,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    is_video, video_det = detect_video_info(orig_name, ctype, link_clean)
    is_late, late_data = log_student_interaction_to_staff_tables(
        db=db,
        admin_id=alloc_id,
        college=student.college,
        department=student.department,
        year=yr_clean,
        division=student.division,
        subject=clean_subj,
        record_type=stype,
        instruction_title=clean_title,
        student_id=student.id,
        student_name=student.name,
        roll_number=student.roll_number,
        student_response=f"Submitted {stype} ({sub_format})",
        submission_format=sub_format,
        file_name=orig_name,
        link_url=link_clean,
        content_type=ctype,
        due_at=due_dt,
    )
    try:
        log_student_year_submission(
            db=db, stu=student, year=yr_clean, subject=clean_subj, submission_type=stype,
            item_title=clean_title, teacher_name=alloc_name, submission_format=sub_format,
            file_name=orig_name, link_url=link_clean, is_video_sent=is_video, is_late=is_late,
        )
    except Exception:
        pass
    out = _sub_out(row)
    out.update({
        "submission_format": sub_format,
        "is_video_sent": is_video,
        "video_details": video_det,
        "is_late_submission": is_late,
        "late_submission_student_data": late_data,
    })
    return out


# ================= ADMIN ENDPOINTS (Attendance Control, Staff Allocation, Submissions, Student Search) =================
class AttendanceMarkIn(BaseModel):
    student_id: int | None = None
    roll_number: str = ""
    student_name: str = ""
    department: str = "COMP"
    year: str = "FE"
    division: str = "A"
    subject: str = "Subject 1"
    present_delta: int = 1
    total_delta: int = 1


@router.post("/admin/attendance")
def admin_mark_attendance(b: AttendanceMarkIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    """Strictly Admin-side endpoint to increment/update a student's attendance."""
    stu = None
    if b.student_id:
        stu = db.get(Student, b.student_id)
    if not stu and b.roll_number:
        stu = db.scalar(select(Student).where(
            Student.college == admin.college,
            Student.roll_number == b.roll_number.strip(),
            Student.division == b.division.strip().upper(),
        ))
    if not stu or stu.college != admin.college:
        raise HTTPException(404, "Registered student not found in your college for attendance update.")

    row = db.scalar(select(StudentAttendance).where(
        StudentAttendance.student_id == stu.id,
        StudentAttendance.subject == b.subject.strip(),
    ))
    if not row:
        row = StudentAttendance(
            student_id=stu.id, college=admin.college, department=stu.department,
            year=b.year.strip().upper()[:10] or "FE", division=stu.division,
            roll_number=stu.roll_number, student_name=stu.name, subject=b.subject.strip()[:100],
            present_count=0, total_count=0,
        )
        db.add(row)
    row.present_count = max(0, row.present_count + b.present_delta)
    if b.total_delta < 0 and b.present_delta <= 0:
        row.total_count = max(row.present_count, row.total_count + b.total_delta)
    else:
        row.total_count = max(row.present_count, row.total_count + max(b.present_delta, b.total_delta))
    row.updated_at = _now()
    db.commit()
    try:
        log_staff_work(db, admin, "mark_attendance", f"{stu.name} (Roll {stu.roll_number}): {row.present_count}/{row.total_count}",
                       department=stu.department, year=b.year, division=stu.division, subject=row.subject)
    except Exception:
        pass
    return {"student_id": stu.id, "subject": row.subject, "present": row.present_count, "total": row.total_count}


class StaffAllocIn(BaseModel):
    staff_email: str
    subject: str
    department: str = "ALL"
    year: str = "ALL"
    division: str = "ALL"


@router.get("/admin/staff")
def list_staff_allocations(admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    admins = db.scalars(select(Admin).where(Admin.college == admin.college).order_by(Admin.name)).all()
    allocs = db.scalars(select(StaffAllocation).where(StaffAllocation.college == admin.college).order_by(StaffAllocation.id.desc())).all()
    return {
        "current_admin": {"id": admin.id, "name": admin.name, "email": admin.email, "designation": admin.designation},
        "staff_list": [{"id": a.id, "name": a.name, "email": a.email, "designation": a.designation, "departments": a.departments} for a in admins],
        "allocations": [
            {
                "id": al.id, "admin_id": al.admin_id, "staff_name": al.staff_name, "staff_email": al.staff_email,
                "department": al.department, "year": al.year, "division": al.division, "subject": al.subject,
            }
            for al in allocs
        ],
    }


@router.post("/admin/staff", status_code=201)
def allocate_staff(b: StaffAllocIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    target = db.scalar(select(Admin).where(Admin.college == admin.college, Admin.email == b.staff_email.strip().lower()))
    if not target:
        raise HTTPException(404, "No enrolled staff member found with that email in your college.")
    al = StaffAllocation(
        admin_id=target.id, college=admin.college, staff_name=target.name, staff_email=target.email,
        department=(b.department or "ALL").strip().upper()[:20],
        year=(b.year or "ALL").strip().upper()[:10],
        division=(b.division or "ALL").strip().upper()[:10],
        subject=(b.subject or "Subject 1").strip()[:100],
    )
    db.add(al)
    db.commit()
    db.refresh(al)

    # Also route any existing matching unallocated submissions to this staff member
    existing = db.scalars(select(StudentSubmission).where(
        StudentSubmission.college == admin.college,
        StudentSubmission.subject == al.subject,
    )).all()
    for s in existing:
        if (al.division == "ALL" or al.division == s.division.upper()) and (al.department == "ALL" or _dept_code(al.department) == _dept_code(s.department)):
            s.allocated_admin_id = target.id
            s.allocated_teacher_name = target.name
    db.commit()
    cls_table = provision_class_subject_table(db, target, al.department, al.year, al.division, al.subject)
    try:
        log_staff_work(db, admin, "assign_staff", f"Assigned {target.name} to {al.subject} -> table {cls_table}",
                       department=al.department, year=al.year, division=al.division, subject=al.subject)
    except Exception:
        pass
    return {"id": al.id, "staff_name": al.staff_name, "subject": al.subject, "department": al.department, "year": al.year, "division": al.division, "table_name": cls_table}


@router.delete("/admin/staff/{alloc_id}")
def delete_allocation(alloc_id: int, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    al = db.get(StaffAllocation, alloc_id)
    if not al or al.college != admin.college:
        raise HTTPException(404, "Allocation not found.")
    db.delete(al)
    db.commit()
    return {"deleted": alloc_id}


@router.get("/admin/submissions")
def admin_submissions(scope: str = Query(default="mine"), admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    """Show submissions routed specifically to the logged-in teacher's allocated subjects (or all college submissions if requested)."""
    rows = db.scalars(
        select(StudentSubmission).where(StudentSubmission.college == admin.college).order_by(StudentSubmission.id.desc())
    ).all()
    if scope == "mine":
        my_allocs = db.scalars(select(StaffAllocation).where(StaffAllocation.admin_id == admin.id)).all()
        my_subs = {a.subject.strip().lower() for a in my_allocs}
        filtered = [r for r in rows if r.allocated_admin_id == admin.id or (my_subs and r.subject.strip().lower() in my_subs)]
        # If no staff allocations are configured yet at this college, still show rows where this admin is allocated or fallback info
        return {"scope": "mine", "allocated_subjects": sorted(my_subs), "submissions": [_sub_out(r) for r in filtered]}
    return {"scope": "all", "allocated_subjects": [], "submissions": [_sub_out(r) for r in rows]}


@router.get("/admin/students")
def admin_students_by_div(
    department: str = "",
    year: str = "",
    division: str = "",
    subject: str = "",
    admin: Admin = Depends(_admin),
    db: Session = Depends(get_db),
):
    """Real registered students in this college (filtered by dept/year/division) + attendance & submission counts."""
    students = db.scalars(select(Student).where(Student.college == admin.college).order_by(Student.roll_number)).all()
    d_target = _dept_code(department) if department else ""
    y_target = _normalize_year(year, "") if (year or "").strip() else ""
    dv_target = division.strip().upper()
    subj_target = (subject or "").strip().lower()
    out = []
    for s in students:
        if d_target and _dept_code(s.department) != d_target:
            continue
        s_yr = _student_year(db, s)
        if y_target and s_yr != y_target:
            continue
        if dv_target and s.division.upper() != dv_target:
            continue
        atts = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == s.id)).all()
        tot_p = sum(a.present_count for a in atts)
        tot_c = sum(a.total_count for a in atts)
        subj_row = next((a for a in atts if a.subject.strip().lower() == subj_target), None) if subj_target else None
        sp = subj_row.present_count if subj_row else 0
        st = subj_row.total_count if subj_row else 0
        sub_cnt = len(db.scalars(select(StudentSubmission).where(StudentSubmission.student_id == s.id)).all())
        out.append({
            "id": s.id, "roll_number": s.roll_number, "name": s.name, "department": s.department,
            "year": s_yr, "division": s.division, "email": s.email,
            "present": tot_p, "total": tot_c, "pct": round(tot_p * 100 / tot_c) if tot_c else 0,
            "subject_present": sp, "subject_total": st, "subject_pct": round(sp * 100 / st) if st else 0,
            "submissions_count": sub_cnt,
        })
    return out


@router.get("/admin/presenti-roster")
def admin_presenti_roster(
    department: str = "",
    year: str = "",
    division: str = "",
    subject: str = "",
    admin: Admin = Depends(_admin),
    db: Session = Depends(get_db),
):
    """Return enrolled division students with full details + faculty's allotted subject(s) for checkbox Presenti."""
    _ensure()
    alloc_rows = db.scalars(
        select(StaffAllocation).where(StaffAllocation.college == admin.college, StaffAllocation.admin_id == admin.id)
    ).all()
    slot_rows = db.scalars(
        select(HodSlotAllotment).where(HodSlotAllotment.college == admin.college, HodSlotAllotment.staff_admin_id == admin.id)
    ).all()

    faculty_scopes = []
    seen_scopes = set()
    for src in list(slot_rows) + list(alloc_rows):
        d = _dept_code(src.department) if getattr(src, "department", "") and src.department != "ALL" else ""
        y = (getattr(src, "year", "") or "").upper()
        dv = (getattr(src, "division", "") or "").upper()
        if d and y in YEAR_SET and dv in DIV_SET and (d, y, dv) not in seen_scopes:
            seen_scopes.add((d, y, dv))
            faculty_scopes.append({"department": d, "year": y, "division": dv})

    d_target = _dept_code(department) if (department or "").strip() else (
        faculty_scopes[0]["department"] if faculty_scopes else _dept_code((admin.departments or "COMP").split(",")[0])
    )
    y_target = _normalize_year(year, "") if (year or "").strip() else (
        faculty_scopes[0]["year"] if faculty_scopes else "FE"
    )
    dv_target = (division or "").strip().upper() or (faculty_scopes[0]["division"] if faculty_scopes else "A")

    faculty_subjects = []
    for src in list(slot_rows) + list(alloc_rows):
        sd = _dept_code(src.department) if getattr(src, "department", "") and src.department != "ALL" else "ALL"
        sy = (getattr(src, "year", "") or "ALL").upper()
        sdv = (getattr(src, "division", "") or "ALL").upper()
        if sd in ("ALL", d_target) and sy in ("ALL", y_target) and sdv in ("ALL", dv_target):
            if src.subject and src.subject not in faculty_subjects:
                faculty_subjects.append(src.subject)

    if not faculty_subjects:
        for src in list(slot_rows) + list(alloc_rows):
            if src.subject and src.subject not in faculty_subjects:
                faculty_subjects.append(src.subject)

    div_subjects = []
    for sl in db.scalars(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == admin.college,
            HodSlotAllotment.department == d_target,
            HodSlotAllotment.year == y_target,
            HodSlotAllotment.division == dv_target,
        )
    ).all():
        if sl.subject and sl.subject not in div_subjects:
            div_subjects.append(sl.subject)

    avail = faculty_subjects or div_subjects or DEFAULT_SUBS
    sel_subj = (subject or "").strip()
    if not sel_subj:
        sel_subj = avail[0]
    subj_lower = sel_subj.lower()

    students = db.scalars(select(Student).where(Student.college == admin.college).order_by(Student.roll_number)).all()
    roster = []
    for s in students:
        if _dept_code(s.department) != d_target:
            continue
        s_yr = _student_year(db, s)
        if s_yr != y_target:
            continue
        if (s.division or "A").strip().upper() != dv_target:
            continue
        atts = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == s.id)).all()
        tot_p = sum(a.present_count for a in atts)
        tot_c = sum(a.total_count for a in atts)
        s_row = next((a for a in atts if a.subject.strip().lower() == subj_lower), None)
        sp = s_row.present_count if s_row else 0
        st = s_row.total_count if s_row else 0
        roster.append({
            "id": s.id,
            "roll_number": s.roll_number,
            "name": s.name,
            "email": s.email,
            "college": s.college,
            "department": s.department,
            "department_code": d_target,
            "year": s_yr,
            "division": s.division,
            "subject_present": sp,
            "subject_total": st,
            "subject_pct": round(sp * 100 / st) if st else 0,
            "overall_present": tot_p,
            "overall_total": tot_c,
            "overall_pct": round(tot_p * 100 / tot_c) if tot_c else 0,
        })

    return {
        "department": d_target,
        "year": y_target,
        "division": dv_target,
        "selected_subject": sel_subj,
        "faculty_subjects": faculty_subjects,
        "division_subjects": div_subjects,
        "faculty_scopes": faculty_scopes,
        "students": roster,
    }


@router.get("/admin/student-lookup")
def student_lookup(q: str = Query(default=""), admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    """Smart search: supports 'COMP', 'COMP Riya', 'COMP FE A Riya', 'COMP FE A 21', etc."""
    raw = (q or "").strip()
    tokens = [t for t in re.split(r"[\s,/|]+", raw) if t]
    dept_f, year_f, div_f, name_or_roll = "", "", "", []
    for tk in tokens:
        up = tk.upper()
        if not dept_f and up in DEPT_ALIASES:
            dept_f = DEPT_ALIASES[up]
        elif not year_f and up in YEAR_SET:
            year_f = up
        elif not div_f and up in DIV_SET and len(tokens) >= 2:
            div_f = up
        else:
            name_or_roll.append(tk.lower())

    students = db.scalars(select(Student).where(Student.college == admin.college).order_by(Student.department, Student.division, Student.roll_number)).all()
    all_subs = db.scalars(select(StudentSubmission).where(StudentSubmission.college == admin.college).order_by(StudentSubmission.id.desc())).all()
    all_atts = db.scalars(select(StudentAttendance).where(StudentAttendance.college == admin.college)).all()

    results = []
    for stu in students:
        s_dept = _dept_code(stu.department)
        s_div = stu.division.upper()
        s_subs = [x for x in all_subs if x.student_id == stu.id]
        s_atts = [x for x in all_atts if x.student_id == stu.id]
        stu_years = {x.year.upper() for x in s_subs} | {x.year.upper() for x in s_atts}

        if dept_f and s_dept != dept_f:
            continue
        if div_f and s_div != div_f:
            continue
        if year_f and stu_years and year_f not in stu_years:
            continue
        hay = f"{stu.name} {stu.roll_number} {stu.email} {stu.department} {stu.division}".lower()
        if any(nr not in hay for nr in name_or_roll):
            continue

        tot_p = sum(a.present_count for a in s_atts)
        tot_c = sum(a.total_count for a in s_atts)
        results.append({
            "student": {
                "id": stu.id,
                "name": stu.name,
                "roll_number": stu.roll_number,
                "college": stu.college,
                "department": stu.department,
                "division": stu.division,
                "email": stu.email,
                "years": sorted(stu_years) if stu_years else ["FE"],
            },
            "attendance_summary": {"present": tot_p, "total": tot_c, "pct": round(tot_p * 100 / tot_c) if tot_c else 0},
            "attendance_by_subject": [{"subject": a.subject, "present": a.present_count, "total": a.total_count} for a in s_atts],
            "submissions_count": len(s_subs),
            "assignments_count": sum(1 for x in s_subs if x.submission_type == "assignment"),
            "activities_count": sum(1 for x in s_subs if x.submission_type == "activity"),
            "submissions": [_sub_out(x) for x in s_subs],
        })

    return {
        "parsed": {"department": dept_f, "year": year_f, "division": div_f, "query": " ".join(name_or_roll)},
        "count": len(results),
        "students": results,
    }


@router.get("/submissions/{sub_id}/download")
def download_submission(sub_id: int, token: str = Query(default=""), authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _ensure()
    role, user = _decode_user(authorization, token, db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    row = db.get(StudentSubmission, sub_id)
    if not row or row.college != user.college or not row.stored_name:
        raise HTTPException(404, "Submitted file not found.")
    if role == "student" and row.student_id != user.id:
        raise HTTPException(403, "You can only download your own submission.")
    path = SUBMISSION_DIR / row.stored_name
    if not path.is_file():
        raise HTTPException(404, "File missing on server.")
    return FileResponse(path, filename=row.original_name, media_type="application/octet-stream")


# ================= PERSONAL PROFILE & PHOTO + DB NEWS/ANNOUNCEMENTS =================
def _photo_url(db: Session, role: str, user_id: int) -> str:
    row = db.scalar(select(UserProfilePhoto).where(UserProfilePhoto.role == role, UserProfilePhoto.user_id == user_id))
    if not row:
        return ""
    v = int(row.updated_at.timestamp()) if row.updated_at else 1
    return f"/api/manage/profile/photo/{role}/{user_id}?v={v}"


class ProfileUpdateIn(BaseModel):
    full_name: str = ""
    phone: str = ""
    city: str = ""
    qualification: str = ""
    specialization: str = ""
    bio: str = ""
    portfolio_url: str = ""


@router.get("/profile")
def get_profile(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    photo = _photo_url(db, role, user.id)
    ext = db.scalar(select(UserProfile).where(UserProfile.role == role, UserProfile.user_id == user.id))
    extra = {
        "phone": ext.phone if ext and ext.phone else getattr(user, "phone", ""),
        "city": ext.city if ext else "",
        "qualification": ext.qualification if ext else "",
        "specialization": ext.specialization if ext else "",
        "bio": ext.bio if ext else "",
        "portfolio_url": ext.portfolio_url if ext else "",
        "profile_completed": bool(ext.profile_completed) if ext else False,
    }
    if role == "student":
        return {
            "role": "student",
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "college": user.college,
            "department": user.department,
            "year": _student_year(db, user),
            "division": user.division,
            "roll_number": user.roll_number,
            "photo_url": photo,
            **extra,
        }
    return {
        "role": "admin",
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "college": user.college,
        "employee_id": user.employee_id,
        "designation": user.designation,
        "departments": user.departments,
        "photo_url": photo,
        **extra,
    }


@router.post("/profile")
def save_profile(b: ProfileUpdateIn, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    if b.full_name.strip():
        user.name = b.full_name.strip()[:100]
    if role == "admin" and b.phone.strip():
        user.phone = b.phone.strip()[:20]
    if role == "student":
        parsed_yr = _normalize_year(b.qualification, "")
        if parsed_yr in YEAR_SET:
            user.year = parsed_yr
    ext = db.scalar(select(UserProfile).where(UserProfile.role == role, UserProfile.user_id == user.id))
    if not ext:
        ext = UserProfile(role=role, user_id=user.id)
        db.add(ext)
    ext.phone = b.phone.strip()[:30]
    ext.city = b.city.strip()[:80]
    ext.qualification = b.qualification.strip()[:120]
    ext.specialization = b.specialization.strip()[:180]
    ext.bio = b.bio.strip()[:1000]
    ext.portfolio_url = b.portfolio_url.strip()[:300]
    ext.profile_completed = True
    ext.updated_at = _now()
    db.commit()
    return get_profile(authorization=authorization, db=db)


@router.post("/profile/photo")
async def upload_profile_photo(
    file: UploadFile = File(...),
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    ctype = (file.content_type or "").lower()
    if not ctype.startswith("image/"):
        raise HTTPException(422, "Please select an image file (JPG, PNG, or WebP).")
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "photo.jpg").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        ext = ".jpg"
    stored_name = f"{role}_{user.id}_{uuid.uuid4().hex[:10]}{ext}"
    path = PROFILE_DIR / stored_name
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := await file.read(512 * 1024):
                size += len(chunk)
                if size > 5 * 1024 * 1024:
                    raise HTTPException(413, "Profile photo must be under 5 MB.")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Uploaded photo is empty.")
    except HTTPException:
        path.unlink(missing_ok=True)
        raise

    existing = db.scalar(select(UserProfilePhoto).where(UserProfilePhoto.role == role, UserProfilePhoto.user_id == user.id))
    if existing:
        (PROFILE_DIR / existing.stored_name).unlink(missing_ok=True)
        existing.stored_name = stored_name
        existing.content_type = ctype[:100]
        existing.updated_at = _now()
    else:
        db.add(UserProfilePhoto(role=role, user_id=user.id, stored_name=stored_name, content_type=ctype[:100], updated_at=_now()))
    db.commit()
    return {"photo_url": _photo_url(db, role, user.id)}


@router.get("/profile/photo/{role}/{user_id}")
def serve_profile_photo(role: str, user_id: int, db: Session = Depends(get_db)):
    _ensure()
    row = db.scalar(select(UserProfilePhoto).where(UserProfilePhoto.role == role, UserProfilePhoto.user_id == user_id))
    if not row:
        raise HTTPException(404, "No profile photo uploaded.")
    path = PROFILE_DIR / row.stored_name
    if not path.is_file():
        raise HTTPException(404, "Photo file missing on server.")
    return FileResponse(path, media_type=row.content_type or "image/jpeg")


class AnnouncementIn(BaseModel):
    category: str = "Notice"
    title: str = ""
    body: str
    scope: str = "ALL"
    target_role: str = "student"
    target_department: str = ""
    target_year: str = "ALL"
    target_division: str = "ALL"
    ttl_minutes: int = 5


class AnnouncementRespondIn(BaseModel):
    action: str
    claim_reason: str = ""


def _teacher_dept_codes(db: Session, admin: Admin) -> set[str]:
    codes = {_dept_code(p) for p in re.split(r"[,;/]+", admin.departments or "") if p.strip()}
    for a in db.scalars(select(StaffAllocation).where(StaffAllocation.admin_id == admin.id)).all():
        if a.department and a.department != "ALL":
            codes.add(_dept_code(a.department))
    for s in db.scalars(select(HodSlotAllotment).where(HodSlotAllotment.staff_admin_id == admin.id)).all():
        if s.department:
            codes.add(_dept_code(s.department))
    return codes


def _teacher_teaches_year(db: Session, admin: Admin, year_code: str) -> bool:
    if not year_code or year_code == "ALL":
        return True
    has_alloc = db.scalar(
        select(StaffAllocation).where(
            StaffAllocation.admin_id == admin.id,
            StaffAllocation.year.in_([year_code, "ALL"]),
        )
    )
    if has_alloc:
        return True
    has_slot = db.scalar(
        select(HodSlotAllotment).where(
            HodSlotAllotment.staff_admin_id == admin.id,
            HodSlotAllotment.year == year_code,
        )
    )
    return bool(has_slot)


def _ann_matches_user(a: ClassAnnouncement, role: str, user, db: Session) -> bool:
    trole = (getattr(a, "target_role", "") or "student").strip().lower()
    tdept = (getattr(a, "target_department", "") or "ALL").strip().upper()
    tyr = (getattr(a, "target_year", "") or "ALL").strip().upper()
    tdiv = (getattr(a, "target_division", "") or "ALL").strip().upper()
    # Fallback parse from legacy scope if target fields are generic ALL
    sc_parts = [p.strip().upper() for p in (a.scope or "ALL").split("-") if p.strip()]
    if tdept == "ALL" and sc_parts and sc_parts[0] != "ALL":
        tdept = sc_parts[0]
        if tyr == "ALL" and len(sc_parts) > 1:
            tyr = sc_parts[1]
        if tdiv == "ALL" and len(sc_parts) > 2:
            tdiv = sc_parts[2]

    if role == "student":
        if trole not in ("student", "all"):
            return False
        if tdept not in ("ALL", "") and tdept != _dept_code(user.department):
            return False
        if tyr not in ("ALL", "") and tyr != _student_year(db, user):
            return False
        if tdiv not in ("ALL", "") and tdiv != (user.division or "A").upper():
            return False
        return True

    viewer_role = "hod" if _is_hod_admin(user) else "teacher"
    if trole not in (viewer_role, "all"):
        return False
    if tdept not in ("ALL", "") and tdept not in _teacher_dept_codes(db, user):
        return False
    if viewer_role == "teacher" and tyr not in ("ALL", ""):
        return _teacher_teaches_year(db, user, tyr)
    return True


def _ann_out(
    a: ClassAnnouncement,
    db: Session,
    viewer_role: str = "",
    viewer_user=None,
    include_claims: bool = False,
) -> dict:
    now_utc = _now()
    created_utc = _as_utc(a.created_at)
    exp_utc = _as_utc(a.expires_at) if getattr(a, "expires_at", None) else (created_utc + timedelta(minutes=5))
    seconds_left = max(0, int((exp_utc - now_utc).total_seconds()))
    resps = db.scalars(
        select(AnnouncementResponse)
        .where(AnnouncementResponse.announcement_id == a.id)
        .order_by(AnnouncementResponse.id.desc())
    ).all()
    acc_cnt = sum(1 for r in resps if r.action == "accept")
    clm_cnt = sum(1 for r in resps if r.action == "claim")
    cls_cnt = sum(1 for r in resps if r.action == "close")

    my_resp = None
    if viewer_user is not None:
        r_key = "student" if viewer_role == "student" else ("hod" if _is_hod_admin(viewer_user) else "teacher")
        my_resp = next(
            (r for r in resps if r.responder_user_id == viewer_user.id and r.responder_role == r_key),
            None,
        )

    trole = (getattr(a, "target_role", "") or "student").lower()
    tdept = getattr(a, "target_department", "") or "ALL"
    tyr = getattr(a, "target_year", "") or "ALL"
    tdiv = getattr(a, "target_division", "") or "ALL"

    out = {
        "id": a.id,
        "admin_id": a.admin_id,
        "author_name": a.author_name,
        "author_role": getattr(a, "author_role", "") or "Staff",
        "category": a.category,
        "title": a.title,
        "body": a.body,
        "scope": a.scope,
        "target_role": trole,
        "target_department": tdept,
        "target_year": tyr,
        "target_division": tdiv,
        "created_at": created_utc.isoformat(),
        "expires_at": exp_utc.isoformat(),
        "seconds_left": seconds_left,
        "is_expired": seconds_left <= 0,
        "accepted_count": acc_cnt,
        "claimed_count": clm_cnt,
        "closed_count": cls_cnt,
        "my_action": my_resp.action if my_resp else "",
        "my_claim_reason": my_resp.claim_reason if my_resp else "",
        "already_responded": bool(my_resp),
        "is_author": bool(viewer_user is not None and viewer_role == "admin" and a.admin_id == viewer_user.id),
        "matches_my_inbox": bool(viewer_user is not None and seconds_left > 0 and _ann_matches_user(a, viewer_role, viewer_user, db)),
    }
    if include_claims:
        out["claims"] = [
            {
                "id": r.id,
                "responder_role": r.responder_role,
                "responder_name": r.responder_name,
                "responder_identifier": r.responder_identifier,
                "responder_department": r.responder_department,
                "responder_year": r.responder_year,
                "responder_division": r.responder_division,
                "action": r.action,
                "claim_reason": r.claim_reason,
                "created_at": _as_utc(r.created_at).isoformat(),
            }
            for r in resps
        ]
    return out


@router.get("/announcements")
def list_announcements(
    scope: str = Query(default=""),
    mode: str = Query(default=""),
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    rows = db.scalars(
        select(ClassAnnouncement)
        .where(ClassAnnouncement.college == user.college)
        .order_by(ClassAnnouncement.id.desc())
        .limit(60)
    ).all()

    if role == "student":
        out = []
        for r in rows:
            item = _ann_out(r, db, viewer_role=role, viewer_user=user, include_claims=False)
            if not item["is_expired"] and item["matches_my_inbox"]:
                out.append(item)
        return out

    mode_l = (mode or "").strip().lower()
    req_scope = (scope or "").strip().upper()
    out = []
    for r in rows:
        item = _ann_out(r, db, viewer_role=role, viewer_user=user, include_claims=True)
        if mode_l == "inbox":
            if item["matches_my_inbox"]:
                out.append(item)
            continue
        if mode_l == "sent":
            if item["is_author"]:
                out.append(item)
            continue
        # Default admin/HOD view: show own sent notices (with claims/counts) + active inbox notices
        if not item["is_author"] and not item["matches_my_inbox"]:
            continue
        if req_scope and req_scope != "ALL" and not item["matches_my_inbox"]:
            sc_u = (r.scope or "ALL").upper()
            if sc_u != "ALL" and not (req_scope + "-").startswith(sc_u + "-") and not (sc_u + "-").startswith(req_scope + "-"):
                continue
        out.append(item)
    return out


@router.post("/announcements", status_code=201)
def post_announcement(b: AnnouncementIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    _ensure()
    body_txt = (b.body or "").strip()[:2000]
    if not body_txt:
        raise HTTPException(422, "Please write the news or announcement details.")
    title_txt = (b.title or "").strip()[:160] or body_txt[:48]
    cat_txt = (b.category or "Notice").strip()[:40] or "Notice"
    t_role = (b.target_role or "student").strip().lower()
    if t_role not in ("student", "teacher", "hod", "all"):
        t_role = "student"

    sc_in = (b.scope or "ALL").strip().upper()[:60] or "ALL"
    sc_parts = [p for p in sc_in.split("-") if p]
    t_dept = _dept_code(b.target_department) if (b.target_department or "").strip() and b.target_department.strip().upper() != "ALL" else (
        sc_parts[0] if sc_parts and sc_parts[0] != "ALL" else "ALL"
    )
    t_year = (b.target_year or "").strip().upper()
    if not t_year:
        t_year = sc_parts[1] if len(sc_parts) > 1 else "ALL"
    if t_year not in ("ALL", "FE", "SE", "TE", "BE"):
        t_year = _normalize_year(t_year, "ALL")
    if t_role == "hod":
        t_year = "ALL"

    t_div = (b.target_division or "").strip().upper()
    if not t_div:
        t_div = sc_parts[2] if len(sc_parts) > 2 else "ALL"
    if t_div not in ("ALL", "A", "B", "C", "D"):
        t_div = "ALL"

    if sc_in == "ALL" and t_dept != "ALL":
        sc_txt = f"{t_dept}-{t_year}-{t_div}" if t_div != "ALL" else (f"{t_dept}-{t_year}" if t_year != "ALL" else t_dept)
    else:
        sc_txt = sc_in

    created_at = _now()
    ttl = max(1, min(60, int(b.ttl_minutes or 5)))
    expires_at = created_at + timedelta(minutes=ttl)
    row = ClassAnnouncement(
        admin_id=admin.id,
        author_name=admin.name,
        author_role=admin.designation or "Staff",
        college=admin.college,
        scope=sc_txt,
        target_role=t_role,
        target_department=t_dept,
        target_year=t_year,
        target_division=t_div,
        category=cat_txt,
        title=title_txt,
        body=body_txt,
        expires_at=expires_at,
        created_at=created_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        log_class_instruction(db, admin, "announcement", f"[{cat_txt}] {title_txt}", body_txt, department=t_dept, year=t_year, division=t_div, subject="General")
        log_staff_work(db, admin, "post_announcement", f"[{cat_txt}] {title_txt} ({t_role}/{t_year})", department=t_dept, year=t_year, division=t_div)
    except Exception:
        pass
    return _ann_out(row, db, viewer_role="admin", viewer_user=admin, include_claims=True)


@router.post("/announcements/{ann_id}/respond")
def respond_to_announcement(
    ann_id: int,
    b: AnnouncementRespondIn,
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    ann = db.get(ClassAnnouncement, ann_id)
    if not ann or ann.college != user.college:
        raise HTTPException(404, "Announcement not found.")
    act = (b.action or "").strip().lower()
    if act not in ("accept", "claim", "close"):
        raise HTTPException(422, "Action must be accept, claim, or close.")
    reason = (b.claim_reason or "").strip()[:1000]
    if act == "claim" and not reason:
        raise HTTPException(422, "Please write the reason to claim this announcement.")

    r_role = "student" if role == "student" else ("hod" if _is_hod_admin(user) else "teacher")
    r_ident = user.roll_number if role == "student" else user.employee_id
    r_dept = user.department if role == "student" else (user.departments or "ALL")
    r_year = _student_year(db, user) if role == "student" else "ALL"
    r_div = user.division if role == "student" else "ALL"

    existing = db.scalar(
        select(AnnouncementResponse).where(
            AnnouncementResponse.announcement_id == ann.id,
            AnnouncementResponse.responder_role == r_role,
            AnnouncementResponse.responder_user_id == user.id,
        )
    )
    if existing:
        existing.action = act
        if reason:
            existing.claim_reason = reason
        existing.created_at = _now()
    else:
        db.add(
            AnnouncementResponse(
                announcement_id=ann.id,
                college=user.college,
                responder_role=r_role,
                responder_user_id=user.id,
                responder_name=user.name,
                responder_identifier=r_ident,
                responder_department=r_dept,
                responder_year=r_year,
                responder_division=r_div,
                action=act,
                claim_reason=reason,
                created_at=_now(),
            )
        )
    db.commit()
    info = _ann_out(ann, db, viewer_role=role, viewer_user=user, include_claims=False)
    return {
        "announcement_id": ann.id,
        "action": act,
        "claim_reason": reason,
        "accepted_count": info["accepted_count"],
        "claimed_count": info["claimed_count"],
        "closed_count": info["closed_count"],
        "already_responded": True,
    }


@router.delete("/announcements/{ann_id}")
def delete_announcement(ann_id: int, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    row = db.get(ClassAnnouncement, ann_id)
    if not row or row.college != admin.college:
        raise HTTPException(404, "Announcement not found.")
    db.delete(row)
    db.commit()
    return {"deleted": ann_id}


# ================= DYNAMIC ADMIN CLASS TABLES, DEADLINES & DAILY STAFF WORK LOGS =================
class InstructionIn(BaseModel):
    record_type: str = "assignment"  # activity | assignment | message
    department: str = "COMP"
    year: str = "FE"
    division: str = "A"
    subject: str = "Subject 1"
    title: str
    detail: str = ""
    due_at: str = ""
    duration_seconds: int = 0


def _parse_due(raw: str) -> datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(422, "Invalid due_at format. Use ISO format e.g. 2026-12-12T18:00:00")


@router.post("/admin/instructions", status_code=201)
def create_staff_instruction(b: InstructionIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    title_t = (b.title or "").strip()[:220]
    if not title_t:
        raise HTTPException(422, "Title is required.")
    rtype = (b.record_type or "assignment").strip().lower()
    if rtype not in ("activity", "assignment", "message"):
        rtype = "assignment"
    due_dt = _parse_due(b.due_at)
    from .staff_tables import _ist_parts
    _, d_s, t_s, day_s = _ist_parts()

    inst = StaffInstruction(
        admin_id=admin.id,
        staff_name=admin.name,
        college=admin.college,
        department=(b.department or "ALL").strip().upper()[:60],
        year=(b.year or "FE").strip().upper()[:20],
        division=(b.division or "A").strip().upper()[:20],
        subject=(b.subject or "Subject 1").strip()[:100],
        record_type=rtype,
        title=title_t,
        detail=(b.detail or "").strip()[:2000],
        due_at=due_dt,
        instruction_date=d_s,
        instruction_time=t_s,
        instruction_day=day_s,
    )
    db.add(inst)
    db.commit()
    db.refresh(inst)

    log_class_instruction(
        db, admin, rtype, title_t, inst.detail,
        department=inst.department, year=inst.year, division=inst.division,
        subject=inst.subject, due_at=due_dt,
    )
    log_staff_work(
        db, admin, f"create_{rtype}", f"{title_t} ({inst.subject} · {inst.department}/{inst.year}/{inst.division})",
        department=inst.department, year=inst.year, division=inst.division,
        subject=inst.subject, duration_seconds=b.duration_seconds,
    )
    return {
        "id": inst.id,
        "record_type": inst.record_type,
        "title": inst.title,
        "subject": inst.subject,
        "department": inst.department,
        "year": inst.year,
        "division": inst.division,
        "due_at": inst.due_at.isoformat() if inst.due_at else "",
        "instruction_date": inst.instruction_date,
        "instruction_time": inst.instruction_time,
        "instruction_day": inst.instruction_day,
    }


@router.get("/admin/instructions")
def list_staff_instructions(admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(StaffInstruction).where(StaffInstruction.college == admin.college).order_by(StaffInstruction.id.desc()).limit(50)
    ).all()
    return [
        {
            "id": r.id, "staff_name": r.staff_name, "record_type": r.record_type,
            "department": r.department, "year": r.year, "division": r.division,
            "subject": r.subject, "title": r.title, "detail": r.detail,
            "due_at": r.due_at.isoformat() if r.due_at else "",
            "instruction_date": r.instruction_date, "instruction_time": r.instruction_time, "instruction_day": r.instruction_day,
        }
        for r in rows
    ]


class StudentFeedbackIn(BaseModel):
    subject: str = "Subject 1"
    message: str
    year: str = "FE"


@router.post("/student/feedback", status_code=201)
def student_feedback(b: StudentFeedbackIn, student: Student = Depends(_student), db: Session = Depends(get_db)):
    msg = (b.message or "").strip()[:500]
    if not msg:
        raise HTTPException(422, "Feedback message cannot be empty.")
    alloc_id, alloc_name = _find_allocated_staff(db, student.college, b.subject, student.department, student.division)
    log_student_interaction_to_staff_tables(
        db=db,
        admin_id=alloc_id,
        college=student.college,
        department=student.department,
        year=(b.year or "FE").strip().upper()[:10] or "FE",
        division=student.division,
        subject=(b.subject or "Subject 1").strip()[:100],
        record_type="student_response",
        instruction_title="Live Lecture Feedback",
        student_id=student.id,
        student_name=student.name,
        roll_number=student.roll_number,
        student_response=msg,
        submission_format="message",
    )
    return {"saved": True, "allocated_teacher_name": alloc_name, "message": msg}


class WorkLogIn(BaseModel):
    activity_type: str
    activity_detail: str = ""
    department: str = "ALL"
    year: str = "ALL"
    division: str = "ALL"
    subject: str = "General"
    duration_seconds: int = 0


@router.post("/admin/work-log", status_code=201)
def record_admin_work_log(b: WorkLogIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    act = (b.activity_type or "").strip()[:60]
    if not act:
        raise HTTPException(422, "activity_type is required.")
    log_staff_work(
        db=db,
        admin=admin,
        activity_type=act,
        activity_detail=b.activity_detail,
        department=b.department,
        year=b.year,
        division=b.division,
        subject=b.subject,
        duration_seconds=b.duration_seconds,
    )
    return {"logged": True, "activity_type": act, "duration_seconds": max(0, int(b.duration_seconds or 0))}


@router.get("/admin/my-tables")
def admin_my_dynamic_tables(admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    return read_admin_tables_summary(db, admin)


# ================= STUDENT VIDEO PERFORMANCE, YEAR SUBMISSIONS & HOD ALLOTMENT =================
class VideoPerfIn(BaseModel):
    year: str = "FE"
    subject: str = "General"
    lecture_id: int | None = None
    lecture_title: str = "Lecture Video"
    video_asset_id: int | None = None
    question_index: int = 1
    question_text: str = ""
    selected_option: str = ""
    correct_option: str = ""
    is_correct: bool = False
    watch_seconds: int = 0


@router.post("/student/video-performance", status_code=201)
def record_student_video_perf(b: VideoPerfIn, student: Student = Depends(_student), db: Session = Depends(get_db)):
    return log_student_video_performance(
        db=db, stu=student, year=b.year, subject=b.subject, lecture_id=b.lecture_id,
        lecture_title=b.lecture_title, video_asset_id=b.video_asset_id,
        question_index=b.question_index, question_text=b.question_text,
        selected_option=b.selected_option, correct_option=b.correct_option,
        is_correct=b.is_correct, watch_seconds=b.watch_seconds,
    )


@router.get("/student/my-tables")
def student_my_dynamic_tables(student: Student = Depends(_student), db: Session = Depends(get_db)):
    return read_student_tables_summary(db, student)


@router.get("/student/timetable-slots")
def student_timetable_slots(
    year: str = Query(default=""),
    student: Student = Depends(_student),
    db: Session = Depends(get_db),
):
    _ensure()
    s_dept = _dept_code(student.department)
    s_div = (student.division or "A").strip().upper()
    yr = _normalize_year(year, _student_year(db, student)) if (year or "").strip() else _student_year(db, student)
    rows = db.scalars(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == student.college,
            HodSlotAllotment.department == s_dept,
            HodSlotAllotment.year == yr,
            HodSlotAllotment.division == s_div,
        )
    ).all()
    out = []
    for r in rows:
        meta = HOD_SLOT_MAP.get(r.time_slot, {})
        out.append({
            "id": r.id, "day_of_week": r.day_of_week, "time_slot": r.time_slot,
            "display_time": meta.get("display_time", r.time_slot),
            "slot_kind": meta.get("slot_kind", "Lecture"),
            "duration": meta.get("duration", "1 hr"),
            "title": meta.get("title", r.time_slot),
            "subject": r.subject, "staff_name": r.staff_name, "status": r.status,
        })
    return out


HOD_SLOT_META = [
    {"time_slot": "07:00-09:00", "display_time": "07:00 AM - 09:00 AM", "slot_kind": "Practical", "duration": "2 hr", "title": "Practical (2 hr)", "is_break": False},
    {"time_slot": "09:00-10:00", "display_time": "09:00 AM - 10:00 AM", "slot_kind": "Lecture", "duration": "1 hr", "title": "Lecture 1 (1 hr)", "is_break": False},
    {"time_slot": "10:00-11:00", "display_time": "10:00 AM - 11:00 AM", "slot_kind": "Lecture", "duration": "1 hr", "title": "Lecture 2 (1 hr)", "is_break": False},
    {"time_slot": "11:00-11:30", "display_time": "11:00 AM - 11:30 AM", "slot_kind": "Break", "duration": "30 min", "title": "Break (30 min)", "is_break": True},
    {"time_slot": "11:30-12:30", "display_time": "11:30 AM - 12:30 PM", "slot_kind": "Lecture", "duration": "1 hr", "title": "Lecture 3 (1 hr)", "is_break": False},
    {"time_slot": "12:30-13:30", "display_time": "12:30 PM - 01:30 PM", "slot_kind": "Lecture", "duration": "1 hr", "title": "Lecture 4 (1 hr)", "is_break": False},
]
HOD_TIME_SLOTS = [m["time_slot"] for m in HOD_SLOT_META]
HOD_TEACHING_SLOTS = [m["time_slot"] for m in HOD_SLOT_META if not m["is_break"]]
HOD_SLOT_MAP = {m["time_slot"]: m for m in HOD_SLOT_META}
HOD_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


@router.get("/timetable-structure")
def get_timetable_structure():
    return {"days": HOD_DAYS, "slots": HOD_SLOT_META}


@router.get("/admin/timetable-slots")
def admin_timetable_slots(
    department: str = Query(default=""),
    year: str = Query(default="FE"),
    division: str = Query(default="A"),
    admin: Admin = Depends(_admin),
    db: Session = Depends(get_db),
):
    _ensure()
    stmt = select(HodSlotAllotment).where(HodSlotAllotment.college == admin.college)
    if department.strip():
        stmt = stmt.where(HodSlotAllotment.department == _dept_code(department))
    if year.strip():
        stmt = stmt.where(HodSlotAllotment.year == year.strip().upper())
    if division.strip():
        stmt = stmt.where(HodSlotAllotment.division == division.strip().upper())
    rows = db.scalars(stmt).all()
    out = []
    for r in rows:
        meta = HOD_SLOT_MAP.get(r.time_slot, {})
        out.append({
            "id": r.id, "department": r.department, "year": r.year, "division": r.division,
            "day_of_week": r.day_of_week, "time_slot": r.time_slot,
            "display_time": meta.get("display_time", r.time_slot),
            "slot_kind": meta.get("slot_kind", "Lecture"),
            "duration": meta.get("duration", "1 hr"),
            "title": meta.get("title", r.time_slot),
            "subject": r.subject, "staff_name": r.staff_name, "status": r.status,
        })
    return out


@router.get("/admin/my-schedule")
def admin_my_schedule(admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    _ensure()
    rows = db.scalars(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == admin.college,
            HodSlotAllotment.staff_admin_id == admin.id,
        )
    ).all()
    slots = []
    for r in rows:
        meta = HOD_SLOT_MAP.get(r.time_slot, {})
        slots.append({
            "id": r.id, "department": r.department, "year": r.year, "division": r.division,
            "day_of_week": r.day_of_week, "time_slot": r.time_slot,
            "display_time": meta.get("display_time", r.time_slot),
            "slot_kind": meta.get("slot_kind", "Lecture"),
            "duration": meta.get("duration", "1 hr"),
            "title": meta.get("title", r.time_slot),
            "subject": r.subject, "staff_name": r.staff_name, "status": r.status,
        })
    return {
        "staff_name": admin.name,
        "designation": admin.designation,
        "days": HOD_DAYS,
        "slot_meta": HOD_SLOT_META,
        "slots": slots,
    }


@router.get("/hod/overview")
def hod_overview(
    department: str = Query(default=""),
    year: str = Query(default="FE"),
    division: str = Query(default="A"),
    day: str = Query(default="Monday"),
    time_slot: str = Query(default="07:00-09:00"),
    admin: Admin = Depends(_admin),
    db: Session = Depends(get_db),
):
    _ensure()
    dept = _dept_code(department or (admin.departments or "COMP").split(",")[0])
    yr = (year or "FE").strip().upper()
    div = (division or "A").strip().upper()
    day_clean = (day or "Monday").strip().capitalize()
    if day_clean not in HOD_DAYS:
        day_clean = "Monday"
    slot_clean = (time_slot or HOD_TIME_SLOTS[0]).strip()

    all_slots = db.scalars(
        select(HodSlotAllotment).where(HodSlotAllotment.college == admin.college)
    ).all()
    class_slots = [
        s for s in all_slots
        if s.department == dept and s.year == yr and s.division == div and s.day_of_week == day_clean
    ]
    slot_map = {s.time_slot: s for s in class_slots}

    grid = []
    for meta in HOD_SLOT_META:
        sl = meta["time_slot"]
        is_brk = bool(meta["is_break"])
        hit = None if is_brk else slot_map.get(sl)
        grid.append({
            "time_slot": sl,
            "display_time": meta["display_time"],
            "slot_kind": meta["slot_kind"],
            "duration": meta["duration"],
            "title": meta["title"],
            "is_break": is_brk,
            "allotted": bool(hit),
            "slot_id": hit.id if hit else None,
            "subject": "Break / Recess (30 min)" if is_brk else (hit.subject if hit else ""),
            "staff_admin_id": hit.staff_admin_id if hit else None,
            "staff_name": hit.staff_name if hit else "",
            "status": "Break" if is_brk else ("Complete" if hit else "Unassigned"),
        })

    # Staff availability for the selected (day_clean, slot_clean) + daily lecture count across entire department/college
    admins = db.scalars(select(Admin).where(Admin.college == admin.college).order_by(Admin.name)).all()
    staff_status = []
    for st in admins:
        same_day = [s for s in all_slots if s.staff_admin_id == st.id and s.day_of_week == day_clean]
        at_slot = next((s for s in same_day if s.time_slot == slot_clean), None)
        week_cnt = sum(1 for s in all_slots if s.staff_admin_id == st.id)
        staff_status.append({
            "admin_id": st.id,
            "name": st.name,
            "email": st.email,
            "designation": st.designation,
            "departments": st.departments,
            "is_free_at_slot": at_slot is None,
            "busy_with": f"{at_slot.department} {at_slot.year}-{at_slot.division} · {at_slot.subject}" if at_slot else "",
            "lectures_today": len(same_day),
            "lectures_week": week_cnt,
        })
    # Sort so free teachers with fewest lectures today appear first (recommended for low-load assignment)
    staff_status.sort(key=lambda x: (0 if x["is_free_at_slot"] else 1, x["lectures_today"], x["name"]))
    if staff_status:
        min_today = min((x["lectures_today"] for x in staff_status if x["is_free_at_slot"]), default=0)
        for st in staff_status:
            st["recommended"] = bool(st["is_free_at_slot"] and st["lectures_today"] == min_today)

    # Whole-department Year -> Subject/Slot summary across FE/SE/TE/BE
    dept_slots = [s for s in all_slots if s.department == dept]
    dept_summary = {}
    for ycode in ("FE", "SE", "TE", "BE"):
        ys = [s for s in dept_slots if s.year == ycode]
        dept_summary[ycode] = [
            {
                "id": s.id, "division": s.division, "day_of_week": s.day_of_week,
                "time_slot": s.time_slot,
                "display_time": HOD_SLOT_MAP.get(s.time_slot, {}).get("display_time", s.time_slot),
                "slot_kind": HOD_SLOT_MAP.get(s.time_slot, {}).get("slot_kind", "Lecture"),
                "subject": s.subject, "staff_name": s.staff_name,
            }
            for s in ys
        ]

    # Department Subject Allocations (both Teachers & HOD) so HOD can give/reassign/remove any subject
    admins_by_id = {st.id: st for st in admins}
    all_allocs = db.scalars(
        select(StaffAllocation)
        .where(StaffAllocation.college == admin.college)
        .order_by(StaffAllocation.subject, StaffAllocation.year, StaffAllocation.division, StaffAllocation.id)
    ).all()
    subject_allocations = []
    dept_subj_seen: dict[str, str] = {}
    for al in all_allocs:
        al_dept = _dept_code(al.department or "ALL") if (al.department or "").upper() != "ALL" else "ALL"
        if al_dept not in (dept, "ALL"):
            continue
        st = admins_by_id.get(al.admin_id)
        al_yr = (al.year or "ALL").strip().upper()
        al_div = (al.division or "ALL").strip().upper()
        al_subj_low = (al.subject or "").strip().lower()
        slot_cnt = sum(
            1 for s in dept_slots
            if s.staff_admin_id == al.admin_id
            and (s.subject or "").strip().lower() == al_subj_low
            and (al_yr in ("ALL", "") or (s.year or "").upper() == al_yr)
            and (al_div in ("ALL", "") or (s.division or "").upper() == al_div)
        )
        desig = (st.designation if st else "Teacher") or "Teacher"
        subject_allocations.append({
            "alloc_id": al.id,
            "subject": al.subject,
            "staff_admin_id": al.admin_id,
            "staff_name": st.name if st else al.staff_name,
            "staff_email": st.email if st else al.staff_email,
            "staff_designation": desig,
            "is_hod": "hod" in desig.lower() or "head" in desig.lower() or al.admin_id == admin.id,
            "department": al_dept,
            "year": al_yr,
            "division": al_div,
            "slot_count": slot_cnt,
        })
        if al.subject and al_subj_low not in dept_subj_seen:
            dept_subj_seen[al_subj_low] = al.subject.strip()
    for s in dept_slots:
        low = (s.subject or "").strip().lower()
        if low and low not in dept_subj_seen:
            dept_subj_seen[low] = s.subject.strip()
    dept_subjects = sorted(dept_subj_seen.values(), key=lambda x: x.lower())

    return {
        "department": dept,
        "year": yr,
        "division": div,
        "day": day_clean,
        "time_slot": slot_clean,
        "time_slots": HOD_TEACHING_SLOTS,
        "slot_meta": HOD_SLOT_META,
        "days": HOD_DAYS,
        "completed_slots_count": sum(1 for g in grid if not g["is_break"] and g["allotted"]),
        "total_slots_count": len(HOD_TEACHING_SLOTS),
        "slot_grid": grid,
        "staff_status": staff_status,
        "dept_year_schedule": dept_summary,
        "subject_allocations": subject_allocations,
        "dept_subjects": dept_subjects,
    }


class HodSubjectAssignIn(BaseModel):
    alloc_id: int | None = None
    subject: str
    staff_admin_id: int | None = None
    department: str
    year: str = "ALL"
    division: str = "ALL"
    sync_slots: bool = True


@router.post("/hod/manage-subject", status_code=201)
def hod_manage_subject(b: HodSubjectAssignIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    """Create or reassign a department subject allocation to any Teacher or to the HOD herself."""
    _ensure()
    subj = (b.subject or "").strip()[:100]
    if not subj:
        raise HTTPException(422, "Subject name is required.")
    dept = _dept_code(b.department or (admin.departments or "COMP").split(",")[0])
    yr = (b.year or "ALL").strip().upper()[:20] or "ALL"
    div = (b.division or "ALL").strip().upper()[:10] or "ALL"
    teacher = db.get(Admin, b.staff_admin_id or admin.id)
    if not teacher or teacher.college != admin.college:
        raise HTTPException(404, "Selected teacher / HOD not found in your college.")

    synced_slots = 0
    skipped_conflicts: list[str] = []

    if b.alloc_id:
        row = db.get(StaffAllocation, b.alloc_id)
        if not row or row.college != admin.college:
            raise HTTPException(404, "Subject allocation not found.")
        old_admin_id = row.admin_id
        old_subj_low = (row.subject or "").strip().lower()
        old_dept = _dept_code(row.department or dept) if (row.department or "").upper() != "ALL" else dept
        old_yr = (row.year or "ALL").strip().upper()
        old_div = (row.division or "ALL").strip().upper()

        dup = db.scalar(
            select(StaffAllocation).where(
                StaffAllocation.college == admin.college,
                StaffAllocation.admin_id == teacher.id,
                StaffAllocation.department == dept,
                StaffAllocation.year == yr,
                StaffAllocation.division == div,
                StaffAllocation.subject == subj,
                StaffAllocation.id != row.id,
            )
        )
        if dup:
            db.delete(row)
            row = dup
        else:
            row.admin_id = teacher.id
            row.staff_name = teacher.name
            row.staff_email = teacher.email
            row.department = dept
            row.year = yr
            row.division = div
            row.subject = subj

        if b.sync_slots and old_subj_low:
            cand_slots = db.scalars(
                select(HodSlotAllotment).where(
                    HodSlotAllotment.college == admin.college,
                    HodSlotAllotment.department == old_dept,
                    HodSlotAllotment.staff_admin_id == old_admin_id,
                )
            ).all()
            for sl in cand_slots:
                if (sl.subject or "").strip().lower() != old_subj_low:
                    continue
                if old_yr not in ("ALL", "") and (sl.year or "").upper() != old_yr:
                    continue
                if old_div not in ("ALL", "") and (sl.division or "").upper() != old_div:
                    continue
                conflict = db.scalar(
                    select(HodSlotAllotment).where(
                        HodSlotAllotment.college == admin.college,
                        HodSlotAllotment.staff_admin_id == teacher.id,
                        HodSlotAllotment.day_of_week == sl.day_of_week,
                        HodSlotAllotment.time_slot == sl.time_slot,
                        HodSlotAllotment.id != sl.id,
                    )
                )
                if conflict:
                    skipped_conflicts.append(
                        f"{sl.day_of_week} {sl.time_slot} ({sl.department} {sl.year}-{sl.division})"
                    )
                    continue
                sl.staff_admin_id = teacher.id
                sl.staff_name = teacher.name
                sl.staff_email = teacher.email
                sl.subject = subj
                sl.updated_at = _now()
                synced_slots += 1
    else:
        row = db.scalar(
            select(StaffAllocation).where(
                StaffAllocation.college == admin.college,
                StaffAllocation.admin_id == teacher.id,
                StaffAllocation.department == dept,
                StaffAllocation.year == yr,
                StaffAllocation.division == div,
                StaffAllocation.subject == subj,
            )
        )
        if not row:
            row = StaffAllocation(
                admin_id=teacher.id,
                college=admin.college,
                staff_name=teacher.name,
                staff_email=teacher.email,
                department=dept,
                year=yr,
                division=div,
                subject=subj,
            )
            db.add(row)

    db.commit()
    db.refresh(row)

    cls_tbl = provision_class_subject_table(db, teacher, dept, yr, div, subj)
    try:
        log_staff_work(
            db, admin, "hod_manage_subject",
            f"Managed subject {subj} ({dept} {yr}-{div}) -> {teacher.name} ({teacher.designation})",
            department=dept, year=yr, division=div, subject=subj,
        )
    except Exception:
        pass
    return {
        "ok": True,
        "alloc_id": row.id,
        "subject": row.subject,
        "staff_admin_id": row.admin_id,
        "staff_name": row.staff_name,
        "staff_designation": teacher.designation,
        "department": row.department,
        "year": row.year,
        "division": row.division,
        "synced_slots": synced_slots,
        "skipped_conflicts": skipped_conflicts,
        "table_name": cls_tbl,
    }


class HodAllotIn(BaseModel):
    department: str
    year: str
    division: str
    day_of_week: str
    time_slot: str
    subject: str
    staff_admin_id: int | None = None


@router.post("/hod/allot-slot", status_code=201)
def hod_allot_slot(b: HodAllotIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    _ensure()
    dept = _dept_code(b.department)
    yr = (b.year or "FE").strip().upper()[:20]
    div = (b.division or "A").strip().upper()[:10]
    day = (b.day_of_week or "Monday").strip().capitalize()
    slot = (b.time_slot or HOD_TIME_SLOTS[0]).strip()[:25]
    if HOD_SLOT_MAP.get(slot, {}).get("is_break"):
        raise HTTPException(422, "11:00 AM - 11:30 AM is the 30-minute Break slot and cannot be assigned to a lecture.")
    subj = (b.subject or "").strip()[:100]
    if not subj:
        raise HTTPException(422, "Subject name is required.")
    target_tid = b.staff_admin_id or admin.id
    teacher = db.get(Admin, target_tid)
    if not teacher or teacher.college != admin.college:
        raise HTTPException(404, "Selected teacher not found in your college.")

    # Warn/prevent if teacher is already booked in another class at exact same day + time_slot
    conflict = db.scalar(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == admin.college,
            HodSlotAllotment.staff_admin_id == teacher.id,
            HodSlotAllotment.day_of_week == day,
            HodSlotAllotment.time_slot == slot,
        )
    )
    if conflict and not (conflict.department == dept and conflict.year == yr and conflict.division == div):
        raise HTTPException(
            409,
            f"{teacher.name} is already teaching {conflict.department} {conflict.year}-{conflict.division} ({conflict.subject}) at {slot} on {day}.",
        )

    existing = db.scalar(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == admin.college,
            HodSlotAllotment.department == dept,
            HodSlotAllotment.year == yr,
            HodSlotAllotment.division == div,
            HodSlotAllotment.day_of_week == day,
            HodSlotAllotment.time_slot == slot,
        )
    )
    if existing:
        existing.subject = subj
        existing.staff_admin_id = teacher.id
        existing.staff_name = teacher.name
        existing.staff_email = teacher.email
        existing.hod_admin_id = admin.id
        existing.status = "Complete"
        existing.updated_at = _now()
        row = existing
    else:
        row = HodSlotAllotment(
            hod_admin_id=admin.id, college=admin.college, department=dept, year=yr,
            division=div, day_of_week=day, time_slot=slot, subject=subj,
            staff_admin_id=teacher.id, staff_name=teacher.name, staff_email=teacher.email,
            status="Complete",
        )
        db.add(row)

    # Also ensure StaffAllocation + dedicated class-subject SQL table exists for that teacher
    al_exists = db.scalar(
        select(StaffAllocation).where(
            StaffAllocation.admin_id == teacher.id,
            StaffAllocation.department == dept,
            StaffAllocation.year == yr,
            StaffAllocation.division == div,
            StaffAllocation.subject == subj,
        )
    )
    if not al_exists:
        db.add(StaffAllocation(
            admin_id=teacher.id, college=admin.college, staff_name=teacher.name,
            staff_email=teacher.email, department=dept, year=yr, division=div, subject=subj,
        ))
    db.commit()
    db.refresh(row)

    cls_tbl = provision_class_subject_table(db, teacher, dept, yr, div, subj)
    try:
        log_staff_work(
            db, admin, "hod_allot_slot",
            f"Allotted {subj} ({dept} {yr}-{div} {day} {slot}) -> {teacher.name}",
            department=dept, year=yr, division=div, subject=subj,
        )
    except Exception:
        pass
    return {
        "id": row.id, "department": row.department, "year": row.year, "division": row.division,
        "day_of_week": row.day_of_week, "time_slot": row.time_slot, "subject": row.subject,
        "staff_name": row.staff_name, "status": row.status, "table_name": cls_tbl,
    }


@router.delete("/hod/allot-slot/{slot_id}")
def hod_delete_slot(slot_id: int, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    row = db.get(HodSlotAllotment, slot_id)
    if not row or row.college != admin.college:
        raise HTTPException(404, "Slot allotment not found.")
    db.delete(row)
    db.commit()
    return {"deleted": slot_id}


BUILTIN_TIMETABLE_TEMPLATES = {
    "teal-morning": {"name": "ClassMitra Teal 07:00 AM Grid.png", "url": "/static/timetable_templates/teal-morning.png"},
    "amber-morning": {"name": "ClassMitra Amber 07:00 AM Grid.png", "url": "/static/timetable_templates/amber-morning.png"},
    "classic-white": {"name": "ClassMitra Clean White 07:00 AM Grid.png", "url": "/static/timetable_templates/classic-white.png"},
}


def _scope_norm(department: str, year: str, division: str):
    d = (department or "ALL").strip().upper()
    dept = "ALL" if d in ("", "ALL", "COLLEGE") else _dept_code(d)
    y = (year or "ALL").strip().upper()[:20] or "ALL"
    dv = (division or "ALL").strip().upper()[:10] or "ALL"
    return dept, y, dv


@router.post("/timetable/image", status_code=201)
async def upload_timetable_image(
    department: str = Form(default="ALL"),
    year: str = Form(default="ALL"),
    division: str = Form(default="ALL"),
    template_key: str = Form(default=""),
    file: UploadFile | None = File(default=None),
    admin: Admin = Depends(_admin),
    db: Session = Depends(get_db),
):
    _ensure()
    dept, yr, div = _scope_norm(department, year, division)
    tkey = (template_key or "").strip()

    if tkey in BUILTIN_TIMETABLE_TEMPLATES:
        tpl = BUILTIN_TIMETABLE_TEMPLATES[tkey]
        existing = db.scalar(
            select(TimetableImage).where(
                TimetableImage.college == admin.college,
                TimetableImage.department == dept,
                TimetableImage.year == yr,
                TimetableImage.division == div,
            )
        )
        if existing:
            if not existing.is_template and existing.stored_name:
                (TIMETABLE_DIR / existing.stored_name).unlink(missing_ok=True)
            existing.admin_id = admin.id
            existing.original_name = tpl["name"]
            existing.stored_name = tkey
            existing.content_type = "image/png"
            existing.is_template = True
            existing.updated_at = _now()
            row = existing
        else:
            row = TimetableImage(
                admin_id=admin.id, college=admin.college, department=dept, year=yr, division=div,
                original_name=tpl["name"], stored_name=tkey, content_type="image/png", is_template=True,
            )
            db.add(row)
        db.commit()
        db.refresh(row)
        return {
            "id": row.id, "image_url": tpl["url"], "original_name": row.original_name,
            "is_template": True, "template_key": tkey,
            "department": dept, "year": yr, "division": div,
        }

    if not file or not file.filename:
        raise HTTPException(422, "Select a timetable image file or built-in template.")
    ctype = (file.content_type or "").lower()
    if not ctype.startswith("image/"):
        raise HTTPException(422, "Timetable upload must be an image (PNG, JPG, WebP).")
    TIMETABLE_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "timetable.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        ext = ".png"
    stored_name = f"tt_{admin.id}_{uuid.uuid4().hex[:10]}{ext}"
    path = TIMETABLE_DIR / stored_name
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := await file.read(512 * 1024):
                size += len(chunk)
                if size > 8 * 1024 * 1024:
                    raise HTTPException(413, "Timetable image must be under 8 MB.")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Uploaded timetable image is empty.")
    except HTTPException:
        path.unlink(missing_ok=True)
        raise

    existing = db.scalar(
        select(TimetableImage).where(
            TimetableImage.college == admin.college,
            TimetableImage.department == dept,
            TimetableImage.year == yr,
            TimetableImage.division == div,
        )
    )
    if existing:
        if not existing.is_template and existing.stored_name:
            (TIMETABLE_DIR / existing.stored_name).unlink(missing_ok=True)
        existing.admin_id = admin.id
        existing.original_name = (file.filename or "timetable.png")[:255]
        existing.stored_name = stored_name
        existing.content_type = ctype[:100]
        existing.is_template = False
        existing.updated_at = _now()
        row = existing
    else:
        row = TimetableImage(
            admin_id=admin.id, college=admin.college, department=dept, year=yr, division=div,
            original_name=(file.filename or "timetable.png")[:255],
            stored_name=stored_name, content_type=ctype[:100], is_template=False,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "image_url": f"/api/manage/timetable/image/file/{row.id}",
        "original_name": row.original_name,
        "is_template": False,
        "department": dept, "year": yr, "division": div,
    }


@router.get("/timetable/image")
def get_timetable_image(
    department: str = Query(default=""),
    year: str = Query(default=""),
    division: str = Query(default=""),
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    if role == "student":
        dept = _dept_code(department or user.department)
        yr = (year or "FE").strip().upper()
        div = (division or user.division or "A").strip().upper()
    else:
        dept, yr, div = _scope_norm(department, year, division)

    candidates = [
        (dept, yr, div),
        (dept, yr, "ALL"),
        (dept, "ALL", "ALL"),
        ("ALL", "ALL", "ALL"),
    ]
    rows = db.scalars(select(TimetableImage).where(TimetableImage.college == user.college)).all()
    by_scope = {(r.department, r.year, r.division): r for r in rows}
    hit = next((by_scope[c] for c in candidates if c in by_scope), None)
    if not hit:
        default_tpl = BUILTIN_TIMETABLE_TEMPLATES["teal-morning"]
        return {
            "id": None,
            "image_url": default_tpl["url"],
            "original_name": default_tpl["name"],
            "is_template": True,
            "template_key": "teal-morning",
            "is_uploaded": False,
            "department": dept, "year": yr, "division": div,
            "templates": BUILTIN_TIMETABLE_TEMPLATES,
        }
    if hit.is_template and hit.stored_name in BUILTIN_TIMETABLE_TEMPLATES:
        tpl = BUILTIN_TIMETABLE_TEMPLATES[hit.stored_name]
        return {
            "id": hit.id, "image_url": tpl["url"], "original_name": hit.original_name,
            "is_template": True, "template_key": hit.stored_name, "is_uploaded": True,
            "department": hit.department, "year": hit.year, "division": hit.division,
            "templates": BUILTIN_TIMETABLE_TEMPLATES,
        }
    return {
        "id": hit.id,
        "image_url": f"/api/manage/timetable/image/file/{hit.id}",
        "original_name": hit.original_name,
        "is_template": False,
        "template_key": "",
        "is_uploaded": True,
        "department": hit.department, "year": hit.year, "division": hit.division,
        "templates": BUILTIN_TIMETABLE_TEMPLATES,
    }


@router.get("/timetable/image/file/{image_id}")
def serve_timetable_image(image_id: int, db: Session = Depends(get_db)):
    row = db.get(TimetableImage, image_id)
    if not row or row.is_template:
        raise HTTPException(404, "Timetable image not found.")
    path = TIMETABLE_DIR / row.stored_name
    if not path.is_file():
        raise HTTPException(404, "Timetable image file missing.")
    return FileResponse(path, media_type=row.content_type or "image/png", filename=row.original_name)


@router.delete("/timetable/image")
def delete_timetable_image(
    department: str = Query(default="ALL"),
    year: str = Query(default="ALL"),
    division: str = Query(default="ALL"),
    admin: Admin = Depends(_admin),
    db: Session = Depends(get_db),
):
    dept, yr, div = _scope_norm(department, year, division)
    row = db.scalar(
        select(TimetableImage).where(
            TimetableImage.college == admin.college,
            TimetableImage.department == dept,
            TimetableImage.year == yr,
            TimetableImage.division == div,
        )
    )
    if not row:
        return {"deleted": False}
    if not row.is_template and row.stored_name:
        (TIMETABLE_DIR / row.stored_name).unlink(missing_ok=True)
    db.delete(row)
    db.commit()
    return {"deleted": True}


# ================= SUBJECT WORKSPACE (SYLLABUS, LECTURE LOGS, ACTIVITIES GRID & FREE PROJECT DEPLOYER) =================


def _default_units_for_subject(subj: str) -> list[tuple[int, str, str]]:
    s = subj.strip() or "Subject"
    return [
        (1, f"Unit 1: Introduction & Core Foundations of {s}", f"Basic concepts of {s}, Problem formulation, Real-world applications, Architecture overview"),
        (2, f"Unit 2: Core Methods, Structures & Techniques", f"Algorithms & models in {s}, Step-by-step derivations, Solved examples, Practical workflow"),
        (3, f"Unit 3: Applied Implementation & Case Studies", f"Hands-on lab tasks for {s}, Optimization methods, Error analysis, Mini case studies"),
        (4, f"Unit 4: Advanced Topics & Real-World Deployment", f"Industry patterns in {s}, System integration, Performance review, Exam & Viva preparation"),
    ]


def _ensure_syllabus_units(
    db: Session, college: str, dept: str, yr: str, div: str, subj: str
) -> list[SubjectSyllabusUnit]:
    units = db.scalars(
        select(SubjectSyllabusUnit)
        .where(
            SubjectSyllabusUnit.college == college,
            SubjectSyllabusUnit.department == dept,
            SubjectSyllabusUnit.year == yr,
            SubjectSyllabusUnit.division == div,
            SubjectSyllabusUnit.subject == subj,
        )
        .order_by(SubjectSyllabusUnit.unit_number)
    ).all()
    if not units:
        for num, title, subs in _default_units_for_subject(subj):
            u = SubjectSyllabusUnit(
                college=college, department=dept, year=yr, division=div,
                subject=subj, unit_number=num, unit_title=title[:160],
                subtopics=subs, is_completed=(num == 1),
                completed_at=_now() if num == 1 else None,
                updated_by="System Default",
            )
            db.add(u)
            units.append(u)
        db.commit()
        for u in units:
            db.refresh(u)
    return units


def _build_cloud_deploy_url(github_url: str, branch: str, entry_file: str, framework: str) -> str:
    m = re.match(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)", (github_url or "").strip(), re.I)
    if not m:
        return ""
    owner = m.group(1)
    repo = m.group(2).removesuffix(".git")
    fw = (framework or "").lower()
    if "streamlit" in fw or entry_file.lower().endswith(".py"):
        q = urllib.parse.urlencode({
            "repository": f"{owner}/{repo}",
            "branch": branch or "main",
            "mainModule": entry_file or "app.py",
        })
        return f"https://share.streamlit.io/deploy?{q}"
    if "static" in fw or "html" in fw:
        return f"https://{owner.lower()}.github.io/{repo}/"
    return f"https://render.com/deploy?repo={urllib.parse.quote(f'https://github.com/{owner}/{repo}', safe='')}"


@router.get("/subject/overview")
def subject_workspace_overview(
    subject: str = Query(...),
    department: str = Query(default=""),
    year: str = Query(default="FE"),
    division: str = Query(default="A"),
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    subj = (subject or "").strip()[:100]
    if not subj:
        raise HTTPException(422, "Subject name is required.")
    if role == "student":
        dept = _dept_code(department or user.department)
        div = (division or user.division or "A").strip().upper()
    else:
        dept = _dept_code(department or (user.departments or "COMP").split(",")[0])
        div = (division or "A").strip().upper()
    yr = (year or "FE").strip().upper()

    # Timetable slots & teacher(s) for this subject
    slot_rows = db.scalars(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == user.college,
            HodSlotAllotment.department == dept,
            HodSlotAllotment.year == yr,
            HodSlotAllotment.division == div,
            HodSlotAllotment.subject == subj,
        )
    ).all()
    alloc_row = db.scalar(
        select(StaffAllocation).where(
            StaffAllocation.college == user.college,
            StaffAllocation.department == dept,
            StaffAllocation.subject == subj,
        )
    )
    teacher_name = (
        slot_rows[0].staff_name if slot_rows else (alloc_row.staff_name if alloc_row else "Subject Teacher")
    )
    sched_slots = [
        {
            "day_of_week": s.day_of_week,
            "time_slot": s.time_slot,
            "display_time": HOD_SLOT_MAP.get(s.time_slot, {}).get("display_time", s.time_slot),
            "slot_kind": HOD_SLOT_MAP.get(s.time_slot, {}).get("slot_kind", "Lecture"),
            "staff_name": s.staff_name,
        }
        for s in slot_rows
    ]

    # Previous held lectures & student present counts
    logs = db.scalars(
        select(SubjectLectureLog)
        .where(
            SubjectLectureLog.college == user.college,
            SubjectLectureLog.department == dept,
            SubjectLectureLog.year == yr,
            SubjectLectureLog.division == div,
            SubjectLectureLog.subject == subj,
        )
        .order_by(SubjectLectureLog.id.desc())
    ).all()
    # Auto-seed an initial realistic lecture log if HOD/staff allotted this slot and zero logs exist yet
    if not logs and slot_rows:
        s0 = slot_rows[0]
        class_students = [
            st for st in db.scalars(select(Student).where(Student.college == user.college, Student.division == div)).all()
            if _dept_code(st.department) == dept and _student_year(db, st) == yr
        ]
        total_stu = len(class_students)
        seed_log = SubjectLectureLog(
            admin_id=s0.staff_admin_id,
            teacher_name=s0.staff_name,
            college=user.college,
            department=dept,
            year=yr,
            division=div,
            subject=subj,
            lecture_date=_now().strftime("%Y-%m-%d"),
            day_of_week=s0.day_of_week,
            time_slot=HOD_SLOT_MAP.get(s0.time_slot, {}).get("display_time", s0.time_slot),
            topic_taught="Unit 1 Introduction & Overview",
            present_count=max(1, total_stu),
            total_students=max(1, total_stu),
            unit_number=1,
        )
        db.add(seed_log)
        db.commit()
        db.refresh(seed_log)
        logs = [seed_log]

    units = _ensure_syllabus_units(db, user.college, dept, yr, div, subj)
    completed_cnt = sum(1 for u in units if u.is_completed)

    # Previous lectures (PublishedLecture matching subject or division)
    pub_lecs = db.scalars(
        select(PublishedLecture)
        .where(PublishedLecture.department.in_([dept, "ALL"]))
        .order_by(PublishedLecture.id.desc())
    ).all()
    prev_lectures = [
        {
            "id": p.id, "title": p.title, "subject": p.subject,
            "source_kind": p.source_kind, "slides": json.loads(p.slides_json or "[]"),
            "published_at": p.published_at.isoformat() if p.published_at else "",
        }
        for p in pub_lecs
        if p.subject.lower() in (subj.lower(), "general", "all") or subj.lower() in p.subject.lower()
    ][:12]

    # Extra point notes (StaffInstruction notes/messages + uploaded LessonFiles)
    inst_rows = db.scalars(
        select(StaffInstruction)
        .where(
            StaffInstruction.college == user.college,
            StaffInstruction.department == dept,
            StaffInstruction.year == yr,
            StaffInstruction.division == div,
        )
        .order_by(StaffInstruction.id.desc())
    ).all()
    lesson_rows = db.scalars(
        select(LessonFile)
        .where(LessonFile.department == dept, LessonFile.year == yr, LessonFile.division == div)
        .order_by(LessonFile.id.desc())
    ).all()
    extra_notes = [
        {
            "id": f"inst-{x.id}", "title": x.title, "detail": x.detail,
            "author": x.staff_name, "date": x.instruction_date, "kind": x.record_type,
        }
        for x in inst_rows
        if x.subject.lower() in (subj.lower(), "all") or subj.lower() in x.subject.lower()
    ] + [
        {
            "id": f"file-{lf.id}", "title": lf.original_name,
            "detail": f"Lesson file ({lf.status})", "author": "Staff Upload",
            "date": lf.created_at.strftime("%Y-%m-%d") if lf.created_at else "",
            "kind": "note_file", "file_id": lf.id,
        }
        for lf in lesson_rows
    ]

    # Submissions for this subject (Assignments + Activities)
    sub_stmt = select(StudentSubmission).where(
        StudentSubmission.college == user.college,
        StudentSubmission.department == dept,
        StudentSubmission.division == div,
        StudentSubmission.subject == subj,
    )
    if role == "student":
        sub_stmt = sub_stmt.where(StudentSubmission.student_id == user.id)
    subs_all = db.scalars(sub_stmt.order_by(StudentSubmission.id.desc())).all()

    assignments = [_sub_out(x) for x in subs_all if x.submission_type == "assignment"]
    activities = [_sub_out(x) for x in subs_all if x.submission_type == "activity"]

    # Projects & Free Deployments
    proj_rows = db.scalars(
        select(SubjectProject)
        .where(
            SubjectProject.college == user.college,
            SubjectProject.department == dept,
            SubjectProject.year == yr,
            SubjectProject.division == div,
            SubjectProject.subject == subj,
        )
        .order_by(SubjectProject.id.desc())
    ).all()

    student_roster = []
    if role == "admin":
        roster_students = db.scalars(
            select(Student).where(Student.college == user.college, Student.division == div).order_by(Student.roll_number)
        ).all()
        subj_lower = subj.lower()
        for st in roster_students:
            if _dept_code(st.department) != dept or _student_year(db, st) != yr:
                continue
            st_att = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == st.id)).all()
            s_row = next((a for a in st_att if a.subject.strip().lower() == subj_lower), None)
            sp = s_row.present_count if s_row else 0
            st_tot = s_row.total_count if s_row else 0
            student_roster.append({
                "id": st.id,
                "roll_number": st.roll_number,
                "name": st.name,
                "department": st.department,
                "year": yr,
                "division": st.division,
                "email": st.email,
                "subject_present": sp,
                "subject_total": st_tot,
                "subject_pct": round(sp * 100 / st_tot) if st_tot else 0,
            })

    return {
        "subject": subj,
        "department": dept,
        "year": yr,
        "division": div,
        "college": user.college,
        "teacher_name": teacher_name,
        "schedule_slots": sched_slots,
        "student_roster": student_roster,
        "lecture_logs": [
            {
                "id": l.id,
                "lecture_date": l.lecture_date,
                "day_of_week": l.day_of_week,
                "time_slot": l.time_slot,
                "topic_taught": l.topic_taught,
                "present_count": l.present_count,
                "total_students": l.total_students,
                "teacher_name": l.teacher_name,
                "unit_number": l.unit_number,
            }
            for l in logs
        ],
        "syllabus_units": [
            {
                "id": u.id,
                "unit_number": u.unit_number,
                "unit_title": u.unit_title,
                "subtopics": [t.strip() for t in (u.subtopics or "").split(",") if t.strip()],
                "subtopics_text": u.subtopics,
                "is_completed": bool(u.is_completed),
                "completed_at": u.completed_at.strftime("%Y-%m-%d") if u.completed_at else "",
                "updated_by": u.updated_by,
            }
            for u in units
        ],
        "completed_units_count": completed_cnt,
        "total_units_count": len(units),
        "progress_pct": round(completed_cnt * 100 / len(units)) if units else 0,
        "previous_lectures": prev_lectures,
        "extra_notes": extra_notes,
        "assignments": assignments,
        "activities": activities,
        "projects": [
            {
                "id": pr.id,
                "owner_name": pr.owner_name,
                "owner_role": pr.owner_role,
                "roll_or_emp": pr.roll_or_emp,
                "project_title": pr.project_title,
                "github_repo_url": pr.github_repo_url,
                "branch": pr.branch,
                "entry_file": pr.entry_file,
                "framework": pr.framework,
                "description": pr.description,
                "code_original_name": pr.code_original_name,
                "live_url": f"/api/manage/projects/{pr.id}/preview",
                "cloud_deploy_url": pr.cloud_deploy_url,
                "deploy_status": pr.deploy_status,
                "deployed_at": pr.deployed_at.isoformat() if pr.deployed_at else "",
            }
            for pr in proj_rows
        ],
    }


class SyllabusToggleIn(BaseModel):
    unit_id: int
    is_completed: bool
    unit_title: str = ""
    subtopics: str = ""


@router.post("/subject/syllabus/toggle")
def toggle_syllabus_unit(b: SyllabusToggleIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    row = db.get(SubjectSyllabusUnit, b.unit_id)
    if not row or row.college != admin.college:
        raise HTTPException(404, "Syllabus unit not found.")
    row.is_completed = bool(b.is_completed)
    row.completed_at = _now() if b.is_completed else None
    row.updated_by = admin.name
    if b.unit_title.strip():
        row.unit_title = b.unit_title.strip()[:160]
    if b.subtopics.strip():
        row.subtopics = b.subtopics.strip()
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "unit_number": row.unit_number,
        "unit_title": row.unit_title,
        "is_completed": row.is_completed,
    }


class LectureLogIn(BaseModel):
    subject: str
    department: str = "COMP"
    year: str = "FE"
    division: str = "A"
    lecture_date: str = ""
    day_of_week: str = ""
    time_slot: str = "09:00 AM - 10:00 AM"
    topic_taught: str = ""
    present_count: int = 0
    total_students: int = 60
    unit_number: int = 1
    mark_unit_complete: bool = False


@router.post("/subject/lecture-log", status_code=201)
def create_subject_lecture_log(b: LectureLogIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    _ensure()
    dept = _dept_code(b.department)
    yr = (b.year or "FE").strip().upper()[:20]
    div = (b.division or "A").strip().upper()[:10]
    subj = (b.subject or "").strip()[:100]
    if not subj:
        raise HTTPException(422, "Subject is required.")
    now_dt = _now()
    ldate = (b.lecture_date or now_dt.strftime("%Y-%m-%d")).strip()[:20]
    day = (b.day_of_week or now_dt.strftime("%A")).strip()[:20]
    row = SubjectLectureLog(
        admin_id=admin.id,
        teacher_name=admin.name,
        college=admin.college,
        department=dept,
        year=yr,
        division=div,
        subject=subj,
        lecture_date=ldate,
        day_of_week=day,
        time_slot=(b.time_slot or "09:00 AM - 10:00 AM").strip()[:40],
        topic_taught=(b.topic_taught or "").strip()[:200],
        present_count=max(0, int(b.present_count)),
        total_students=max(1, int(b.total_students)),
        unit_number=max(1, int(b.unit_number)),
    )
    db.add(row)
    if b.mark_unit_complete:
        units = _ensure_syllabus_units(db, admin.college, dept, yr, div, subj)
        target_u = next((u for u in units if u.unit_number == row.unit_number), None)
        if target_u:
            target_u.is_completed = True
            target_u.completed_at = now_dt
            target_u.updated_by = admin.name
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "lecture_date": row.lecture_date,
        "day_of_week": row.day_of_week,
        "time_slot": row.time_slot,
        "topic_taught": row.topic_taught,
        "present_count": row.present_count,
        "total_students": row.total_students,
        "unit_number": row.unit_number,
    }


@router.get("/github/repos")
def list_github_public_repos(username: str = Query(...)):
    uname = re.sub(r"[^A-Za-z0-9-]", "", (username or "").strip())
    if not uname:
        raise HTTPException(422, "Enter a GitHub username.")
    url = f"https://api.github.com/users/{uname}/repos?sort=updated&per_page=20"
    req = urllib.request.Request(url, headers={"User-Agent": "ClassMitra-Deployer"})
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [
            {
                "name": r.get("name", ""),
                "full_name": r.get("full_name", ""),
                "html_url": r.get("html_url", ""),
                "default_branch": r.get("default_branch", "main"),
                "language": r.get("language") or "Web",
                "description": r.get("description") or "",
            }
            for r in (data if isinstance(data, list) else [])
        ]
    except Exception:
        return []


@router.post("/subject/projects/deploy", status_code=201)
async def deploy_subject_project(
    subject: str = Form(...),
    department: str = Form(default="COMP"),
    year: str = Form(default="FE"),
    division: str = Form(default="A"),
    project_title: str = Form(...),
    github_repo_url: str = Form(default=""),
    branch: str = Form(default="main"),
    entry_file: str = Form(default="index.html"),
    framework: str = Form(default="Static Web (HTML/CSS/JS)"),
    description: str = Form(default=""),
    file: UploadFile | None = File(default=None),
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _ensure()
    role, user = _decode_user(authorization, "", db)
    if not user:
        raise HTTPException(401, "Please log in first.")
    subj = (subject or "").strip()[:100]
    title = (project_title or "").strip()[:160]
    gh = (github_repo_url or "").strip()[:300]
    if not title:
        raise HTTPException(422, "Project title is required.")
    if not gh and (not file or not file.filename):
        raise HTTPException(422, "Select/enter a GitHub repository URL or upload your project code file.")

    dept = _dept_code(department or getattr(user, "department", "COMP"))
    yr = (year or "FE").strip().upper()[:20]
    div = (division or getattr(user, "division", "A") or "A").strip().upper()[:10]
    stored_name = ""
    orig_name = ""
    if file and file.filename:
        PROJECT_DIR.mkdir(parents=True, exist_ok=True)
        ext = Path(file.filename).suffix.lower() or ".zip"
        stored_name = f"proj_{role}_{user.id}_{uuid.uuid4().hex[:10]}{ext}"
        orig_name = Path(file.filename).name[:200]
        dest = PROJECT_DIR / stored_name
        size = 0
        try:
            with open(dest, "wb") as out:
                while chunk := await file.read(512 * 1024):
                    size += len(chunk)
                    if size > 15 * 1024 * 1024:
                        raise HTTPException(413, "Project code file must be under 15 MB.")
                    out.write(chunk)
            if ext == ".zip":
                site_dir = PROJECT_DIR / f"site_{stored_name[:-4]}"
                site_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(dest, "r") as zf:
                    for member in zf.infolist():
                        if member.is_dir():
                            continue
                        target = (site_dir / member.filename).resolve()
                        if target.is_relative_to(site_dir.resolve()):
                            target.parent.mkdir(parents=True, exist_ok=True)
                            with zf.open(member, "r") as src, open(target, "wb") as dst:
                                dst.write(src.read())
        except HTTPException:
            dest.unlink(missing_ok=True)
            raise

    cloud_url = _build_cloud_deploy_url(gh, branch.strip() or "main", entry_file.strip() or "index.html", framework)
    row = SubjectProject(
        owner_role=role,
        owner_id=user.id,
        owner_name=user.name,
        roll_or_emp=getattr(user, "roll_number", "") or getattr(user, "employee_id", ""),
        college=user.college,
        department=dept,
        year=yr,
        division=div,
        subject=subj,
        project_title=title,
        github_repo_url=gh,
        branch=(branch or "main").strip()[:80],
        entry_file=(entry_file or "index.html").strip()[:120],
        framework=(framework or "Static Web (HTML/CSS/JS)").strip()[:60],
        description=(description or "").strip(),
        code_stored_name=stored_name,
        code_original_name=orig_name,
        cloud_deploy_url=cloud_url,
        deploy_status="Deployed Live",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "owner_name": row.owner_name,
        "project_title": row.project_title,
        "github_repo_url": row.github_repo_url,
        "branch": row.branch,
        "entry_file": row.entry_file,
        "framework": row.framework,
        "code_original_name": row.code_original_name,
        "live_url": f"/api/manage/projects/{row.id}/preview",
        "cloud_deploy_url": row.cloud_deploy_url,
        "deploy_status": row.deploy_status,
    }


@router.get("/projects/{project_id}/preview", response_class=HTMLResponse)
def preview_deployed_project(project_id: int, db: Session = Depends(get_db)):
    pr = db.get(SubjectProject, project_id)
    if not pr:
        raise HTTPException(404, "Deployed project not found.")
    # If uploaded HTML file or ZIP with index.html exists, serve live!
    if pr.code_stored_name:
        fp = PROJECT_DIR / pr.code_stored_name
        if pr.code_stored_name.endswith(".html") and fp.is_file():
            return HTMLResponse(fp.read_text("utf-8", errors="ignore"))
        if pr.code_stored_name.endswith(".zip"):
            site_dir = PROJECT_DIR / f"site_{pr.code_stored_name[:-4]}"
            entry = site_dir / (pr.entry_file or "index.html")
            if not entry.is_file():
                entry = next(site_dir.rglob("index.html"), None)
            if entry and entry.is_file():
                return HTMLResponse(entry.read_text("utf-8", errors="ignore"))
        if fp.is_file():
            code_txt = _html.escape(fp.read_text("utf-8", errors="ignore")[:12000])
            return HTMLResponse(
                f"<!doctype html><html><body style='font-family:system-ui;max-width:920px;margin:28px auto;padding:0 18px'>"
                f"<h2>{_html.escape(pr.project_title)} — Live App &amp; Source</h2>"
                f"<p><b>Subject:</b> {_html.escape(pr.subject)} · <b>Stack:</b> {_html.escape(pr.framework)} · <b>Author:</b> {_html.escape(pr.owner_name)}</p>"
                f"{f'<p><a href=\"{_html.escape(pr.cloud_deploy_url)}\" target=\"_blank\" rel=\"noopener\">Launch Cloud Free Deploy ↗</a></p>' if pr.cloud_deploy_url else ''}"
                f"<pre style='background:#0f172a;color:#e2e8f0;padding:16px;border-radius:12px;overflow:auto'>{code_txt}</pre>"
                f"</body></html>"
            )
    title = _html.escape(pr.project_title)
    gh = _html.escape(pr.github_repo_url)
    cl = _html.escape(pr.cloud_deploy_url)
    desc = _html.escape(pr.description or "Deployed via ClassMitra Free Project Deployer")
    return HTMLResponse(
        f"<!doctype html><html><body style='font-family:system-ui;max-width:780px;margin:40px auto;padding:24px;border:1px solid #d5dce2;border-radius:16px'>"
        f"<span style='background:#dff3e6;color:#2f7d4f;padding:4px 12px;border-radius:99px;font-weight:700'>LIVE · FREE DEPLOYED</span>"
        f"<h1 style='margin:12px 0 6px'>{title}</h1><p style='color:#475569'>{desc}</p>"
        f"<p><b>Subject:</b> {_html.escape(pr.subject)} · <b>Stack:</b> {_html.escape(pr.framework)} · <b>Branch:</b> {_html.escape(pr.branch)} · <b>Entry:</b> {_html.escape(pr.entry_file)}</p>"
        f"<div style='display:flex;gap:12px;flex-wrap:wrap;margin-top:18px'>"
        f"{f'<a href=\"{cl}\" target=\"_blank\" rel=\"noopener\" style=\"background:#1f4d4a;color:#fff;padding:10px 18px;border-radius:10px;text-decoration:none;font-weight:700\">Open Free Cloud App ↗</a>' if cl else ''}"
        f"{f'<a href=\"{gh}\" target=\"_blank\" rel=\"noopener\" style=\"border:1.5px solid #cbd5e1;color:#14212b;padding:10px 18px;border-radius:10px;text-decoration:none;font-weight:700\">View GitHub Repo ↗</a>' if gh else ''}"
        f"</div></body></html>"
    )
