import io
import json
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _signup_admin(name="Staff Teacher", email="staff1@demo.edu", emp="EMP501", dept="COMP", designation="Assistant Professor"):
    r = client.post(
        "/api/auth/signup/admin",
        json={
            "name": name,
            "employee_id": emp,
            "college": "Demo Engineering College",
            "designation": designation,
            "departments": dept,
            "email": email,
            "password": "Password123!",
        },
    )
    assert r.status_code == 201, r.text
    tok = r.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
    return tok, me


def _signup_student(name="Riya Sharma", email="riya@demo.edu", roll="21", dept="COMP", div="A", year="FE"):
    r = client.post(
        "/api/auth/signup/student",
        json={
            "name": name,
            "college": "Demo Engineering College",
            "department": dept,
            "year": year,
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

    # 7. Verify 07:00 AM morning timetable slots (2-hr Practical, 1-hr Lectures, 30-min Break, next 1-hr Lectures)
    tt_struct = client.get("/api/manage/timetable-structure").json()
    slot_keys = [s["time_slot"] for s in tt_struct["slots"]]
    assert slot_keys == ["07:00-09:00", "09:00-10:00", "10:00-11:00", "11:00-11:30", "11:30-12:30", "12:30-13:30"]
    assert tt_struct["slots"][0]["slot_kind"] == "Practical" and tt_struct["slots"][0]["duration"] == "2 hr"
    assert tt_struct["slots"][3]["is_break"] is True and tt_struct["slots"][3]["duration"] == "30 min"

    brk_rej = client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "department": "COMP", "year": "FE", "division": "A",
            "day_of_week": "Monday", "time_slot": "11:00-11:30",
            "subject": "Break Test", "staff_admin_id": neha["admin_id"],
        },
    )
    assert brk_rej.status_code == 422

    adm_slots = client.get(
        "/api/manage/admin/timetable-slots?department=COMP&year=FE&division=A",
        headers={"Authorization": f"Bearer {tok_hod}"},
    )
    assert adm_slots.status_code == 200 and any(s["subject"] == "DSA" for s in adm_slots.json())

    # 8. Verify top-left Profile button, logout confirmation modal & personal staff schedule across dashboards
    tok_t1 = r_t1.json()["token"]
    my_sch = client.get("/api/manage/admin/my-schedule", headers={"Authorization": f"Bearer {tok_t1}"})
    assert my_sch.status_code == 200
    assert any(s["subject"] == "DSA" and s["department"] == "COMP" and s["division"] == "A" for s in my_sch.json()["slots"])

    for pg, btn_id, mod_id in [
        ("/student.html", "openStuProfileBtn", "stuProfileModal"),
        ("/admin.html", "openAdmProfileBtn", "admProfileModal"),
        ("/hod.html", "openHodProfileBtn", "hodProfileModal"),
    ]:
        rp = client.get(pg)
        assert rp.status_code == 200
        assert btn_id in rp.text and f'id="{mod_id}" hidden' in rp.text
        assert 'id="logoutConfirmModal" hidden' in rp.text and "logoutTriggerBtn" in rp.text
        assert "dash-shell" not in rp.text

    # 9. Verify wireframe Student layout, built-in 7 AM timetable PNGs, custom upload & live slot edit sync
    rs_wire = client.get("/student.html").text
    assert "stu-wire" in rs_wire and "stuLeftCircle" in rs_wire
    assert "Attendance" in rs_wire and "Submission" in rs_wire and "Extra lecture" in rs_wire
    assert client.get("/static/timetable_board.js").status_code == 200
    for tpl in ("teal-morning", "amber-morning", "classic-white"):
        assert client.get(f"/static/timetable_templates/{tpl}.png").status_code == 200

    # Staff applies custom image for COMP FE A and edits a slot -> image remains & student sees live updated slot
    up_tt = client.post(
        "/api/manage/timetable/image",
        headers={"Authorization": f"Bearer {tok_t1}"},
        data={"department": "COMP", "year": "FE", "division": "A"},
        files={"file": ("college_tt.png", io.BytesIO(b"\x89PNG\r\n\x1a\nDEMO"), "image/png")},
    )
    assert up_tt.status_code == 201 and up_tt.json()["original_name"] == "college_tt.png"
    stu_img = client.get("/api/manage/timetable/image?year=FE", headers={"Authorization": f"Bearer {tok_stu}"})
    assert stu_img.status_code == 200 and stu_img.json()["is_uploaded"] is True
    assert client.get(stu_img.json()["image_url"]).content.startswith(b"\x89PNG")

    # Staff edits slot directly (omitting staff_admin_id uses logged-in staff) -> image unchanged, slot updated!
    edit_sl = client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_t1}"},
        json={
            "department": "COMP", "year": "FE", "division": "A",
            "day_of_week": "Monday", "time_slot": "07:00-09:00",
            "subject": "Python Practical Lab",
        },
    )
    assert edit_sl.status_code == 201 and edit_sl.json()["subject"] == "Python Practical Lab"
    stu_slots2 = client.get("/api/manage/student/timetable-slots?year=FE", headers={"Authorization": f"Bearer {tok_stu}"}).json()
    assert any(s["subject"] == "Python Practical Lab" and s["time_slot"] == "07:00-09:00" for s in stu_slots2)
    assert client.get("/api/manage/timetable/image?year=FE", headers={"Authorization": f"Bearer {tok_stu}"}).json()["original_name"] == "college_tt.png"

    # 10. Subject Workspace (Syllabus Unit 1..4 green highlight, Lecture Logs, Boxy Activities & Free Deployer)
    assert "renderHotspotsHtml" in client.get("/static/timetable_board.js").text
    assert all(m in rs_wire for m in ("tt-hotspot", "Previous lecture", "Extra point Notes", "act-box-grid", "deployProjBtn", "syl-unit"))

    ov_subj = client.get("/api/manage/subject/overview?subject=DSA&year=FE", headers={"Authorization": f"Bearer {tok_stu}"})
    assert ov_subj.status_code == 200
    sd = ov_subj.json()
    assert len(sd["syllabus_units"]) == 4 and sd["syllabus_units"][0]["is_completed"] is True

    # Teacher logs held lecture & completes Unit 2 -> Student sees green Unit 2 & exact day/timing/present count
    lg_res = client.post(
        "/api/manage/subject/lecture-log",
        headers={"Authorization": f"Bearer {tok_t1}"},
        json={
            "subject": "DSA", "department": "COMP", "year": "FE", "division": "A",
            "day_of_week": "Tuesday", "time_slot": "09:00 AM - 10:00 AM",
            "topic_taught": "Linked List Traversal", "present_count": 55, "total_students": 60,
            "unit_number": 2, "mark_unit_complete": True,
        },
    )
    assert lg_res.status_code == 201 and lg_res.json()["present_count"] == 55

    ov_subj2 = client.get("/api/manage/subject/overview?subject=DSA&year=FE", headers={"Authorization": f"Bearer {tok_stu}"}).json()
    assert ov_subj2["completed_units_count"] == 2 and ov_subj2["syllabus_units"][1]["is_completed"] is True
    assert any(l["day_of_week"] == "Tuesday" and l["present_count"] == 55 for l in ov_subj2["lecture_logs"])

    # Student deploys free project with HTML code + Streamlit GitHub cloud link
    dep1 = client.post(
        "/api/manage/subject/projects/deploy",
        headers={"Authorization": f"Bearer {tok_stu}"},
        data={
            "subject": "DSA", "year": "FE", "project_title": "DSA Visualizer Web",
            "github_repo_url": "https://github.com/Ankita2005899/dsa-app",
            "branch": "main", "entry_file": "index.html",
            "framework": "Static Web (HTML/CSS/JS)", "description": "Live DSA Demo",
        },
        files={"file": ("index.html", io.BytesIO(b"<h1>DSA Visualizer Live!</h1>"), "text/html")},
    )
    assert dep1.status_code == 201 and dep1.json()["deploy_status"] == "Deployed Live"
    prev_html = client.get(dep1.json()["live_url"])
    assert prev_html.status_code == 200 and "DSA Visualizer Live!" in prev_html.text

    dep2 = client.post(
        "/api/manage/subject/projects/deploy",
        headers={"Authorization": f"Bearer {tok_stu}"},
        data={
            "subject": "DSA", "year": "FE", "project_title": "Streamlit Sort App",
            "github_repo_url": "https://github.com/Ankita2005899/sort-streamlit",
            "branch": "main", "entry_file": "app.py",
            "framework": "Streamlit App", "description": "Streamlit app",
        },
    )
    assert dep2.status_code == 201 and "share.streamlit.io/deploy" in dep2.json()["cloud_deploy_url"]


def test_student_year_locked_to_signup_and_no_year_switcher():
    """Student timetable stays locked to account year+division with no FY/SY/TY/BE switcher."""
    tok_hod, _ = _signup_admin(name="HOD Yr", email="hod.yr@college.edu", emp="HOD901", designation="Head of Department")
    tok_t, _ = _signup_admin(name="Prof Yr", email="prof.yr@college.edu", emp="EMP901", designation="Teacher")
    tok_te, _ = _signup_student(name="TE Student", email="te.stu@college.edu", roll="91", div="B", year="TE")

    # Profile and overview expose the student's signup year
    prof = client.get("/api/manage/profile", headers={"Authorization": f"Bearer {tok_te}"}).json()
    ov = client.get("/api/manage/student/overview", headers={"Authorization": f"Bearer {tok_te}"}).json()
    assert prof["year"] == "TE" and ov["student"]["year"] == "TE"

    # Allot one slot for FE Div B and one slot for TE Div B
    client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "department": "COMP", "year": "FE", "division": "B",
            "day_of_week": "Monday", "time_slot": "09:00-10:00",
            "subject": "FE Subject Only", "staff_email": "prof.yr@college.edu",
        },
    )
    client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "department": "COMP", "year": "TE", "division": "B",
            "day_of_week": "Tuesday", "time_slot": "09:00-10:00",
            "subject": "DBMS TE Subject", "staff_email": "prof.yr@college.edu",
        },
    )

    # Default timetable-slots call resolves directly to the student's signup year (TE Div B)
    slots = client.get("/api/manage/student/timetable-slots", headers={"Authorization": f"Bearer {tok_te}"}).json()
    subjects = {s["subject"] for s in slots}
    assert "DBMS TE Subject" in subjects and "FE Subject Only" not in subjects

    # Frontend UI has Year selector on login signup, and no year dropdown on student.html
    stu_html = client.get("/student.html").text
    login_html = client.get("/login.html").text
    assert 'id="stuTtYear"' not in stu_html and 'id="syr"' not in stu_html
    assert "sel('yr','Year'" in login_html


def test_subject_present_only_editable_by_teacher():
    """Student cannot edit/mark Present in student section; Teacher marks Present per subject."""
    tok_t, _ = _signup_admin(name="Prof DBMS", email="prof.dbms@college.edu", emp="EMP902", dept="AIDS", designation="Teacher")
    tok_s, _ = _signup_student(name="Kabir Test", email="kabir.test@college.edu", roll="301", dept="AI & Data Science", div="A", year="TE")
    stu_id = client.get("/api/manage/profile", headers={"Authorization": f"Bearer {tok_s}"}).json()["id"]

    # Student attempts to mark attendance or post lecture log -> strictly rejected (401)
    assert client.post(
        "/api/manage/admin/attendance",
        headers={"Authorization": f"Bearer {tok_s}"},
        json={"student_id": stu_id, "subject": "Database Management Systems", "present_delta": 1, "total_delta": 1},
    ).status_code == 401
    assert client.post(
        "/api/manage/subject/lecture-log",
        headers={"Authorization": f"Bearer {tok_s}"},
        json={"subject": "Database Management Systems", "department": "AIDS", "year": "TE", "division": "A", "present_count": 1},
    ).status_code == 401

    # Student subject overview hides editable student_roster; student UI has view-only history
    stu_ov = client.get("/api/manage/subject/overview?subject=Database+Management+Systems&year=TE", headers={"Authorization": f"Bearer {tok_s}"}).json()
    assert stu_ov["student_roster"] == []
    assert "View Only" in client.get("/student.html").text
    assert "data-subjattp" in client.get("/admin.html").text

    # Teacher subject overview includes the enrolled student roster, and teacher marks +1 Present for that subject
    adm_ov = client.get("/api/manage/subject/overview?subject=Database+Management+Systems&department=AIDS&year=TE&division=A", headers={"Authorization": f"Bearer {tok_t}"}).json()
    assert any(r["roll_number"] == "301" and r["subject_present"] == 0 for r in adm_ov["student_roster"])

    mk = client.post(
        "/api/manage/admin/attendance",
        headers={"Authorization": f"Bearer {tok_t}"},
        json={"student_id": stu_id, "roll_number": "301", "student_name": "Kabir Test", "department": "AIDS", "year": "TE", "division": "A", "subject": "Database Management Systems", "present_delta": 1, "total_delta": 1},
    )
    assert mk.status_code == 200 and mk.json()["present"] == 1
    adm_ov2 = client.get("/api/manage/subject/overview?subject=Database+Management+Systems&department=AIDS&year=TE&division=A", headers={"Authorization": f"Bearer {tok_t}"}).json()
    assert any(r["roll_number"] == "301" and r["subject_present"] == 1 and r["subject_pct"] == 100 for r in adm_ov2["student_roster"])


def test_targeted_announcements_popup_claims_and_5min_expiry():
    """Announcements target Student/Teacher/HOD by Year, record Accept/Claim/Close in announcement_responses, deliver claim reasons to sender, and auto-expire after 5 min."""
    from datetime import timedelta
    from sqlalchemy import inspect as sa_inspect
    from app.db import ClassAnnouncement, SessionLocal, engine, _now

    tok_hod, _ = _signup_admin(name="HOD Ann", email="hod.ann@college.edu", emp="HOD950", dept="AIDS", designation="Head of Department")
    tok_fe_t, _ = _signup_admin(name="FE Prof", email="fe.prof@college.edu", emp="EMP951", dept="AIDS", designation="Teacher")
    tok_te_t, _ = _signup_admin(name="TE Prof", email="te.prof@college.edu", emp="EMP952", dept="AIDS", designation="Teacher")
    tok_fe_s, _ = _signup_student(name="FE Stu", email="fe.stu@college.edu", roll="151", dept="AI & Data Science", div="A", year="FE")
    tok_te_s1, _ = _signup_student(name="TE Stu1", email="te1.stu@college.edu", roll="351", dept="AI & Data Science", div="A", year="TE")
    tok_te_s2, _ = _signup_student(name="TE Stu2", email="te2.stu@college.edu", roll="352", dept="AI & Data Science", div="B", year="TE")

    # Allocate FE Prof strictly to FE and TE Prof strictly to TE
    assert client.post("/api/manage/admin/staff", headers={"Authorization": f"Bearer {tok_hod}"}, json={
        "staff_email": "fe.prof@college.edu", "subject": "FDS FE", "department": "AIDS", "year": "FE", "division": "A",
    }).status_code == 201
    assert client.post("/api/manage/admin/staff", headers={"Authorization": f"Bearer {tok_hod}"}, json={
        "staff_email": "te.prof@college.edu", "subject": "ML TE", "department": "AIDS", "year": "TE", "division": "A",
    }).status_code == 201

    # 1. HOD sends announcement specifically to TE Students
    a_stu = client.post("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_hod}"}, json={
        "category": "Urgent", "title": "TE Project Review", "body": "Bring SYNOPSIS at 11:30 AM.",
        "target_role": "student", "target_department": "AIDS", "target_year": "TE", "target_division": "ALL",
    })
    assert a_stu.status_code == 201
    ann_id = a_stu.json()["id"]
    assert a_stu.json()["seconds_left"] > 0

    assert any(x["id"] == ann_id and x["already_responded"] is False for x in client.get("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_te_s1}"}).json())
    assert not any(x["id"] == ann_id for x in client.get("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_fe_s}"}).json())
    assert not any(x["id"] == ann_id for x in client.get("/api/manage/announcements?mode=inbox", headers={"Authorization": f"Bearer {tok_te_t}"}).json())

    # 2. TE Stu1 Accepts, TE Stu2 Claims with a reason -> counts + reason stored in announcement_responses & sent to HOD sender dashboard
    r_acc = client.post(f"/api/manage/announcements/{ann_id}/respond", headers={"Authorization": f"Bearer {tok_te_s1}"}, json={"action": "accept"})
    assert r_acc.status_code == 200 and r_acc.json()["accepted_count"] == 1 and r_acc.json()["already_responded"] is True

    r_clm = client.post(
        f"/api/manage/announcements/{ann_id}/respond",
        headers={"Authorization": f"Bearer {tok_te_s2}"},
        json={"action": "claim", "claim_reason": "Our lab batch overlaps at 11:30 AM"},
    )
    assert r_clm.status_code == 200 and r_clm.json()["accepted_count"] == 1 and r_clm.json()["claimed_count"] == 1

    # Appears only once: TE Stu1 now sees already_responded == True
    te1_item = next(x for x in client.get("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_te_s1}"}).json() if x["id"] == ann_id)
    assert te1_item["already_responded"] is True and te1_item["accepted_count"] == 1 and te1_item["claimed_count"] == 1

    # Sender (HOD) sees exact claim reason & counts on sender dashboard
    hod_sent = next(x for x in client.get("/api/manage/announcements?mode=sent", headers={"Authorization": f"Bearer {tok_hod}"}).json() if x["id"] == ann_id)
    assert hod_sent["accepted_count"] == 1 and hod_sent["claimed_count"] == 1
    assert any("overlaps at 11:30 AM" in c["claim_reason"] and c["responder_name"] == "TE Stu2" for c in hod_sent["claims"])

    # 3. Teacher target by Year: HOD targets TE Teachers -> TE Prof receives it, FE Prof does NOT
    a_tch = client.post("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_hod}"}, json={
        "category": "Notice", "title": "TE Staff Meeting", "body": "TE coordination meeting in HOD cabin.",
        "target_role": "teacher", "target_department": "AIDS", "target_year": "TE",
    })
    assert a_tch.status_code == 201
    tch_id = a_tch.json()["id"]
    assert any(x["id"] == tch_id for x in client.get("/api/manage/announcements?mode=inbox", headers={"Authorization": f"Bearer {tok_te_t}"}).json())
    assert not any(x["id"] == tch_id for x in client.get("/api/manage/announcements?mode=inbox", headers={"Authorization": f"Bearer {tok_fe_t}"}).json())
    # Close ('X') marks already_responded True cleanly
    r_cls = client.post(f"/api/manage/announcements/{tch_id}/respond", headers={"Authorization": f"Bearer {tok_te_t}"}, json={"action": "close"})
    assert r_cls.status_code == 200 and r_cls.json()["closed_count"] == 1

    # 4. Teacher -> HOD target
    a_hod = client.post("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_te_t}"}, json={
        "category": "Notice", "title": "Lab Equipment Needed", "body": "Requesting 5 GPUs for TE lab.",
        "target_role": "hod", "target_department": "AIDS",
    })
    assert a_hod.status_code == 201
    hod_inbox_ids = [x["id"] for x in client.get("/api/manage/announcements?mode=inbox", headers={"Authorization": f"Bearer {tok_hod}"}).json()]
    assert a_hod.json()["id"] in hod_inbox_ids

    # 5. After 5 minutes (expires_at in the past), announcement automatically disappears from every recipient dashboard
    with SessionLocal() as db:
        row = db.get(ClassAnnouncement, ann_id)
        row.expires_at = _now() - timedelta(seconds=10)
        db.commit()
    assert not any(x["id"] == ann_id for x in client.get("/api/manage/announcements", headers={"Authorization": f"Bearer {tok_te_s1}"}).json())

    # 6. DB table & static UI wiring checks
    assert "announcement_responses" in set(sa_inspect(engine).get_table_names())
    assert 'id="stuLookupCard"' in client.get("/admin.html").text
    assert "announcement_popup.js" in client.get("/student.html").text
    assert "annTargetRole" in client.get("/admin.html").text and "announcement_popup.js" in client.get("/admin.html").text
    assert "hodAnnRole" in client.get("/hod.html").text and "announcement_popup.js" in client.get("/hod.html").text
    assert "cmAnnAcceptBtn" in client.get("/static/announcement_popup.js").text


def test_faculty_presenti_checkbox_roster_updates_student_subject_dashboard():
    """Faculty Presenti selects Dept -> Year -> Div -> faculty's allotted subject, lists all division students with details, and checkbox attendance increases that subject on student dashboard."""
    tok_hod, _ = _signup_admin(name="HOD Pres", email="hod.pres@college.edu", emp="HOD980", dept="AIDS", designation="Head of Department")
    tok_prof, _ = _signup_admin(name="Prof ML", email="prof.ml@college.edu", emp="EMP981", dept="AIDS", designation="Teacher")
    tok_s1, _ = _signup_student(name="Anvi Rao", email="anvi.te@college.edu", roll="311", dept="AI & Data Science", div="A", year="TE")
    tok_s2, _ = _signup_student(name="Rohan Deshmukh", email="rohan.te@college.edu", roll="312", dept="AI & Data Science", div="A", year="TE")
    # Different division student should NOT appear in TE Div A roster
    _signup_student(name="Other Div", email="other.teb@college.edu", roll="321", dept="AI & Data Science", div="B", year="TE")

    assert client.post("/api/manage/admin/staff", headers={"Authorization": f"Bearer {tok_hod}"}, json={
        "staff_email": "prof.ml@college.edu", "subject": "Machine Learning", "department": "AIDS", "year": "TE", "division": "A",
    }).status_code == 201

    roster = client.get("/api/manage/admin/presenti-roster?department=AIDS&year=TE&division=A", headers={"Authorization": f"Bearer {tok_prof}"})
    assert roster.status_code == 200
    rd = roster.json()
    assert "Machine Learning" in rd["faculty_subjects"]
    assert rd["selected_subject"] == "Machine Learning"
    rolls = {s["roll_number"]: s for s in rd["students"]}
    assert "311" in rolls and "312" in rolls and "321" not in rolls
    assert rolls["311"]["email"] == "anvi.te@college.edu"

    # Clicking checkbox for Anvi marks +1 Present for Machine Learning
    mk = client.post("/api/manage/admin/attendance", headers={"Authorization": f"Bearer {tok_prof}"}, json={
        "student_id": rolls["311"]["id"], "roll_number": "311", "student_name": "Anvi Rao",
        "department": "AIDS", "year": "TE", "division": "A",
        "subject": "Machine Learning", "present_delta": 1, "total_delta": 1,
    })
    assert mk.status_code == 200 and mk.json()["present"] == 1

    # Verify Student Dashboard attendance immediately shows Machine Learning: 1/1
    ov = client.get("/api/manage/student/overview", headers={"Authorization": f"Bearer {tok_s1}"}).json()
    ml = next(x for x in ov["attendance"] if x["subject"] == "Machine Learning")
    assert ml["present"] == 1 and ml["total"] == 1

    adm_html = client.get("/admin.html").text
    assert all(k in adm_html for k in ("prDept", "prYear", "prDiv", "prSubj", "pres-chk"))


def test_hod_manage_subjects_between_teachers_and_hod():
    """HOD can add/view all department subjects and give/reassign any subject to Teachers or to the HOD herself."""
    tok_hod, _ = _signup_admin(name="Dr. Meera HOD", email="meera.hod@college.edu", emp="HOD990", dept="AIDS", designation="Head of Department")
    tok_t1, _ = _signup_admin(name="Prof. Kunal Verma", email="kunal.v@college.edu", emp="EMP991", dept="AIDS", designation="Teacher")
    hod_id = client.get("/api/manage/profile", headers={"Authorization": f"Bearer {tok_hod}"}).json()["id"]
    t1_id = client.get("/api/manage/profile", headers={"Authorization": f"Bearer {tok_t1}"}).json()["id"]

    # 1. Assign a new subject ("Deep Learning") to Prof. Kunal via manage-subject
    r_add = client.post(
        "/api/manage/hod/manage-subject",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={"subject": "Deep Learning", "staff_admin_id": t1_id, "department": "AIDS", "year": "TE", "division": "A"},
    )
    assert r_add.status_code == 201, r_add.text
    alloc_id = r_add.json()["alloc_id"]
    assert r_add.json()["subject"] == "Deep Learning" and r_add.json()["staff_admin_id"] == t1_id

    # Also allot a timetable period for Deep Learning with Prof. Kunal
    r_slot = client.post(
        "/api/manage/hod/allot-slot",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "department": "AIDS", "year": "TE", "division": "A",
            "day_of_week": "Monday", "time_slot": "09:00-10:00",
            "subject": "Deep Learning", "staff_admin_id": t1_id,
        },
    )
    assert r_slot.status_code == 201

    # Overview includes dept_subjects & subject_allocations with slot_count == 1
    ov = client.get("/api/manage/hod/overview?department=AIDS&year=TE&division=A", headers={"Authorization": f"Bearer {tok_hod}"}).json()
    assert "Deep Learning" in ov["dept_subjects"]
    dl_alloc = next(a for a in ov["subject_allocations"] if a["alloc_id"] == alloc_id)
    assert dl_alloc["staff_admin_id"] == t1_id and dl_alloc["slot_count"] == 1 and dl_alloc["is_hod"] is False

    # 2. Reassign ("Give") Deep Learning to HOD herself -> syncs existing timetable slot + unlocks Presenti for HOD
    r_self = client.post(
        "/api/manage/hod/manage-subject",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={
            "alloc_id": alloc_id, "subject": "Deep Learning",
            "staff_admin_id": hod_id, "department": "AIDS", "year": "TE", "division": "A",
        },
    )
    assert r_self.status_code == 201
    assert r_self.json()["staff_admin_id"] == hod_id and r_self.json()["synced_slots"] == 1

    ov2 = client.get("/api/manage/hod/overview?department=AIDS&year=TE&division=A", headers={"Authorization": f"Bearer {tok_hod}"}).json()
    dl_alloc2 = next(a for a in ov2["subject_allocations"] if a["alloc_id"] == alloc_id)
    assert dl_alloc2["staff_admin_id"] == hod_id and dl_alloc2["is_hod"] is True and dl_alloc2["slot_count"] == 1

    # HOD's personal schedule and Presenti faculty subjects now show Deep Learning
    hod_sched = client.get("/api/manage/admin/my-schedule", headers={"Authorization": f"Bearer {tok_hod}"}).json()
    assert any(s["subject"] == "Deep Learning" for s in hod_sched["slots"])
    hod_roster = client.get("/api/manage/admin/presenti-roster?department=AIDS&year=TE&division=A", headers={"Authorization": f"Bearer {tok_hod}"}).json()
    assert "Deep Learning" in hod_roster["faculty_subjects"]

    # 3. Assign another subject ("Ethics in AI") directly to HOD
    r_hod_subj = client.post(
        "/api/manage/hod/manage-subject",
        headers={"Authorization": f"Bearer {tok_hod}"},
        json={"subject": "Ethics in AI", "staff_admin_id": hod_id, "department": "AIDS", "year": "BE", "division": "A"},
    )
    assert r_hod_subj.status_code == 201 and r_hod_subj.json()["staff_admin_id"] == hod_id

    # 4. Verify hod.html wires the subject manager UI controls
    hod_html = client.get("/hod.html").text
    assert all(k in hod_html for k in ("hodSubjectMgrList", "hmSaveBtn", "hmGiveMeBtn", "alSubjectPick"))


def test_offline_mode_fallbacks(monkeypatch):
    """Offline mode bundles local vendor scripts, strips blocking font CDNs, and runs AI/TTS/image/search offline."""
    from types import SimpleNamespace
    from app import offline_ai, voice_studio

    for page in ("/login.html", "/student.html", "/admin.html", "/hod.html", "/lecture-studio.html", "/smartboard.html"):
        html_txt = client.get(page).text
        assert "fonts.googleapis.com" not in html_txt
        assert "cdnjs.cloudflare.com" not in html_txt
    assert client.get("/static/vendor/html2canvas.min.js").status_code == 200
    assert client.get("/static/vendor/jszip.min.js").status_code == 200

    # Simulate zero internet: no cloud keys, network errors on external services
    monkeypatch.setattr(voice_studio, "_client", lambda: (None, SimpleNamespace(gemini_model="m", gemini_fallback_models="")))
    monkeypatch.setattr(voice_studio, "_cloudflare_llm", lambda *a, **kw: (_ for _ in ()).throw(ConnectionError("offline")))
    monkeypatch.setattr(offline_ai, "_try_ollama", lambda *a, **kw: None)
    monkeypatch.setattr(voice_studio, "_get", lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(voice_studio, "_cloudflare", lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(voice_studio, "_pollinations", lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(voice_studio, "make_audio", lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(voice_studio, "gtts_fallback", lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))

    r_an = client.post("/analyze", json={"text": "Binary Search divides sorted arrays in half to find target elements quickly.", "language": "english"})
    assert r_an.status_code == 200, r_an.text
    an_d = r_an.json()
    assert an_d["title"] and len(an_d["key_points"]) >= 1 and set(an_d["images"].keys()) == {"cover", "key_points", "advantages", "disadvantages", "applications", "example"}

    r_ls = client.post("/lesson", json={"points": [[{"kind": "title", "text": "Binary Search"}, {"kind": "point", "text": "Splits sorted array"}]], "language": "english"})
    assert r_ls.status_code == 200 and len(r_ls.json()["slides"]) == 1

    r_sf = client.post("/smart_format", json={"speech": "Okay let's see today we learn Data Structures and Arrays", "subject": "DSA"})
    assert r_sf.status_code == 200 and not r_sf.json()["ignore"]

    r_img = client.get("/image?q=Binary+Search+Tree&p=Binary+tree+diagram&style=2d")
    assert r_img.status_code == 200 and str(r_img.json()["url"]).startswith("data:image/")

    r_srch = client.get("/smart_search?q=India+River+System&subject=Geography")
    assert r_srch.status_code == 200 and len(r_srch.json()["images"]) >= 5

    r_tts = client.post("/tts", json={"text": "Hello students from offline ClassMitra", "language": "english"})
    assert r_tts.status_code == 200 and r_tts.json()["audio_url"].endswith(".wav")






