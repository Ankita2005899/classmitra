import io
import json
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _signup_admin(name="Staff Teacher", email="staff1@demo.edu", emp="EMP501", dept="COMP"):
    r = client.post(
        "/api/auth/signup/admin",
        json={
            "name": name,
            "employee_id": emp,
            "college": "Demo Engineering College",
            "designation": "Assistant Professor",
            "departments": dept,
            "email": email,
            "password": "Password123!",
        },
    )
    assert r.status_code == 201, r.text
    tok = r.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
    return tok, me


def _signup_student(name="Riya Sharma", email="riya@demo.edu", roll="21", dept="COMP", div="A"):
    r = client.post(
        "/api/auth/signup/student",
        json={
            "name": name,
            "college": "Demo Engineering College",
            "department": dept,
            "division": div,
            "roll_number": roll,
            "email": email,
            "password": "Password123!",
        },
    )
    assert r.status_code == 201, r.text
    tok = r.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
    return tok, me


def test_theme_login_and_view_only_student_ui():
    r_theme = client.get("/static/theme.js")
    assert r_theme.status_code == 200
    assert "cool" in r_theme.text and "medium" in r_theme.text and "hot" in r_theme.text

    r_login = client.get("/login.html")
    assert r_login.status_code == 200
    assert "clearFields" in r_login.text
    assert "autocomplete=" in r_login.text and "new-password" in r_login.text

    r_stu = client.get("/student.html")
    assert r_stu.status_code == 200
    assert "Mark my attendance" not in r_stu.text
    assert "Attendance (View Only)" in r_stu.text
    assert "/api/manage/student/submit" in r_stu.text

    r_adm = client.get("/admin.html")
    assert r_adm.status_code == 200
    assert "stuLookupCard" in r_adm.text
    assert "/api/manage/admin/student-lookup" in r_adm.text
    assert "/api/manage/admin/staff" in r_adm.text


def test_admin_attendance_and_subject_routed_submissions():
    tok_a, _ = _signup_admin("Prof Alice", "alice@demo.edu", "EMP601", "COMP")
    tok_b, _ = _signup_admin("Prof Bob", "bob@demo.edu", "EMP602", "COMP")
    tok_riya, stu_riya = _signup_student("Riya Sharma", "riya21@demo.edu", "21", "COMP", "A")
    tok_kabir, _ = _signup_student("Kabir Patel", "kabir15@demo.edu", "15", "IT", "B")

    # Student starts with zeroed view-only attendance across default subjects
    r_ov0 = client.get("/api/manage/student/overview", headers={"Authorization": f"Bearer {tok_riya}"})
    assert r_ov0.status_code == 200
    assert all(x["present"] == 0 and x["total"] == 0 for x in r_ov0.json()["attendance"])
    stu_riya_id = r_ov0.json()["student"]["id"]

    # Admin increments Riya's Subject 1 attendance (+1 present / +1 total)
    r_att = client.post(
        "/api/manage/admin/attendance",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "student_id": stu_riya_id,
            "roll_number": "21",
            "student_name": "Riya Sharma",
            "department": "COMP",
            "year": "FE",
            "division": "A",
            "subject": "Subject 1",
            "present_delta": 1,
            "total_delta": 1,
        },
    )
    assert r_att.status_code == 200, r_att.text
    assert r_att.json()["present"] == 1 and r_att.json()["total"] == 1

    r_ov1 = client.get("/api/manage/student/overview", headers={"Authorization": f"Bearer {tok_riya}"})
    assert r_ov1.status_code == 200
    sub1 = next(x for x in r_ov1.json()["attendance"] if x["subject"] == "Subject 1")
    assert sub1 == {"subject": "Subject 1", "present": 1, "total": 1}

    # Allocate Prof Alice -> Subject 1 (COMP FE A), Prof Bob -> Subject 2 (COMP FE A)
    r_s1 = client.post(
        "/api/manage/admin/staff",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"staff_email": "alice@demo.edu", "subject": "Subject 1", "department": "COMP", "year": "FE", "division": "A"},
    )
    assert r_s1.status_code == 201, r_s1.text
    r_s2 = client.post(
        "/api/manage/admin/staff",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"staff_email": "bob@demo.edu", "subject": "Subject 2", "department": "COMP", "year": "FE", "division": "A"},
    )
    assert r_s2.status_code == 201, r_s2.text

    # Student submits any format (.py + link) for Subject 1 and (.zip) for Subject 2
    r_sub1 = client.post(
        "/api/manage/student/submit",
        headers={"Authorization": f"Bearer {tok_riya}"},
        data={
            "submission_type": "assignment",
            "subject": "Subject 1",
            "item_title": "Assignment 1: Subject 1: Topic 1",
            "link_url": "https://github.com/example/binary-search",
            "year": "FE",
        },
        files={"file": ("solution.py", io.BytesIO(b"print('ok')"), "text/x-python")},
    )
    assert r_sub1.status_code == 201, r_sub1.text
    d1 = r_sub1.json()
    assert d1["allocated_teacher_name"] == "Prof Alice"
    assert d1["roll_number"] == "21"
    assert d1["file_name"] == "solution.py"

    r_sub2 = client.post(
        "/api/manage/student/submit",
        headers={"Authorization": f"Bearer {tok_riya}"},
        data={
            "submission_type": "activity",
            "subject": "Subject 2",
            "item_title": "Activity 1: Subject 2: Topic 1",
            "link_url": "",
            "year": "FE",
        },
        files={"file": ("lab_pack.zip", io.BytesIO(b"PK\x03\x04demo"), "application/zip")},
    )
    assert r_sub2.status_code == 201, r_sub2.text
    assert r_sub2.json()["allocated_teacher_name"] == "Prof Bob"

    # Subject-scoped isolation: Alice sees Subject 1 only; Bob sees Subject 2 only
    r_alice_mine = client.get("/api/manage/admin/submissions?scope=mine", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_alice_mine.status_code == 200
    alice_titles = [s["item_title"] for s in r_alice_mine.json()["submissions"]]
    assert "Assignment 1: Subject 1: Topic 1" in alice_titles
    assert "Activity 1: Subject 2: Topic 1" not in alice_titles

    r_bob_mine = client.get("/api/manage/admin/submissions?scope=mine", headers={"Authorization": f"Bearer {tok_b}"})
    assert r_bob_mine.status_code == 200
    bob_titles = [s["item_title"] for s in r_bob_mine.json()["submissions"]]
    assert "Activity 1: Subject 2: Topic 1" in bob_titles
    assert "Assignment 1: Subject 1: Topic 1" not in bob_titles

    # Download submitted file preserves original filename & bytes
    r_dl = client.get(f"/api/manage/submissions/{d1['id']}/download", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_dl.status_code == 200
    assert r_dl.content == b"print('ok')"

    # Bottom student deep lookup tests: dept, dept+name, dept+year+div+roll
    r_lk_dept = client.get("/api/manage/admin/student-lookup?q=COMP", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_lk_dept.status_code == 200
    comp_rolls = {s["student"]["roll_number"] for s in r_lk_dept.json()["students"]}
    assert "21" in comp_rolls and "15" not in comp_rolls

    r_lk_spec = client.get("/api/manage/admin/student-lookup?q=COMP%20FE%20A%20Riya", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_lk_spec.status_code == 200
    matches = r_lk_spec.json()["students"]
    assert len(matches) == 1
    assert matches[0]["student"]["name"] == "Riya Sharma"
    assert matches[0]["attendance_summary"] == {"present": 1, "total": 1, "pct": 100}
    assert matches[0]["assignments_count"] == 1
    assert matches[0]["activities_count"] == 1

    r_lk_roll = client.get("/api/manage/admin/student-lookup?q=COMP%20FE%20A%2021", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_lk_roll.status_code == 200
    assert r_lk_roll.json()["students"][0]["student"]["roll_number"] == "21"


def test_cloudflare_fallback_helper(monkeypatch):
    from types import SimpleNamespace
    from app import voice_studio, files

    sample_lesson = {
        "title": "Stacks",
        "context": "LIFO structure",
        "important_line": "Push and pop operate on top",
        "key_points": ["LIFO", "Push", "Pop", "Peek", "O(1)"],
        "advantages": ["Fast", "Simple"],
        "disadvantages": ["Fixed size if array"],
        "applications": ["Undo", "Recursion"],
        "example": "Plate stack",
        "images": [],
    }
    fake_settings = lambda: SimpleNamespace(
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        gemini_fallback_models="gemini-2.0-flash",
        cf_account_id="cf_acc",
        cf_api_token="cf_tok",
    )
    monkeypatch.setattr(voice_studio, "get_settings", fake_settings)
    monkeypatch.setattr(voice_studio, "_cloudflare_llm", lambda *a, **kw: voice_studio._LLMResp(json.dumps(sample_lesson)))

    out = voice_studio.gemini_call(contents="Explain stacks").text
    assert json.loads(out)["title"] == "Stacks"

    monkeypatch.setattr(files, "get_settings", fake_settings)
    monkeypatch.setattr(voice_studio, "_cloudflare_llm", lambda *a, **kw: voice_studio._LLMResp(json.dumps({"title": "Notes", "sections": []})))
    assert json.loads(files.call_gemini("Summarize notes"))["title"] == "Notes"


def test_whisperflow_and_smartboard_noise_filter(monkeypatch):
    from app import voice_studio

    r_sb = client.get("/smartboard.html")
    assert r_sb.status_code == 200 and 'id="micEngine"' in r_sb.text and "whisperflow" in r_sb.text
    r_js = client.get("/static/smartboard.js")
    assert r_js.status_code == 200 and "startWhisperFlow" in r_js.text and "encodeWav16k" in r_js.text

    # Non-content classroom chatter must be ignored cleanly (nothing unnecessary added to board)
    r_chatter = client.post(
        "/smart_format",
        json={"speech": "Hello students, can you hear me?", "subject": "General", "current_topic": ""},
    )
    assert r_chatter.status_code == 200
    assert r_chatter.json()["ignore"] is True
    assert r_chatter.json()["points"] == []

    # Whisper hallucination filter ("Thank you." with low VAD)
    monkeypatch.setattr(
        voice_studio,
        "_transcribe_whisperflow",
        lambda raw, **kw: ("Thank you.", {"model": "test", "duration_after_vad": 0.05}),
    )
    r_sil = client.post(
        "/whisperflow",
        data={"subject": "Mathematics", "lang": "en-IN", "current_topic": "", "smart": "true"},
        files={"audio": ("chunk.wav", io.BytesIO(b"RIFF" + b"\x00" * 1024), "audio/wav")},
    )
    assert r_sil.status_code == 200
    assert r_sil.json()["ignored"] is True
    assert r_sil.json()["formatted"] is None

    # Teachable speech via WhisperFlow returns extracted title, subpoints & main detail only
    monkeypatch.setattr(
        voice_studio,
        "_transcribe_whisperflow",
        lambda raw, **kw: (
            "Okay let's see today's topic is Binary Search which divides sorted arrays in half with O log n complexity.",
            {"model": "test", "duration_after_vad": 2.4},
        ),
    )
    monkeypatch.setattr(
        voice_studio,
        "gemini_call",
        lambda **kw: voice_studio._LLMResp(
            json.dumps(
                {
                    "ignore": False,
                    "talking_about": "Binary Search",
                    "title": "Binary Search",
                    "points": [
                        {"level": "subpoint", "label": "Mechanism", "text": "Divides sorted array in half", "color": "#38bdf8"},
                        {"level": "subpoint", "label": "Complexity", "text": "Runs in O(log n) time", "color": "#43d97b"},
                    ],
                    "definition": "Fast search by halving sorted intervals.",
                    "formula": "mid = (low + high) / 2",
                    "important": "Requires sorted input data.",
                    "image_query": "binary search sorted array",
                    "image_prompt": "Clean horizontal array blocks showing midpoint split.",
                    "image_style": "2d",
                }
            )
        ),
    )
    r_wf = client.post(
        "/whisperflow",
        data={"subject": "DSA / Programming", "lang": "en-IN", "current_topic": "", "smart": "true"},
        files={"audio": ("chunk.wav", io.BytesIO(b"RIFF" + b"\x00" * 1024), "audio/wav")},
    )
    assert r_wf.status_code == 200
    body = r_wf.json()
    assert body["ignored"] is False
    assert body["formatted"]["title"] == "Binary Search"
    assert len(body["formatted"]["points"]) == 2
    assert body["formatted"]["formula"] == "mid = (low + high) / 2"


def test_smart_search_series_deduplication_and_noise_stripping():
    from app import voice_studio

    norm_q, kws, wants_map = voice_studio._clean_search_kws("india's bihar state image")
    assert "image" not in kws
    assert "bihar" in kws and "india" in kws
    assert wants_map is False

    # Roman-numeral photo series must collapse to one key so 6 identical copies never repeat
    k1 = voice_studio._series_key("The Great Buddha statue of Bodhgaya in the state of Bihar, I")
    k2 = voice_studio._series_key("The Great Buddha statue of Bodhgaya in the state of Bihar, II")
    k3 = voice_studio._series_key("The Great Buddha statue of Bodhgaya in the state of Bihar, VI")
    assert k1 == k2 == k3


def test_profile_photos_trail_and_scoped_announcements():
    tok_prof, _ = _signup_admin("Prof. Meera Joshi", "meera.prof@demo.edu", "EMP701", "COMP,IT")
    tok_comp, _ = _signup_student("Sana Khan", "sana.comp@demo.edu", "31", "COMP", "A")
    tok_it, _ = _signup_student("Rohan Verma", "rohan.it@demo.edu", "12", "IT", "B")

    # Profile details endpoints return personal fields for both Admin & Student
    p_adm = client.get("/api/manage/profile", headers={"Authorization": f"Bearer {tok_prof}"}).json()
    assert p_adm["name"] == "Prof. Meera Joshi"
    assert p_adm["employee_id"] == "EMP701"
    assert p_adm["designation"] == "Assistant Professor"

    p_stu = client.get("/api/manage/profile", headers={"Authorization": f"Bearer {tok_comp}"}).json()
    assert p_stu["name"] == "Sana Khan"
    assert p_stu["roll_number"] == "31"
    assert p_stu["department"] == "COMP"

    # Upload profile photo for Admin & Student and fetch it cleanly
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    up_adm = client.post(
        "/api/manage/profile/photo",
        headers={"Authorization": f"Bearer {tok_prof}"},
        files={"file": ("prof.png", io.BytesIO(png_bytes), "image/png")},
    )
    assert up_adm.status_code == 200 and up_adm.json()["photo_url"]
    assert client.get(up_adm.json()["photo_url"]).status_code == 200

    up_stu = client.post(
        "/api/manage/profile/photo",
        headers={"Authorization": f"Bearer {tok_comp}"},
        files={"file": ("sana.png", io.BytesIO(png_bytes), "image/png")},
    )
    assert up_stu.status_code == 200 and up_stu.json()["photo_url"]
    assert client.get(up_stu.json()["photo_url"]).status_code == 200

    # Publish COMP-only announcement + ALL announcement
    a1 = client.post(
        "/api/manage/announcements",
        headers={"Authorization": f"Bearer {tok_prof}"},
        json={"category": "Exam", "title": "COMP Lab Viva", "body": "Viva starts at 10 AM.", "scope": "COMP"},
    )
    assert a1.status_code == 201
    a2 = client.post(
        "/api/manage/announcements",
        headers={"Authorization": f"Bearer {tok_prof}"},
        json={"category": "Notice", "title": "Annual Fest", "body": "Registrations open.", "scope": "ALL"},
    )
    assert a2.status_code == 201

    comp_news = [x["title"] for x in client.get("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_comp}"}).json()]
    it_news = [x["title"] for x in client.get("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_it}"}).json()]
    assert "COMP Lab Viva" in comp_news and "Annual Fest" in comp_news
    assert "COMP Lab Viva" not in it_news and "Annual Fest" in it_news

    # HTML checks for top activity breadcrumb trail & name-above-photo profile card
    stu_html = client.get("/student.html").text
    adm_html = client.get("/admin.html").text
    assert 'id="navTrail"' in stu_html and 'id="stuProfileCard"' in stu_html and "prof-name-top" in stu_html
    assert 'id="adminNavTrail"' in adm_html and 'id="admProfileCard"' in adm_html and "prof-name-top" in adm_html


def test_dynamic_admin_tables_late_video_and_daily_work():
    from sqlalchemy import inspect as sa_inspect
    from app.db import engine

    tok_adm, _ = _signup_admin("Prof. Sneha Patil", "sneha.tbl@demo.edu", "EMP888", "COMP")
    tok_stu, _ = _signup_student("Karan More", "karan.tbl@demo.edu", "45", "COMP", "A")

    # 1. Admin signup auto-created both physical SQL tables (class records + daily work)
    tbls_resp = client.get("/api/manage/admin/my-tables", headers={"Authorization": f"Bearer {tok_adm}"})
    assert tbls_resp.status_code == 200
    created_names = [t["table_name"] for t in tbls_resp.json()["tables"]]
    assert any(n.startswith("staff_records_") for n in created_names)
    assert any(n.startswith("staff_daily_work_") for n in created_names)
    physical_tables = set(sa_inspect(engine).get_table_names())
    for n in created_names:
        assert n in physical_tables

    # 2. Allocating class & subject provisions a dedicated class-subject SQL table
    r_al = client.post(
        "/api/manage/admin/staff",
        headers={"Authorization": f"Bearer {tok_adm}"},
        json={"staff_email": "sneha.tbl@demo.edu", "subject": "Subject 3", "department": "COMP", "year": "FE", "division": "A"},
    )
    assert r_al.status_code == 201
    cls_tbl = r_al.json()["table_name"]
    assert cls_tbl in set(sa_inspect(engine).get_table_names())

    # 3. Admin issues an assignment with a past deadline + logs PPT creation time spent
    r_inst = client.post(
        "/api/manage/admin/instructions",
        headers={"Authorization": f"Bearer {tok_adm}"},
        json={
            "record_type": "assignment",
            "department": "COMP",
            "year": "FE",
            "division": "A",
            "subject": "Subject 3",
            "title": "Build Video Presentation",
            "detail": "Submit a short video explanation in MP4 or link.",
            "due_at": "2020-01-01T10:00:00Z",
            "duration_seconds": 60,
        },
    )
    assert r_inst.status_code == 201

    r_wk = client.post(
        "/api/manage/admin/work-log",
        headers={"Authorization": f"Bearer {tok_adm}"},
        json={
            "activity_type": "create_ppt",
            "activity_detail": "Created Binary Trees PPT Deck",
            "department": "COMP",
            "year": "FE",
            "division": "A",
            "subject": "Subject 3",
            "duration_seconds": 145,
        },
    )
    assert r_wk.status_code == 201

    # 4. Student submits a video (.mp4) AFTER the past due_at deadline + sends lecture feedback
    r_sub = client.post(
        "/api/manage/student/submit",
        headers={"Authorization": f"Bearer {tok_stu}"},
        data={
            "submission_type": "assignment",
            "subject": "Subject 3",
            "item_title": "Build Video Presentation",
            "link_url": "",
            "year": "FE",
        },
        files={"file": ("answer_clip.mp4", io.BytesIO(b"\x00\x00\x00\x18ftypmp42"), "video/mp4")},
    )
    assert r_sub.status_code == 201, r_sub.text
    sub_d = r_sub.json()
    assert sub_d["is_video_sent"] is True
    assert "answer_clip.mp4" in sub_d["video_details"]
    assert sub_d["is_late_submission"] is True
    assert "Karan More" in sub_d["late_submission_student_data"]

    r_fb = client.post(
        "/api/manage/student/feedback",
        headers={"Authorization": f"Bearer {tok_stu}"},
        json={"subject": "Subject 3", "message": "Please explain AVL rotation once more", "year": "FE"},
    )
    assert r_fb.status_code == 201

    # 5. Verify both class records & daily work logs inside Admin's auto-created tables
    summary = client.get("/api/manage/admin/my-tables", headers={"Authorization": f"Bearer {tok_adm}"}).json()
    daily_work = summary["daily_work"]
    assert any(w["activity_type"] == "account_created" for w in daily_work)
    ppt_row = next(w for w in daily_work if w["activity_type"] == "create_ppt")
    assert ppt_row["duration_display"] == "2m 25s"
    assert ppt_row["work_date"] and ppt_row["work_time"] and ppt_row["work_day"]

    recs = summary["class_records"]
    assert any(r["record_type"] == "student_response" and "AVL rotation" in r["student_response"] for r in recs)
    late_row = next(r for r in recs if r["is_late_submission"] and r["student_name"] == "Karan More")
    assert late_row["is_video_sent"] is True
    assert "LATE_SUBMISSION" in late_row["late_submission_student_data"]


def test_student_2_tables_profile_setup_and_hod_dashboard():
    from sqlalchemy import inspect as sa_inspect
    from app.db import engine

    # 1. Verify HTML assets for HOD dashboard & post-signup Profile Setup
    r_hod = client.get("/hod.html")
    assert r_hod.status_code == 200 and "hodSlotGrid" in r_hod.text and "hodStaffList" in r_hod.text
    r_login = client.get("/login.html")
    assert r_login.status_code == 200 and "profile_setup" in r_login.text and "saveProfBtn" in r_login.text

    # 2. HOD signup automatically routes redirect -> hod.html
    r_hs = client.post(
        "/api/auth/signup/admin",
        json={
            "name": "Dr. Kavita Kulkarni",
            "employee_id": "HOD901",
            "college": "Zeal Tech College",
            "designation": "Head of Department",
            "departments": "COMP",
            "email": "hod.comp@zeal.edu",
            "password": "Password123!",
        },
    )
    assert r_hs.status_code == 201, r_hs.text
    assert r_hs.json()["redirect"] == "hod.html"
    tok_hod = r_hs.json()["token"]

    # Two regular teachers at same college
    r_t1 = client.post(
        "/api/auth/signup/admin",
        json={
            "name": "Prof. Amit Desai",
            "employee_id": "TCH902",
            "college": "Zeal Tech College",
            "designation": "Teacher",
            "departments": "COMP",
            "email": "amit@zeal.edu",
            "password": "Password123!",
        },
    )
    assert r_t1.status_code == 201 and r_t1.json()["redirect"] == "admin.html"
    r_t2 = client.post(
        "/api/auth/signup/admin",
        json={
            "name": "Prof. Neha Shah",
            "employee_id": "TCH903",
            "college": "Zeal Tech College",
            "designation": "Teacher",
            "departments": "COMP",
            "email": "neha@zeal.edu",
            "password": "Password123!",
        },
    )
    assert r_t2.status_code == 201

    # 3. Student signup creates 2 physical tables (yearly submissions + video/quiz performance)
    r_st = client.post(
        "/api/auth/signup/student",
        json={
            "name": "Tanvi Joshi",
            "college": "Zeal Tech College",
            "department": "COMP",
            "division": "A",
            "roll_number": "14",
            "email": "tanvi@zeal.edu",
            "password": "Password123!",
        },
    )
    assert r_st.status_code == 201
    tok_stu = r_st.json()["token"]

    st_tbls = client.get("/api/manage/student/my-tables", headers={"Authorization": f"Bearer {tok_stu}"})
    assert st_tbls.status_code == 200
    st_names = [t["table_name"] for t in st_tbls.json()["tables"]]
    assert any(n.startswith("stu_submissions_") for n in st_names)
    assert any(n.startswith("stu_video_perf_") for n in st_names)
    phys = set(sa_inspect(engine).get_table_names())
    for n in st_names:
        assert n in phys

    # 4. Complete profile form for Student & HOD -> persisted on GET /api/manage/profile
    up_st = client.post(
        "/api/manage/profile",
        headers={"Authorization": f"Bearer {tok_stu}"},
        json={"full_name": "Tanvi Joshi", "phone": "9876543210", "city": "Pune", "qualification": "SE", "bio": "AI Enthusiast"},
    )
    assert up_st.status_code == 200 and up_st.json()["profile_completed"] is True and up_st.json()["city"] == "Pune"

    # 5. Student submits assignment & answers video question -> stored in both dynamic student tables
    r_sub = client.post(
        "/api/manage/student/submit",
        headers={"Authorization": f"Bearer {tok_stu}"},
        data={"submission_type": "assignment", "subject": "DSA", "item_title": "Linked List Lab", "link_url": "https://example.com/ll", "year": "SE"},
    )
    assert r_sub.status_code == 201
    r_vp = client.post(
        "/api/manage/student/video-performance",
        headers={"Authorization": f"Bearer {tok_stu}"},
        json={
            "year": "SE", "subject": "DSA", "lecture_title": "Linked Lists Intro",
            "question_index": 1, "question_text": "What is head pointer?",
            "selected_option": "First node reference", "correct_option": "First node reference",
            "is_correct": True, "watch_seconds": 95,
        },
    )
    assert r_vp.status_code == 201 and r_vp.json()["is_correct"] is True

    st_after = client.get("/api/manage/student/my-tables", headers={"Authorization": f"Bearer {tok_stu}"}).json()
    assert st_after["stats"]["total_submissions"] >= 1
    assert st_after["stats"]["questions_answered"] == 1 and st_after["stats"]["accuracy_pct"] == 100

    # 6. HOD inspects free teachers, allocates Prof. Amit to Monday 09:00-10:00, verifies student slot complete & daily load
    ov1 = client.get(
        "/api/manage/hod/overview?department=COMP&year=FE&division=A&day=Monday&time_slot=09:00-10:00",
        headers={"Authorization": f"Bearer {tok_hod}"},
    ).json()
    amit = next(s for s in ov1["staff_status"] if "Amit" in s["name"])
    neha = next(s for s in ov1["staff_status"] if "Neha" in s["name"])
    assert amit["is_free_at_slot"] is True and amit["lectures_today"] == 0

    al = client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "department": "COMP", "year": "FE", "division": "A",
            "day_of_week": "Monday", "time_slot": "09:00-10:00",
            "subject": "DSA", "staff_admin_id": amit["admin_id"],
        },
    )
    assert al.status_code == 201 and al.json()["status"] == "Complete"

    # Conflict guard: Amit is busy at 09:00-10:00 for another class, while Neha is FREE with 0 lectures (Recommended)
    ov2 = client.get(
        "/api/manage/hod/overview?department=COMP&year=SE&division=B&day=Monday&time_slot=09:00-10:00",
        headers={"Authorization": f"Bearer {tok_hod}"},
    ).json()
    amit2 = next(s for s in ov2["staff_status"] if s["admin_id"] == amit["admin_id"])
    neha2 = next(s for s in ov2["staff_status"] if s["admin_id"] == neha["admin_id"])
    assert amit2["is_free_at_slot"] is False and amit2["lectures_today"] == 1
    assert neha2["is_free_at_slot"] is True and neha2["lectures_today"] == 0 and neha2["recommended"] is True

    clash = client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "department": "COMP", "year": "SE", "division": "B",
            "day_of_week": "Monday", "time_slot": "09:00-10:00",
            "subject": "DBMS", "staff_admin_id": amit["admin_id"],
        },
    )
    assert clash.status_code == 409

    # Student timetable shows HOD-allotted slot for COMP FE A
    stu_slots = client.get("/api/manage/student/timetable-slots?year=FE", headers={"Authorization": f"Bearer {tok_stu}"}).json()
    assert any(s["subject"] == "DSA" and "Amit" in s["staff_name"] and s["status"] == "Complete" for s in stu_slots)





