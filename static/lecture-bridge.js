/* Shared Admin Auth, Filename Formatting, Lecture Storage & Student Publishing Bridge */
(() => {
  const qs = new URLSearchParams(location.search);
  const token = () => localStorage.getItem("cm_token") || "";
  const user = () => {
    try { return JSON.parse(localStorage.getItem("cm_user") || "null"); } catch (_) { return null; }
  };

  function requireAdmin() {
    const u = user(), t = token();
    if (!u || !t || u.role !== "admin") {
      location.replace("login.html");
      return false;
    }
    return true;
  }
  requireAdmin();

  function safeSlug(title, fallback = "ClassMitra-Lecture") {
    const clean = String(title || "").trim()
      .replace(/[^\w\s-]/g, " ")
      .replace(/\s+/g, "-")
      .replace(/-+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 64);
    return clean || fallback;
  }

  function makeFilename(title, suffix, fallback = "ClassMitra-Lecture") {
    return `${safeSlug(title, fallback)}${suffix}`;
  }

  function getContext(defaults = {}) {
    const dEl = document.getElementById("ctxDept");
    const yEl = document.getElementById("ctxYear");
    const vEl = document.getElementById("ctxDiv");
    const sEl = document.getElementById("ctxSubject");
    return {
      department: (dEl && dEl.value) || qs.get("dept") || defaults.department || "ALL",
      year: (yEl && yEl.value) || qs.get("year") || defaults.year || "ALL",
      division: (vEl && vEl.value) || qs.get("div") || defaults.division || "ALL",
      subject: (sEl && sEl.value.trim()) || qs.get("subject") || defaults.subject || "General",
    };
  }

  function initContextBar() {
    const dept = (qs.get("dept") || "ALL").toUpperCase();
    const year = (qs.get("year") || "ALL").toUpperCase();
    const div = (qs.get("div") || "ALL").toUpperCase();
    const subj = qs.get("subject") || "";

    const dEl = document.getElementById("ctxDept");
    const yEl = document.getElementById("ctxYear");
    const vEl = document.getElementById("ctxDiv");
    const sEl = document.getElementById("ctxSubject");
    if (dEl) dEl.value = dept;
    if (yEl) yEl.value = year;
    if (vEl) vEl.value = div;
    if (sEl && subj) sEl.value = subj;

    const back = document.getElementById("adminBackLink");
    if (back) {
      back.href = (dept !== "ALL" && year !== "ALL" && div !== "ALL")
        ? `admin.html#/${dept}/${year}/${div}`
        : "admin.html#/";
    }
    const nextBoard = document.getElementById("nextBoardLink");
    if (nextBoard) {
      const syncLink = () => {
        const c = getContext();
        const p = new URLSearchParams({ dept: c.department, year: c.year, div: c.division, subject: c.subject });
        nextBoard.href = `smartboard.html?${p.toString()}`;
      };
      syncLink();
      [dEl, yEl, vEl, sEl].forEach((el) => el && el.addEventListener("change", syncLink));
    }
    const backStudio = document.getElementById("backStudioLink");
    if (backStudio) {
      const c = getContext();
      const p = new URLSearchParams({ dept: c.department, year: c.year, div: c.division, subject: c.subject });
      backStudio.href = `lecture-studio.html?${p.toString()}`;
    }
    const scopeBadge = document.getElementById("ctxScopeBadge");
    if (scopeBadge) {
      scopeBadge.textContent = (dept === "ALL")
        ? "All Students"
        : `${dept} · ${year} · Div ${div}`;
    }
  }

  async function uploadAsset({ blob, filename, assetKind, title, subject, department, year, division, publish = false, lectureId = null }) {
    const t = token();
    if (!t || !blob) return null;
    const fd = new FormData();
    fd.append("file", blob, filename);
    fd.append("title", title || filename);
    fd.append("subject", subject || "General");
    fd.append("department", department || "ALL");
    fd.append("year", year || "ALL");
    fd.append("division", division || "ALL");
    fd.append("asset_kind", assetKind || "pptx");
    fd.append("publish", publish ? "true" : "false");
    if (lectureId) fd.append("lecture_id", String(lectureId));

    const r = await fetch("/api/lectures/assets/upload", {
      method: "POST",
      headers: { Authorization: `Bearer ${t}` },
      body: fd,
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || d.error || "Could not save file to storage");
    return d;
  }

  async function publishLecture(payload) {
    const t = token();
    if (!t) throw new Error("Please log in as an admin.");
    const r = await fetch("/api/lectures/publish", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${t}` },
      body: JSON.stringify(payload),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || d.error || "Publish failed");
    return d;
  }

  window.LectureBridge = {
    initContextBar,
    getContext,
    makeFilename,
    safeSlug,
    uploadAsset,
    publishLecture,
    token,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initContextBar);
  } else {
    initContextBar();
  }
})();
