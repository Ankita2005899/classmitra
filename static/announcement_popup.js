(function () {
  if (window.ClassMitraAnnouncements) return;

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtLeft(secs) {
    var s = Math.max(0, Math.floor(Number(secs) || 0));
    var m = Math.floor(s / 60);
    var r = s % 60;
    return String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0');
  }

  function audienceLabel(a) {
    var tr = String(a.target_role || 'student').toLowerCase();
    var yr = a.target_year && a.target_year !== 'ALL' ? a.target_year + ' ' : '';
    var dp = a.target_department && a.target_department !== 'ALL' ? a.target_department + ' ' : '';
    var dv = a.target_division && a.target_division !== 'ALL' ? 'Div ' + a.target_division + ' ' : '';
    if (tr === 'hod') return (dp ? dp + 'HOD' : 'All HODs');
    if (tr === 'teacher') return (dp + yr + 'Teachers').trim();
    if (tr === 'all') return ('Everyone · ' + dp + yr + dv).trim();
    return (dp + yr + dv + 'Students').trim();
  }

  function injectCss() {
    if (document.getElementById('cmAnnPopupCss')) return;
    var st = document.createElement('style');
    st.id = 'cmAnnPopupCss';
    st.textContent =
      '#cmAnnOverlay{position:fixed;inset:0;z-index:999;background:rgba(15,28,36,.72);backdrop-filter:blur(4px);display:flex;align-items:center;justify-content:center;padding:18px;font-family:"Inter",system-ui,-apple-system,sans-serif}' +
      '#cmAnnOverlay[hidden]{display:none!important}' +
      '.cm-ann-box{width:100%;max-width:680px;background:#fff;border:3px solid #e8a317;border-radius:20px;box-shadow:0 24px 64px rgba(12,24,32,.36);overflow:hidden;animation:cmPopIn .28s ease both}' +
      '@keyframes cmPopIn{from{opacity:0;transform:scale(.94) translateY(10px)}to{opacity:1;transform:none}}' +
      '.cm-ann-hd{background:linear-gradient(135deg,#163836,#1f4d4a);color:#fff;padding:16px 20px;display:flex;justify-content:space-between;align-items:flex-start;gap:12px}' +
      '.cm-ann-badges{display:flex;gap:7px;flex-wrap:wrap;align-items:center}' +
      '.cm-ann-pill{display:inline-flex;align-items:center;gap:4px;padding:3px 10px;border-radius:99px;font-size:12px;font-weight:700;background:rgba(255,255,255,.16);color:#fff}' +
      '.cm-ann-pill.hi{background:#e8a317;color:#1b1300}' +
      '.cm-ann-corner{display:flex;align-items:center;gap:8px;flex-shrink:0}' +
      '.cm-ann-counts{background:#ffffff;color:#14212b;border-radius:11px;padding:5px 11px;font-size:12px;font-weight:700;display:flex;gap:10px;align-items:center;box-shadow:0 2px 8px rgba(0,0,0,.18)}' +
      '.cm-ann-x{width:34px;height:34px;border-radius:10px;border:1.5px solid rgba(255,255,255,.35);background:rgba(255,255,255,.14);color:#fff;font-size:20px;font-weight:700;cursor:pointer;display:grid;place-items:center;line-height:1}' +
      '.cm-ann-x:hover{background:#c2412d;border-color:#c2412d}' +
      '.cm-ann-body{padding:20px 22px;background:#fff}' +
      '.cm-ann-meta{font-size:13px;color:#5b6b78;font-weight:600;margin-bottom:10px;display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}' +
      '.cm-ann-highlight{background:#fffaf0;border:2px solid #f2cf7e;border-radius:14px;padding:16px 18px}' +
      '.cm-ann-highlight h2{margin:0 0 8px;font-size:1.35rem;color:#163836;font-weight:800}' +
      '.cm-ann-highlight p{margin:0;font-size:1rem;line-height:1.55;color:#14212b;white-space:pre-wrap}' +
      '.cm-ann-claim-box{margin-top:14px;padding:12px 14px;border-radius:12px;background:#eef1f4;border:1.5px solid #d5dce2}' +
      '.cm-ann-claim-box textarea{width:100%;padding:9px 11px;border-radius:9px;border:1.5px solid #c5cfd8;font:inherit;font-size:14px;resize:vertical}' +
      '.cm-ann-ft{padding:14px 22px 18px;border-top:1px solid #d5dce2;background:#f8fafb;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}' +
      '.cm-ann-btns{display:flex;gap:10px;flex-wrap:wrap;margin-left:auto}' +
      '.cm-btn-acc{border:0;border-radius:10px;padding:10px 20px;font:inherit;font-weight:700;font-size:14px;background:#2f7d4f;color:#fff;cursor:pointer}' +
      '.cm-btn-acc:hover{background:#23613c}' +
      '.cm-btn-clm{border:1.5px solid #e8a317;border-radius:10px;padding:10px 20px;font:inherit;font-weight:700;font-size:14px;background:#fff8e6;color:#7a5200;cursor:pointer}' +
      '.cm-btn-clm:hover{background:#ffeec2}';
    document.head.appendChild(st);
  }

  function ensureModal() {
    injectCss();
    var el = document.getElementById('cmAnnOverlay');
    if (el) return el;
    el = document.createElement('div');
    el.id = 'cmAnnOverlay';
    el.hidden = true;
    el.innerHTML =
      '<div class="cm-ann-box" role="dialog" aria-modal="true" aria-label="Important Announcement">' +
      '  <div class="cm-ann-hd">' +
      '    <div>' +
      '      <div class="cm-ann-badges" id="cmAnnBadges"></div>' +
      '    </div>' +
      '    <div class="cm-ann-corner">' +
      '      <div class="cm-ann-counts" id="cmAnnCornerCounts"><span>✅ Accepted: <b>0</b></span><span>✋ Claimed: <b>0</b></span></div>' +
      '      <button type="button" class="cm-ann-x" id="cmAnnCloseX" title="Close" aria-label="Close announcement">&times;</button>' +
      '    </div>' +
      '  </div>' +
      '  <div class="cm-ann-body">' +
      '    <div class="cm-ann-meta" id="cmAnnMeta"></div>' +
      '    <div class="cm-ann-highlight">' +
      '      <h2 id="cmAnnTitle"></h2>' +
      '      <p id="cmAnnText"></p>' +
      '    </div>' +
      '    <div class="cm-ann-claim-box" id="cmAnnClaimBox" hidden>' +
      '      <label for="cmAnnClaimReason" style="display:block;font-weight:700;font-size:13px;margin-bottom:6px;color:#14212b">Reason to Claim this Announcement (sent directly to sender):</label>' +
      '      <textarea id="cmAnnClaimReason" rows="2" placeholder="Write clearly why you are claiming this request..."></textarea>' +
      '      <div style="margin-top:8px;display:flex;gap:8px;justify-content:flex-end">' +
      '        <button type="button" class="cm-btn-clm" id="cmAnnClaimSubmit">Send Claim Reason</button>' +
      '      </div>' +
      '    </div>' +
      '  </div>' +
      '  <div class="cm-ann-ft">' +
      '    <small id="cmAnnTimerTxt" style="color:#5b6b78;font-weight:600"></small>' +
      '    <div class="cm-ann-btns">' +
      '      <button type="button" class="cm-btn-clm" id="cmAnnClaimBtn">✋ Claim</button>' +
      '      <button type="button" class="cm-btn-acc" id="cmAnnAcceptBtn">✅ Accept</button>' +
      '    </div>' +
      '  </div>' +
      '</div>';
    document.body.appendChild(el);
    return el;
  }

  var state = {
    apiBase: '',
    getToken: function () { return localStorage.getItem('cm_token') || ''; },
    onUpdate: null,
    onToast: null,
    items: [],
    current: null,
    dismissedSession: {},
    timerId: null,
    pollId: null,
  };

  function updateCornerCounts(acc, clm) {
    var cc = document.getElementById('cmAnnCornerCounts');
    if (cc) cc.innerHTML = '<span>✅ Accepted: <b>' + (acc || 0) + '</b></span><span>✋ Claimed: <b>' + (clm || 0) + '</b></span>';
  }

  function showPopup(item) {
    if (!item || state.current && state.current.id === item.id) return;
    var ov = ensureModal();
    state.current = item;
    document.getElementById('cmAnnBadges').innerHTML =
      '<span class="cm-ann-pill hi">🔔 Highlighted Announcement</span>' +
      '<span class="cm-ann-pill">' + esc(item.category || 'Notice') + '</span>' +
      '<span class="cm-ann-pill">🎯 ' + esc(audienceLabel(item)) + '</span>';
    updateCornerCounts(item.accepted_count, item.claimed_count);
    var secLeft = item.expires_at ? Math.max(0, Math.floor((new Date(item.expires_at).getTime() - Date.now()) / 1000)) : (item.seconds_left || 300);
    document.getElementById('cmAnnMeta').innerHTML =
      '<span>Sent by <b>' + esc(item.author_name || 'Staff') + '</b> (' + esc(item.author_role || 'Staff') + ')</span>' +
      '<span>Auto-removes in <b>' + fmtLeft(secLeft) + '</b></span>';
    document.getElementById('cmAnnTitle').textContent = item.title || 'Announcement';
    document.getElementById('cmAnnText').textContent = item.body || '';
    document.getElementById('cmAnnTimerTxt').textContent = 'Visible for 5 minutes · Respond with Accept, Claim, or X (shown once).';
    var cb = document.getElementById('cmAnnClaimBox');
    var ci = document.getElementById('cmAnnClaimReason');
    if (cb) cb.hidden = true;
    if (ci) ci.value = '';
    ov.hidden = false;
  }

  function hidePopup() {
    var ov = document.getElementById('cmAnnOverlay');
    if (ov) ov.hidden = true;
    state.current = null;
  }

  async function sendRespond(action, reason) {
    var item = state.current;
    if (!item) return;
    state.dismissedSession[item.id] = true;
    item.already_responded = true;
    try {
      var r = await fetch(state.apiBase + '/api/manage/announcements/' + item.id + '/respond', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer ' + state.getToken(),
        },
        body: JSON.stringify({ action: action, claim_reason: reason || '' }),
      });
      if (r.ok) {
        var j = await r.json();
        item.accepted_count = j.accepted_count;
        item.claimed_count = j.claimed_count;
        item.closed_count = j.closed_count;
        item.my_action = action;
        updateCornerCounts(j.accepted_count, j.claimed_count);
        if (state.onToast && action !== 'close') {
          state.onToast(action === 'accept' ? 'Accepted! (Accepted: ' + j.accepted_count + ' · Claimed: ' + j.claimed_count + ')' : 'Claim reason sent to sender!');
        }
        if (state.onUpdate) state.onUpdate(activeItems());
      } else {
        var err = await r.json().catch(function () { return {}; });
        if (state.onToast) state.onToast(err.detail || 'Could not save response.');
        if (action === 'claim') return;
      }
    } catch (e) {}
    if (action === 'close') {
      hidePopup();
      nextPopup();
    } else {
      setTimeout(function () {
        hidePopup();
        nextPopup();
      }, 450);
    }
  }

  function activeItems() {
    var now = Date.now();
    return (state.items || []).filter(function (it) {
      if (it.is_expired) return false;
      if (it.expires_at && new Date(it.expires_at).getTime() <= now) {
        it.is_expired = true;
        return false;
      }
      return true;
    });
  }

  function nextPopup() {
    if (state.current) return;
    var act = activeItems();
    var target = act.find(function (it) {
      return it.matches_my_inbox && !it.already_responded && !state.dismissedSession[it.id];
    });
    if (target) showPopup(target);
  }

  function feed(items) {
    state.items = Array.isArray(items) ? items.slice() : [];
    nextPopup();
    if (state.onUpdate) state.onUpdate(activeItems());
  }

  async function refresh() {
    var tok = state.getToken();
    if (!tok) return;
    try {
      var r = await fetch(state.apiBase + '/api/manage/announcements?mode=inbox', {
        headers: { Authorization: 'Bearer ' + tok },
      });
      if (!r.ok) return;
      var list = await r.json();
      feed(list);
    } catch (e) {}
  }

  function bindEvents() {
    if (document.body.dataset.cmAnnBound) return;
    document.body.dataset.cmAnnBound = '1';
    document.addEventListener('click', function (e) {
      if (!e.target) return;
      if (e.target.id === 'cmAnnCloseX') {
        sendRespond('close', '');
      } else if (e.target.id === 'cmAnnAcceptBtn') {
        sendRespond('accept', '');
      } else if (e.target.id === 'cmAnnClaimBtn') {
        var box = document.getElementById('cmAnnClaimBox');
        var inp = document.getElementById('cmAnnClaimReason');
        if (box) box.hidden = false;
        if (inp) inp.focus();
      } else if (e.target.id === 'cmAnnClaimSubmit') {
        var reason = (document.getElementById('cmAnnClaimReason') || {}).value || '';
        if (!reason.trim()) {
          if (state.onToast) state.onToast('Please enter your reason before claiming.');
          return;
        }
        sendRespond('claim', reason.trim());
      }
    });
  }

  function init(opts) {
    opts = opts || {};
    state.apiBase = opts.apiBase || '';
    if (opts.getToken) state.getToken = opts.getToken;
    state.onUpdate = opts.onUpdate || null;
    state.onToast = opts.onToast || null;
    bindEvents();
    refresh();
    if (!state.focusBound) {
      state.focusBound = true;
      window.addEventListener('focus', refresh);
      document.addEventListener('visibilitychange', function () {
        if (!document.hidden) refresh();
      });
    }
    clearInterval(state.pollId);
    state.pollId = setInterval(refresh, 5000);
    clearInterval(state.timerId);
    state.timerId = setInterval(function () {
      var now = Date.now();
      if (state.current && state.current.expires_at) {
        var left = Math.max(0, Math.floor((new Date(state.current.expires_at).getTime() - now) / 1000));
        var meta = document.getElementById('cmAnnMeta');
        if (meta) {
          meta.innerHTML =
            '<span>Sent by <b>' + esc(state.current.author_name || 'Staff') + '</b> (' + esc(state.current.author_role || 'Staff') + ')</span>' +
            '<span>Auto-removes in <b>' + fmtLeft(left) + '</b></span>';
        }
        if (left <= 0) {
          hidePopup();
          if (state.onUpdate) state.onUpdate(activeItems());
          nextPopup();
          return;
        }
      }
      var before = (state.items || []).filter(function (x) { return !x.is_expired; }).length;
      var act = activeItems();
      if (act.length !== before && state.onUpdate) state.onUpdate(act);
    }, 1000);
  }

  window.ClassMitraAnnouncements = {
    init: init,
    feed: feed,
    refresh: refresh,
    audienceLabel: audienceLabel,
    fmtLeft: fmtLeft,
  };
})();
