"""Database connection and the two tables: students and admins.

MySQL (Workbench) for real work, or a local SQLite file if DATABASE_URL is empty.
"""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import get_settings

_url = get_settings().database_url
if _url.startswith("sqlite"):
    _args = {"check_same_thread": False}
elif any(h in _url for h in ("@localhost", "@127.0.0.1")):
    _args = {}
else:  # cloud MySQL (Aiven, TiDB...) needs SSL
    import ssl
    _ctx = ssl.create_default_context()
    _ctx.check_hostname = False
    _ctx.verify_mode = ssl.CERT_NONE
    _args = {"ssl": _ctx}
engine = create_engine(_url, connect_args=_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Student(Base):
    __tablename__ = "create_account_student"
    __table_args__ = (
        UniqueConstraint("college", "department", "division", "roll_number", name="uq_student_roll"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(100))
    year: Mapped[str] = mapped_column(String(20), default="FE")
    division: Mapped[str] = mapped_column(String(10))
    roll_number: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Admin(Base):
    __tablename__ = "create_account_admin"
    __table_args__ = (UniqueConstraint("college", "employee_id", name="uq_admin_employee"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    employee_id: Mapped[str] = mapped_column(String(30))
    college: Mapped[str] = mapped_column(String(150))
    designation: Mapped[str] = mapped_column(String(50))
    departments: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    phone: Mapped[str] = mapped_column(String(20), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StudentLogin(Base):
    """One row per student: how many times the student logged in, and when last.

    Only successful logins are counted. The password is never stored here.
    """

    __tablename__ = "login_student"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("create_account_student.id"), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255))
    identifier: Mapped[str] = mapped_column(String(255))  # what was typed in the login field last time
    login_count: Mapped[int] = mapped_column(Integer, default=0)
    first_login_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_login_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AdminLogin(Base):
    """One row per admin: how many times the admin logged in, and when last."""

    __tablename__ = "login_admin"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255))
    identifier: Mapped[str] = mapped_column(String(255))  # what was typed in the login field last time
    login_count: Mapped[int] = mapped_column(Integer, default=0)
    first_login_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_login_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class LessonFile(Base):
    """A file an admin uploaded for one division. The file itself is on disk, this row describes it."""

    __tablename__ = "lesson_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    department: Mapped[str] = mapped_column(String(10))
    year: Mapped[str] = mapped_column(String(10))
    division: Mapped[str] = mapped_column(String(10))
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(60))  # random name on disk, never the user's name
    content_type: Mapped[str] = mapped_column(String(100), default="")
    size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="uploaded")  # uploaded or explained
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)  # the AI lesson, saved as JSON text
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class LectureAsset(Base):
    """Saved/downloaded lecture files (PPTX, Lesson Video, Smart Board ZIP) in Admin & Student storage."""

    __tablename__ = "lecture_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(10), default="ALL")
    year: Mapped[str] = mapped_column(String(10), default="ALL")
    division: Mapped[str] = mapped_column(String(10), default="ALL")
    subject: Mapped[str] = mapped_column(String(80), default="General")
    title: Mapped[str] = mapped_column(String(200), default="Lecture")
    asset_kind: Mapped[str] = mapped_column(String(30), default="pptx")  # pptx | video | slides_zip | board_zip | notes
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(80))
    content_type: Mapped[str] = mapped_column(String(120), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    lecture_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class PublishedLecture(Base):
    """A full interactive Lecture (slides + video + board) created by Admin and published to Student Dashboard."""

    __tablename__ = "published_lectures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(10), default="ALL")
    year: Mapped[str] = mapped_column(String(10), default="ALL")
    division: Mapped[str] = mapped_column(String(10), default="ALL")
    subject: Mapped[str] = mapped_column(String(80), default="General")
    title: Mapped[str] = mapped_column(String(200))
    source_kind: Mapped[str] = mapped_column(String(30), default="studio_ppt")  # studio_ppt | smartboard
    summary: Mapped[str] = mapped_column(Text, default="")
    slides_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    pptx_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    zip_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StaffAllocation(Base):
    """Maps an enrolled Admin/Staff teacher to a specific Subject (and optional Dept/Year/Division)."""

    __tablename__ = "staff_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    college: Mapped[str] = mapped_column(String(150))
    staff_name: Mapped[str] = mapped_column(String(100))
    staff_email: Mapped[str] = mapped_column(String(255))
    department: Mapped[str] = mapped_column(String(100), default="ALL")
    year: Mapped[str] = mapped_column(String(10), default="ALL")
    division: Mapped[str] = mapped_column(String(10), default="ALL")
    subject: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StudentAttendance(Base):
    """Attendance counts managed strictly by Admins/Staff; read-only for Students."""

    __tablename__ = "student_attendance"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("create_account_student.id"))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(100))
    year: Mapped[str] = mapped_column(String(10), default="FE")
    division: Mapped[str] = mapped_column(String(10))
    roll_number: Mapped[str] = mapped_column(String(20))
    student_name: Mapped[str] = mapped_column(String(100))
    subject: Mapped[str] = mapped_column(String(100))
    present_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StudentSubmission(Base):
    """Assignment & Activity submissions (file of any format and/or link) routed to allocated staff."""

    __tablename__ = "student_submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("create_account_student.id"))
    student_name: Mapped[str] = mapped_column(String(100))
    roll_number: Mapped[str] = mapped_column(String(20))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(100))
    year: Mapped[str] = mapped_column(String(10), default="FE")
    division: Mapped[str] = mapped_column(String(10))
    submission_type: Mapped[str] = mapped_column(String(20), default="assignment")  # assignment | activity
    item_title: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(100))
    allocated_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allocated_teacher_name: Mapped[str] = mapped_column(String(100), default="")
    link_url: Mapped[str] = mapped_column(String(500), default="")
    original_name: Mapped[str] = mapped_column(String(255), default="")
    stored_name: Mapped[str] = mapped_column(String(80), default="")
    content_type: Mapped[str] = mapped_column(String(120), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class UserProfilePhoto(Base):
    """Profile photo stored for a Student or Admin user."""

    __tablename__ = "user_profile_photos"
    __table_args__ = (UniqueConstraint("role", "user_id", name="uq_profile_photo_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int] = mapped_column(Integer)
    stored_name: Mapped[str] = mapped_column(String(120))
    content_type: Mapped[str] = mapped_column(String(100), default="image/jpeg")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ClassAnnouncement(Base):
    """College & division announcements/news posted by Admins with role/year targeting and 5-min expiry."""

    __tablename__ = "class_announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    author_name: Mapped[str] = mapped_column(String(100))
    author_role: Mapped[str] = mapped_column(String(50), default="Staff")
    college: Mapped[str] = mapped_column(String(150))
    scope: Mapped[str] = mapped_column(String(60), default="ALL")
    target_role: Mapped[str] = mapped_column(String(20), default="student")
    target_department: Mapped[str] = mapped_column(String(40), default="ALL")
    target_year: Mapped[str] = mapped_column(String(20), default="ALL")
    target_division: Mapped[str] = mapped_column(String(10), default="ALL")
    category: Mapped[str] = mapped_column(String(40), default="Notice")
    title: Mapped[str] = mapped_column(String(160), default="Announcement")
    body: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AnnouncementResponse(Base):
    """Stores one-time user responses (Accept / Claim with reason / Close X) for targeted announcements."""

    __tablename__ = "announcement_responses"
    __table_args__ = (
        UniqueConstraint("announcement_id", "responder_role", "responder_user_id", name="uq_ann_responder"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    announcement_id: Mapped[int] = mapped_column(ForeignKey("class_announcements.id", ondelete="CASCADE"))
    college: Mapped[str] = mapped_column(String(150))
    responder_role: Mapped[str] = mapped_column(String(20))
    responder_user_id: Mapped[int] = mapped_column(Integer)
    responder_name: Mapped[str] = mapped_column(String(120))
    responder_identifier: Mapped[str] = mapped_column(String(60), default="")
    responder_department: Mapped[str] = mapped_column(String(80), default="")
    responder_year: Mapped[str] = mapped_column(String(20), default="")
    responder_division: Mapped[str] = mapped_column(String(10), default="")
    action: Mapped[str] = mapped_column(String(20), default="accept")
    claim_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StaffDynamicTable(Base):
    """Registry of SQL tables automatically provisioned for each Admin / assigned class & subject."""

    __tablename__ = "staff_dynamic_tables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    staff_name: Mapped[str] = mapped_column(String(100))
    table_name: Mapped[str] = mapped_column(String(80), unique=True)
    table_kind: Mapped[str] = mapped_column(String(30))  # class_records | daily_work
    department: Mapped[str] = mapped_column(String(60), default="ALL")
    year: Mapped[str] = mapped_column(String(20), default="ALL")
    division: Mapped[str] = mapped_column(String(20), default="ALL")
    subject: Mapped[str] = mapped_column(String(100), default="General")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StaffInstruction(Base):
    """Activities, assignments, or messages issued by Staff with optional due date/time for late tracking."""

    __tablename__ = "staff_instructions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    staff_name: Mapped[str] = mapped_column(String(100))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(60), default="ALL")
    year: Mapped[str] = mapped_column(String(20), default="FE")
    division: Mapped[str] = mapped_column(String(20), default="A")
    subject: Mapped[str] = mapped_column(String(100))
    record_type: Mapped[str] = mapped_column(String(30), default="assignment")  # activity | assignment | message
    title: Mapped[str] = mapped_column(String(220))
    detail: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    instruction_date: Mapped[str] = mapped_column(String(15), default="")
    instruction_time: Mapped[str] = mapped_column(String(15), default="")
    instruction_day: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StudentDynamicTable(Base):
    """Registry of SQL tables automatically provisioned when a Student creates an account."""

    __tablename__ = "student_dynamic_tables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("create_account_student.id"))
    student_name: Mapped[str] = mapped_column(String(100))
    table_name: Mapped[str] = mapped_column(String(80), unique=True)
    table_kind: Mapped[str] = mapped_column(String(30))  # submissions_year | video_performance
    department: Mapped[str] = mapped_column(String(60), default="COMP")
    division: Mapped[str] = mapped_column(String(20), default="A")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class UserProfile(Base):
    """Extended profile details filled after account creation for Student, Admin & HOD."""

    __tablename__ = "user_profiles"
    __table_args__ = (UniqueConstraint("role", "user_id", name="uq_user_profile_role_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int] = mapped_column(Integer)
    phone: Mapped[str] = mapped_column(String(30), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    qualification: Mapped[str] = mapped_column(String(120), default="")
    specialization: Mapped[str] = mapped_column(String(180), default="")
    bio: Mapped[str] = mapped_column(Text, default="")
    portfolio_url: Mapped[str] = mapped_column(String(300), default="")
    profile_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HodSlotAllotment(Base):
    """Time-slot subject & teacher allotments managed by HOD for each Year & Division."""

    __tablename__ = "hod_slot_allotments"
    __table_args__ = (
        UniqueConstraint(
            "college", "department", "year", "division", "day_of_week", "time_slot",
            name="uq_hod_class_slot",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hod_admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(60))
    year: Mapped[str] = mapped_column(String(20))  # FE | SE | TE | BE
    division: Mapped[str] = mapped_column(String(10))  # A | B | C | D
    day_of_week: Mapped[str] = mapped_column(String(15))  # Monday .. Saturday
    time_slot: Mapped[str] = mapped_column(String(25))  # e.g. 09:00-10:00
    subject: Mapped[str] = mapped_column(String(100))
    staff_admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    staff_name: Mapped[str] = mapped_column(String(100))
    staff_email: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="Complete")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class TimetableImage(Base):
    """Uploaded timetable image or template per college + department + year + division."""

    __tablename__ = "timetable_images"
    __table_args__ = (
        UniqueConstraint("college", "department", "year", "division", name="uq_timetable_image_scope"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(60))
    year: Mapped[str] = mapped_column(String(20))
    division: Mapped[str] = mapped_column(String(10))
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(120))
    content_type: Mapped[str] = mapped_column(String(100), default="image/png")
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SubjectSyllabusUnit(Base):
    """Per-subject syllabus units (Unit 1..N) that highlight green automatically as completed."""

    __tablename__ = "subject_syllabus_units"
    __table_args__ = (
        UniqueConstraint(
            "college", "department", "year", "division", "subject", "unit_number",
            name="uq_subject_syllabus_unit",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(60))
    year: Mapped[str] = mapped_column(String(20))
    division: Mapped[str] = mapped_column(String(10))
    subject: Mapped[str] = mapped_column(String(100))
    unit_number: Mapped[int] = mapped_column(Integer)
    unit_title: Mapped[str] = mapped_column(String(160))
    subtopics: Mapped[str] = mapped_column(Text, default="")
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(100), default="")


class SubjectLectureLog(Base):
    """History of previous lectures taken for a subject (date, day, timing & student present count)."""

    __tablename__ = "subject_lecture_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("create_account_admin.id"))
    teacher_name: Mapped[str] = mapped_column(String(100))
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(60))
    year: Mapped[str] = mapped_column(String(20))
    division: Mapped[str] = mapped_column(String(10))
    subject: Mapped[str] = mapped_column(String(100))
    lecture_date: Mapped[str] = mapped_column(String(20))
    day_of_week: Mapped[str] = mapped_column(String(20))
    time_slot: Mapped[str] = mapped_column(String(40))
    topic_taught: Mapped[str] = mapped_column(String(200), default="")
    present_count: Mapped[int] = mapped_column(Integer, default=0)
    total_students: Mapped[int] = mapped_column(Integer, default=60)
    unit_number: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SubjectProject(Base):
    """Free Project Deployer entries (GitHub repo + uploaded code + live preview/cloud deploy URL)."""

    __tablename__ = "subject_projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_role: Mapped[str] = mapped_column(String(20), default="student")
    owner_id: Mapped[int] = mapped_column(Integer)
    owner_name: Mapped[str] = mapped_column(String(100))
    roll_or_emp: Mapped[str] = mapped_column(String(30), default="")
    college: Mapped[str] = mapped_column(String(150))
    department: Mapped[str] = mapped_column(String(60))
    year: Mapped[str] = mapped_column(String(20))
    division: Mapped[str] = mapped_column(String(10))
    subject: Mapped[str] = mapped_column(String(100))
    project_title: Mapped[str] = mapped_column(String(160))
    github_repo_url: Mapped[str] = mapped_column(String(300), default="")
    branch: Mapped[str] = mapped_column(String(80), default="main")
    entry_file: Mapped[str] = mapped_column(String(120), default="index.html")
    framework: Mapped[str] = mapped_column(String(60), default="Static Web")
    description: Mapped[str] = mapped_column(Text, default="")
    code_stored_name: Mapped[str] = mapped_column(String(120), default="")
    code_original_name: Mapped[str] = mapped_column(String(200), default="")
    cloud_deploy_url: Mapped[str] = mapped_column(String(400), default="")
    deploy_status: Mapped[str] = mapped_column(String(40), default="Deployed Live")
    deployed_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def ensure_student_year_column() -> None:
    """Idempotently add the year column on create_account_student for existing DBs."""
    try:
        cols = {c["name"] for c in inspect(engine).get_columns("create_account_student")}
        if "year" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE create_account_student ADD COLUMN year VARCHAR(20) NOT NULL DEFAULT 'FE'"))
    except Exception:
        pass


def ensure_announcement_columns() -> None:
    """Idempotently add targeting & expiry columns on class_announcements for existing DBs."""
    defs = {
        "author_role": "VARCHAR(50) NOT NULL DEFAULT 'Staff'",
        "target_role": "VARCHAR(20) NOT NULL DEFAULT 'student'",
        "target_department": "VARCHAR(40) NOT NULL DEFAULT 'ALL'",
        "target_year": "VARCHAR(20) NOT NULL DEFAULT 'ALL'",
        "target_division": "VARCHAR(10) NOT NULL DEFAULT 'ALL'",
        "expires_at": "DATETIME NULL",
    }
    try:
        cols = {c["name"] for c in inspect(engine).get_columns("class_announcements")}
        with engine.begin() as conn:
            for col, ddl in defs.items():
                if col not in cols:
                    conn.execute(text(f"ALTER TABLE class_announcements ADD COLUMN {col} {ddl}"))
    except Exception:
        pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()