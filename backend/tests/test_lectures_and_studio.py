import io
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _signup_admin(email="prof@demo.edu", emp="EMP100", college="Demo College"):
    r = client.post("/api/auth/signup/admin", json={
        "name": "Prof Teacher",
        "employee_id": emp,
        "college": college,
        "designation": "Professor",
        "departments": "COMP",
        "email": email,
        "password": "Password123!",
    })
    assert r.status_code == 201, r.text
    return r.json()["token"]


def _signup_student(email="stu@demo.edu", roll="101", college="Demo College", dept="COMP", div="A"):
    r = client.post("/api/auth/signup/student", json={
        "name": "Asha Student",
        "college": college,
        "department": dept,
        "division": div,
        "roll_number": roll,
        "email": email,
        "password": "Password123!",
    })
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_merged_pages_and_static_assets_served():
    for path in (
        "/admin.html",
        "/student.html",
        "/lecture-studio.html",
        "/smartboard.html",
        "/static/lecture-bridge.js",
        "/static/studio.js",
        "/static/teacher.js",
        "/static/explain.js",
        "/static/smartboard.js",
    ):
        r = client.get(path)
        assert r.status_code == 200, f"{path} failed with {r.status_code}"


def test_admin_storage_publish_and_student_lecture_access():
    a_tok = _signup_admin("prof.lec@demo.edu", "EMP201")
    s_comp_a = _signup_student("stu.compa@demo.edu", "201", dept="COMP", div="A")
    s_comp_b = _signup_student("stu.compb@demo.edu", "202", dept="COMP", div="B")

    # 1. Admin uploads a PPTX download (draft initially, not yet published)
    r_up = client.post(
        "/api/lectures/assets/upload",
        headers={"Authorization": f"Bearer {a_tok}"},
        data={
            "title": "Binary Search",
            "subject": "DSA",
            "department": "COMP",
            "year": "FE",
            "division": "A",
            "asset_kind": "pptx",
            "publish": "false",
        },
        files={"file": ("Binary-Search-Slides.pptx", io.BytesIO(b"PK-fake-pptx-content"), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )
    assert r_up.status_code == 201, r_up.text
    pptx = r_up.json()
    assert pptx["name"] == "Binary-Search-Slides.pptx"
    assert pptx["is_published"] is False

    # Draft is in Admin Storage, NOT yet visible to Student
    r_adm = client.get("/api/lectures/admin/storage", headers={"Authorization": f"Bearer {a_tok}"})
    assert r_adm.status_code == 200
    assert any(a["id"] == pptx["id"] for a in r_adm.json()["assets"])

    r_stu_before = client.get("/api/lectures/student", headers={"Authorization": f"Bearer {s_comp_a}"})
    assert r_stu_before.status_code == 200
    assert not any(a["id"] == pptx["id"] for a in r_stu_before.json()["assets"])
    assert client.get(f"/api/lectures/assets/{pptx['id']}/download?token={s_comp_a}").status_code == 403

    # 2. Admin uploads recorded Teacher Video and publishes full Lecture to COMP / FE / A
    r_vid = client.post(
        "/api/lectures/assets/upload",
        headers={"Authorization": f"Bearer {a_tok}"},
        data={
            "title": "Binary Search",
            "subject": "DSA",
            "department": "COMP",
            "year": "FE",
            "division": "A",
            "asset_kind": "video",
            "publish": "false",
        },
        files={"file": ("Binary-Search-Lecture-Video.webm", io.BytesIO(b"\x1a\x45\xdf\xa3fakewebm"), "video/webm")},
    )
    assert r_vid.status_code == 201
    vid = r_vid.json()

    r_pub = client.post(
        "/api/lectures/publish",
        headers={"Authorization": f"Bearer {a_tok}"},
        json={
            "title": "Binary Search",
            "subject": "DSA",
            "department": "COMP",
            "year": "FE",
            "division": "A",
            "source_kind": "studio_ppt",
            "summary": "Divide and conquer search on sorted arrays.",
            "slides": [{"slide": 1, "items": ["Binary Search", "O(log n)"]}],
            "pptx_asset_id": pptx["id"],
            "video_asset_id": vid["id"],
            "publish": True,
        },
    )
    assert r_pub.status_code == 201, r_pub.text
    lec = r_pub.json()
    assert lec["is_published"] is True
    assert lec["pptx"]["name"] == "Binary-Search-Slides.pptx"
    assert lec["video"]["name"] == "Binary-Search-Lecture-Video.webm"

    # 3. Student in COMP A now sees the published lecture, video stream, and downloads with proper filenames
    r_stu_after = client.get("/api/lectures/student", headers={"Authorization": f"Bearer {s_comp_a}"})
    assert r_stu_after.status_code == 200
    data = r_stu_after.json()
    assert any(l["id"] == lec["id"] for l in data["lectures"])
    assert any(a["name"] == "Binary-Search-Slides.pptx" for a in data["assets"])
    assert any(a["name"] == "Binary-Search-Lecture-Video.webm" for a in data["assets"])

    r_dl = client.get(f"/api/lectures/assets/{pptx['id']}/download?token={s_comp_a}")
    assert r_dl.status_code == 200
    assert "Binary-Search-Slides.pptx" in r_dl.headers.get("content-disposition", "")
    assert r_dl.content == b"PK-fake-pptx-content"

    r_stream = client.get(f"/api/lectures/assets/{vid['id']}/stream?token={s_comp_a}")
    assert r_stream.status_code == 200

    # Student in Div B does not see Div A-scoped lecture
    r_stu_b = client.get("/api/lectures/student", headers={"Authorization": f"Bearer {s_comp_b}"})
    assert not any(l["id"] == lec["id"] for l in r_stu_b.json()["lectures"])


def test_student_cannot_publish_or_access_admin_storage():
    s_tok = _signup_student("stu.guard@demo.edu", "301")
    assert client.get("/api/lectures/admin/storage", headers={"Authorization": f"Bearer {s_tok}"}).status_code == 401
    assert client.post(
        "/api/lectures/publish",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={"title": "Unauthorized"},
    ).status_code == 401


def test_run_code_python_endpoint():
    r = client.post("/run_code", json={"language": "python", "code": "print(2 + 3)", "stdin": ""})
    assert r.status_code == 200
    assert r.json()["stdout"].strip() == "5"


def test_smart_search_math_table_charts():
    r = client.get("/smart_search?q=2+table+chart&subject=Mathematics")
    assert r.status_code == 200
    d = r.json()
    assert d["wiki_title"] == "Table of 2"
    assert len(d["images"]) >= 4
    titles = " ".join(x["title"] for x in d["images"])
    assert "Table of 2" in titles
    assert "Tabler" not in titles and "Victory" not in titles

