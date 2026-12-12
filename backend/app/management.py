"""Strict Admin vs Student Management:
- Student attendance (view-only for students; Admins update/increment attendance)
- Universal Assignment & Activity submissions (any file format and/or link, tagged with full student identity)
- Staff Subject Allocation & routed Staff Inbox
- Admin Deep Student Lookup (Department / Year / Division / Name / Roll search)
"""
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import (
    Admin, Base, ClassAnnouncement, HodSlotAllotment, StaffAllocation,
    StaffInstruction, Student, StudentAttendance, StudentSubmission,
    UserProfile, UserProfilePhoto, engine, get_db,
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
        _tables_ok = True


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
    att_rows = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == student.id)).all()
    by_sub = {r.subject: {"subject": r.subject, "present": r.present_count, "total": r.total_count} for r in att_rows}
    attendance = [by_sub.get(s, {"subject": s, "present": 0, "total": 0}) for s in DEFAULT_SUBS]
    for k, v in by_sub.items():
        if k not in DEFAULT_SUBS:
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
def admin_students_by_div(department: str = "", division: str = "", admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    """Real registered students in this college (filtered by dept/division if given) + attendance & submission counts."""
    students = db.scalars(select(Student).where(Student.college == admin.college).order_by(Student.roll_number)).all()
    d_target = _dept_code(department) if department else ""
    dv_target = division.strip().upper()
    out = []
    for s in students:
        if d_target and _dept_code(s.department) != d_target:
            continue
        if dv_target and s.division.upper() != dv_target:
            continue
        atts = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == s.id)).all()
        tot_p = sum(a.present_count for a in atts)
        tot_c = sum(a.total_count for a in atts)
        sub_cnt = len(db.scalars(select(StudentSubmission).where(StudentSubmission.student_id == s.id)).all())
        out.append({
            "id": s.id, "roll_number": s.roll_number, "name": s.name, "department": s.department,
            "division": s.division, "email": s.email,
            "present": tot_p, "total": tot_c, "pct": round(tot_p * 100 / tot_c) if tot_c else 0,
            "submissions_count": sub_cnt,
        })
    return out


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


def _ann_out(a: ClassAnnouncement) -> dict:
    return {
        "id": a.id,
        "author_name": a.author_name,
        "category": a.category,
        "title": a.title,
        "body": a.body,
        "scope": a.scope,
        "created_at": a.created_at.isoformat() if a.created_at else "",
    }


@router.get("/announcements")
def list_announcements(
    scope: str = Query(default=""),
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
        .limit(40)
    ).all()
    if role == "student":
        stu_dept = _dept_code(user.department)
        stu_div = (user.division or "A").upper()
        matched = []
        for r in rows:
            sc = (r.scope or "ALL").upper()
            if sc == "ALL":
                matched.append(r)
                continue
            parts = sc.split("-")
            if parts[0] != stu_dept:
                continue
            if len(parts) >= 3 and parts[2] != stu_div:
                continue
            matched.append(r)
        return [_ann_out(r) for r in matched]
    req_scope = (scope or "").strip().upper()
    if req_scope and req_scope != "ALL":
        rows = [
            r for r in rows
            if (r.scope or "ALL").upper() == "ALL"
            or (req_scope + "-").startswith((r.scope or "ALL").upper() + "-")
            or ((r.scope or "ALL").upper() + "-").startswith(req_scope + "-")
        ]
    return [_ann_out(r) for r in rows]


@router.post("/announcements", status_code=201)
def post_announcement(b: AnnouncementIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    body_txt = (b.body or "").strip()[:2000]
    if not body_txt:
        raise HTTPException(422, "Please write the news or announcement details.")
    title_txt = (b.title or "").strip()[:160] or body_txt[:48]
    cat_txt = (b.category or "Notice").strip()[:40] or "Notice"
    sc_txt = (b.scope or "ALL").strip().upper()[:60] or "ALL"
    row = ClassAnnouncement(
        admin_id=admin.id,
        author_name=admin.name,
        college=admin.college,
        scope=sc_txt,
        category=cat_txt,
        title=title_txt,
        body=body_txt,
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        parts = sc_txt.split("-")
        dep_p = parts[0] if parts and parts[0] else "ALL"
        yr_p = parts[1] if len(parts) > 1 else "ALL"
        dv_p = parts[2] if len(parts) > 2 else "ALL"
        log_class_instruction(db, admin, "announcement", f"[{cat_txt}] {title_txt}", body_txt, department=dep_p, year=yr_p, division=dv_p, subject="General")
        log_staff_work(db, admin, "post_announcement", f"[{cat_txt}] {title_txt}", department=dep_p, year=yr_p, division=dv_p)
    except Exception:
        pass
    return _ann_out(row)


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
    year: str = Query(default="FE"),
    student: Student = Depends(_student),
    db: Session = Depends(get_db),
):
    _ensure()
    s_dept = _dept_code(student.department)
    s_div = (student.division or "A").strip().upper()
    yr = (year or "FE").strip().upper()
    rows = db.scalars(
        select(HodSlotAllotment).where(
            HodSlotAllotment.college == student.college,
            HodSlotAllotment.department == s_dept,
            HodSlotAllotment.year == yr,
            HodSlotAllotment.division == s_div,
        )
    ).all()
    return [
        {
            "id": r.id, "day_of_week": r.day_of_week, "time_slot": r.time_slot,
            "subject": r.subject, "staff_name": r.staff_name, "status": r.status,
        }
        for r in rows
    ]


HOD_TIME_SLOTS = ["09:00-10:00", "10:00-11:00", "11:00-12:00", "12:00-13:00", "14:00-15:00", "15:00-16:00"]
HOD_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


@router.get("/hod/overview")
def hod_overview(
    department: str = Query(default=""),
    year: str = Query(default="FE"),
    division: str = Query(default="A"),
    day: str = Query(default="Monday"),
    time_slot: str = Query(default="09:00-10:00"),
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
    for sl in HOD_TIME_SLOTS:
        hit = slot_map.get(sl)
        grid.append({
            "time_slot": sl,
            "allotted": bool(hit),
            "slot_id": hit.id if hit else None,
            "subject": hit.subject if hit else "",
            "staff_admin_id": hit.staff_admin_id if hit else None,
            "staff_name": hit.staff_name if hit else "",
            "status": "Complete" if hit else "Unassigned",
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
                "time_slot": s.time_slot, "subject": s.subject, "staff_name": s.staff_name,
            }
            for s in ys
        ]

    return {
        "department": dept,
        "year": yr,
        "division": div,
        "day": day_clean,
        "time_slot": slot_clean,
        "time_slots": HOD_TIME_SLOTS,
        "days": HOD_DAYS,
        "completed_slots_count": sum(1 for g in grid if g["allotted"]),
        "total_slots_count": len(grid),
        "slot_grid": grid,
        "staff_status": staff_status,
        "dept_year_schedule": dept_summary,
    }


class HodAllotIn(BaseModel):
    department: str
    year: str
    division: str
    day_of_week: str
    time_slot: str
    subject: str
    staff_admin_id: int


@router.post("/hod/allot-slot", status_code=201)
def hod_allot_slot(b: HodAllotIn, admin: Admin = Depends(_admin), db: Session = Depends(get_db)):
    _ensure()
    dept = _dept_code(b.department)
    yr = (b.year or "FE").strip().upper()[:20]
    div = (b.division or "A").strip().upper()[:10]
    day = (b.day_of_week or "Monday").strip().capitalize()
    slot = (b.time_slot or "09:00-10:00").strip()[:25]
    subj = (b.subject or "").strip()[:100]
    if not subj:
        raise HTTPException(422, "Subject name is required.")
    teacher = db.get(Admin, b.staff_admin_id)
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
