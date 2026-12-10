/* Shared ClassMitra 3-Mode Theme Controller: Cool | Medium (Classic) | Hot */
(() => {
  const THEMES = {
    cool: {
      label: "Cool",
      paper: "#eaf1f8",
      card: "#ffffff",
      ink: "#0f1e36",
      muted: "#4b617d",
      line: "#cbd8e6",
      board: "#123458",
      deep: "#0b223b",
      chalk: "#eef6ff",
      mark: "#0284c7",
      markInk: "#ffffff",
      ok: "#16805a",
      alert: "#c23b3b",
    },
    medium: {
      label: "Medium",
      paper: "#eef1f4",
      card: "#ffffff",
      ink: "#14212b",
      muted: "#5b6b78",
      line: "#d5dce2",
      board: "#1f4d4a",
      deep: "#163836",
      chalk: "#f2efe4",
      mark: "#e8a317",
      markInk: "#2a1d00",
      ok: "#2f7d4f",
      alert: "#c2412d",
    },
    hot: {
      label: "Hot",
      paper: "#fbf3ec",
      card: "#ffffff",
      ink: "#261518",
      muted: "#6f5358",
      line: "#e8d5ca",
      board: "#6e2230",
      deep: "#4c1520",
      chalk: "#fff5ec",
      mark: "#d95d24",
      markInk: "#ffffff",
      ok: "#2f7d4f",
      alert: "#b91c1c",
    },
  };

  function getTheme() {
    const t = localStorage.getItem("cm_theme") || "medium";
    return THEMES[t] ? t : "medium";
  }

  function applyTheme(name) {
    const key = THEMES[name] ? name : "medium";
    const t = THEMES[key];
    localStorage.setItem("cm_theme", key);
    document.documentElement.setAttribute("data-theme", key);
    const r = document.documentElement.style;
    r.setProperty("--paper", t.paper);
    r.setProperty("--card", t.card);
    r.setProperty("--ink", t.ink);
    r.setProperty("--muted", t.muted);
    r.setProperty("--line", t.line);
    r.setProperty("--board", t.board);
    r.setProperty("--deep", t.deep);
    r.setProperty("--chalk", t.chalk);
    r.setProperty("--mark", t.mark);
    r.setProperty("--mark-ink", t.markInk);
    r.setProperty("--ok", t.ok);
    r.setProperty("--alert", t.alert);
    // Keep studio/smartboard aliases synchronized
    r.setProperty("--bg", t.paper);
    r.setProperty("--panel", t.card);
    r.setProperty("--text", t.ink);
    r.setProperty("--orange", t.mark);
    r.setProperty("--tv", t.board);

    document.querySelectorAll(".cm-theme-sw button").forEach((btn) => {
      const on = btn.dataset.cmTheme === key;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", String(on));
    });
  }

  function mountStyle() {
    if (document.getElementById("cmThemeCss")) return;
    const st = document.createElement("style");
    st.id = "cmThemeCss";
    st.textContent = `
      .cm-theme-sw{display:inline-flex;align-items:center;gap:2px;background:var(--paper);border:1.5px solid var(--line);border-radius:999px;padding:3px;font-family:"IBM Plex Sans","Segoe UI",sans-serif}
      .cm-theme-sw button{border:0;background:transparent;color:var(--muted);padding:4px 10px;border-radius:999px;font:600 12px/1.2 inherit;cursor:pointer;transition:.15s;white-space:nowrap}
      .cm-theme-sw button:hover{color:var(--ink)}
      .cm-theme-sw button.on{background:var(--board);color:#fff}
    `;
    document.head.appendChild(st);
  }

  function mountSwitcher() {
    mountStyle();
    if (document.querySelector(".cm-theme-sw")) return;
    const wrap = document.createElement("div");
    wrap.className = "cm-theme-sw";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", "Theme color mode");
    [
      ["cool", "❄️ Cool"],
      ["medium", "🌿 Medium"],
      ["hot", "🔥 Hot"],
    ].forEach(([k, label]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.dataset.cmTheme = k;
      b.textContent = label;
      b.onclick = () => applyTheme(k);
      wrap.appendChild(b);
    });

    const target =
      document.querySelector("header.top .out") ||
      document.querySelector("header.sb-header .sb-actions") ||
      document.querySelector(".studio-top .next-top-btn") ||
      document.querySelector("main.right .card");

    if (target && target.classList.contains("out")) {
      target.parentNode.insertBefore(wrap, target);
    } else if (target && target.classList.contains("sb-actions")) {
      target.prepend(wrap);
    } else if (target && target.classList.contains("next-top-btn")) {
      const box = document.createElement("div");
      box.style.cssText = "display:flex;align-items:center;gap:10px;flex-wrap:wrap";
      target.parentNode.insertBefore(box, target);
      box.appendChild(wrap);
      box.appendChild(target);
    } else if (target) {
      wrap.style.marginBottom = "12px";
      target.prepend(wrap);
    }
    applyTheme(getTheme());
  }

  applyTheme(getTheme());
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountSwitcher);
  } else {
    mountSwitcher();
  }
  window.CMTheme = { applyTheme, getTheme };
})();
