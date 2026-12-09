<div align="center">

# 🎓 ClassMitra

**AI-Powered College Management, Interactive Lecture Studio (PPT & AI Teacher Video) & Smart TV Board**

<p>
  <img src="https://img.shields.io/badge/Backend-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/AI-Gemini%20%2B%20FLUX-FF7A1A?style=for-the-badge" alt="Gemini AI + FLUX" />
  <img src="https://img.shields.io/badge/Database-MySQL%20%2F%20SQLite-1F4D4A?style=for-the-badge" alt="Database" />
  <img src="https://img.shields.io/badge/Voice-Edge%20TTS-43D97B?style=for-the-badge" alt="Edge TTS" />
</p>

An end-to-end classroom platform combining **College/School Administration**, **AI Lecture Creation & Video Publishing**, a **Smart TV Teaching Board**, and a **Student Lecture Dashboard & Storage**.

</div>

---

## ✨ Output Previews

### 1. Role-Based Login & Admin Dashboard
Admins manage **Departments → Years → Divisions**, post announcements, upload timetables, create AI Lectures & Smart Board sessions, and manage **Admin Lecture Storage** (Publish / Unpublish / Play / Download / Delete).

<table>
  <tr>
    <td width="50%" align="center">
      <b>Role-Based Portal (Student & Admin)</b><br><br>
      <img src="docs/screenshots/01-login.png" alt="ClassMitra Login Page" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Admin Dashboard & Lecture Storage</b><br><br>
      <img src="docs/screenshots/02-admin-dashboard.png" alt="Admin Dashboard and Storage" width="100%" />
    </td>
  </tr>
</table>

---

### 2. AI Lecture Studio (PPT Slides, Human Teacher Video & Best Explanation)
Turn any topic, notes, PDF, DOCX, or PPTX into structured **6-slide decks with custom AI visuals**, record a **lip-synced Human Teacher lesson video** with laser pointer, interactive MCQ quizzes, **Best Explanation** synced corner animations, and publish directly to the Student Dashboard.

<table>
  <tr>
    <td width="50%" align="center">
      <b>Slide Designer, PowerPoint (.pptx) &amp; Storage Sync</b><br><br>
      <img src="docs/screenshots/03-lecture-studio.png" alt="ClassMitra Lecture Studio Slides" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>AI Human Teacher, Pointer &amp; Best Explanation</b><br><br>
      <img src="docs/screenshots/03b-teacher-video.png" alt="AI Human Teacher Video Player" width="100%" />
    </td>
  </tr>
</table>

---

### 3. Interactive Smart TV Board & Student Lecture Dashboard
- **Admin Smart TV Board**: Live voice-to-notes formatting (Topic, Title, Colored Sub-points, Formulas, Definitions), adjustable **Color-Box Thickness Slider**, **Circle Area (Lasso) & Brush Eraser**, subject-aware **Visual Storage & Search** (`>=5` relevant maps/diagrams + Delete option), and **Smart Code Studio** (`Python`, `Java`, `C++`, `C`, `JS` + Touchscreen Keypad + Pencil OCR + Compiler).
- **Student Dashboard**: Students receive published **Lecture Videos**, **Interactive Slides**, and **Downloadable Files** (`PPTX`, `WebM/MP4`, `SmartBoard ZIP`) directly in their **Lectures & Study Hub**.

<table>
  <tr>
    <td width="50%" align="center">
      <b>Admin Smart TV Board (Voice + Visual Storage)</b><br><br>
      <img src="docs/screenshots/04-smartboard.png" alt="ClassMitra Smart TV Board" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Student Dashboard (Published Lectures &amp; Storage)</b><br><br>
      <img src="docs/screenshots/05-student-dashboard.png" alt="Student Lecture Dashboard" width="100%" />
    </td>
  </tr>
</table>

---

## 🧩 Core Modules & Workflow

| Role | Module | Capabilities |
| :--- | :--- | :--- |
| **Admin** | **Admin Dashboard** (`admin.html`) | Manage departments (`COMP`, `IT`, `AIDS`, `ENTC`, `MECH`, `CIVIL`, `ELEC`), attendance, notes, timetable, student messages, and **Lecture Storage**. |
| **Admin** | **Lecture Studio** (`lecture-studio.html`) | Generate AI slides + FLUX visuals from text/PDF/PPTX/DOCX, export `.pptx` & `.zip`, record AI Teacher `.webm` video with **Best Explanation**, and **Publish to Student Dashboard**. |
| **Admin** | **Smart TV Board** (`smartboard.html`) | Speak notes live onto structured slides, draw with thickness slider pencils, circle-lasso erase, search 5+ visual maps/diagrams, write/run code via touchscreen keypad, and publish `.zip` + notes. |
| **Student** | **Student Dashboard** (`student.html`) | View attendance, send live feedback to teacher, read announcements/timetables, watch published **Lecture Videos**, view slide outlines, and download `.pptx` / `.zip` / `.webm` from **Student Storage**. |

---

## 📁 Project Structure

```text
classmitra/
├── admin.html                  # Admin management portal + Lecture Storage
├── student.html                # Student dashboard + Lectures & Study Hub
├── lecture-studio.html         # Admin PPT & AI Human Teacher Video Studio
├── smartboard.html             # Admin Interactive Smart TV Board & Code Studio
├── login.html                  # Student / Admin authentication
├── static/                     # Studio, Teacher, Best Explanation, Smart Board & Bridge JS/CSS
├── css/, js/                   # Core dashboard styling and Firebase helpers
├── docs/screenshots/           # Output UI screenshots for documentation
└── backend/
    ├── app/
    │   ├── main.py             # FastAPI entrypoint, static mounts & routes
    │   ├── db.py               # SQLAlchemy models (Student, Admin, LessonFile, LectureAsset, PublishedLecture)
    │   ├── auth.py             # JWT + PBKDF2 + Firebase social login
    │   ├── lectures.py         # Admin/Student storage, publishing & media streaming APIs
    │   ├── voice_studio.py     # Gemini AI, FLUX images, Edge-TTS, PPTX builder, Smart Board & Code Runner
    │   ├── files.py            # Division file upload, AI explanation & MP4 video export
    │   └── video.py            # Offline MP4 lesson video renderer
    └── tests/                  # Automated pytest suite (28 tests)
```

---

## 🚀 Quick Start

```powershell
# 1. Open backend folder & activate virtual environment
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Configure environment variables
Copy-Item .env.example .env
# Set GEMINI_API_KEY, CF_ACCOUNT_ID, CF_API_TOKEN (and optional DATABASE_URL) in backend/.env

# 3. Run the unified ClassMitra server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000** in your browser (API docs at `http://127.0.0.1:8000/docs`).

Run tests:

```powershell
cd backend
pytest -v
```
