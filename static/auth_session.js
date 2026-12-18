(function () {
  if (window.ClassMitraSession) return;

  function parseJson(s) {
    try {
      return JSON.parse(s || 'null');
    } catch (_) {
      return null;
    }
  }

  function apiBase() {
    if (location.protocol === 'file:') return 'http://127.0.0.1:8000';
    if (location.hostname.endsWith('github.io')) return 'https://classmitra.onrender.com';
    return '';
  }

  function bucketForPayload(j) {
    if (!j) return 'student';
    if (j.role === 'student') return 'student';
    var d = String(j.designation || '').toLowerCase();
    if (j.redirect === 'hod.html' || d.indexOf('hod') >= 0 || d.indexOf('head of department') >= 0) return 'hod';
    return 'teacher';
  }

  function saveLogin(j) {
    if (!j || !j.token) return;
    var bucket = bucketForPayload(j);
    var userObj = {
      role: j.role,
      name: j.name || '',
      designation: j.designation || '',
      redirect: j.redirect || '',
    };
    var rec = { token: j.token, user: userObj, bucket: bucket };
    var raw = JSON.stringify(rec);
    try {
      localStorage.setItem('cm_auth_' + bucket, raw);
      sessionStorage.setItem('cm_tab_auth_' + bucket, raw);
      if (bucket === 'hod' || bucket === 'teacher') {
        sessionStorage.setItem('cm_tab_auth_admin', raw);
      }
      localStorage.setItem('cm_token', j.token);
      localStorage.setItem('cm_user', JSON.stringify(userObj));
    } catch (_) {}
  }

  function readStore(storage, key) {
    try {
      var obj = parseJson(storage.getItem(key));
      if (obj && obj.token && obj.user) return obj;
    } catch (_) {}
    return null;
  }

  function matchesExpected(rec, pageRole) {
    if (!rec || !rec.token || !rec.user) return false;
    if (pageRole === 'student') return rec.user.role === 'student';
    return rec.user.role === 'admin';
  }

  function getSession(pageRole) {
    var role = pageRole || 'student';
    var tabKeys =
      role === 'student'
        ? ['cm_tab_auth_student']
        : role === 'hod'
        ? ['cm_tab_auth_hod', 'cm_tab_auth_admin']
        : ['cm_tab_auth_teacher', 'cm_tab_auth_admin', 'cm_tab_auth_hod'];
    for (var i = 0; i < tabKeys.length; i++) {
      var tRec = readStore(sessionStorage, tabKeys[i]);
      if (matchesExpected(tRec, role)) return tRec;
    }

    var lsKeys =
      role === 'student'
        ? ['cm_auth_student']
        : role === 'hod'
        ? ['cm_auth_hod', 'cm_auth_teacher']
        : ['cm_auth_teacher', 'cm_auth_hod'];
    for (var k = 0; k < lsKeys.length; k++) {
      var lRec = readStore(localStorage, lsKeys[k]);
      if (matchesExpected(lRec, role)) {
        try {
          sessionStorage.setItem('cm_tab_auth_' + (role === 'student' ? 'student' : role === 'hod' ? 'hod' : 'admin'), JSON.stringify(lRec));
        } catch (_) {}
        return lRec;
      }
    }

    try {
      var legacyTok = localStorage.getItem('cm_token') || '';
      var legacyUser = parseJson(localStorage.getItem('cm_user'));
      var leg = { token: legacyTok, user: legacyUser };
      if (matchesExpected(leg, role)) {
        try {
          var b = bucketForPayload(legacyUser);
          var raw = JSON.stringify({ token: legacyTok, user: legacyUser, bucket: b });
          localStorage.setItem('cm_auth_' + b, raw);
          sessionStorage.setItem('cm_tab_auth_' + (role === 'student' ? 'student' : role === 'hod' ? 'hod' : 'admin'), raw);
        } catch (_) {}
        return leg;
      }
    } catch (_) {}

    return null;
  }

  function getToken(pageRole) {
    var s = getSession(pageRole);
    return (s && s.token) || '';
  }

  function getUser(pageRole) {
    var s = getSession(pageRole);
    return (s && s.user) || null;
  }

  function logout(pageRole) {
    var role = pageRole || 'student';
    var curTok = getToken(role);
    var keysToClear =
      role === 'student'
        ? ['cm_tab_auth_student']
        : role === 'hod'
        ? ['cm_tab_auth_hod', 'cm_tab_auth_admin']
        : ['cm_tab_auth_teacher', 'cm_tab_auth_admin', 'cm_tab_auth_hod'];
    keysToClear.forEach(function (k) {
      try { sessionStorage.removeItem(k); } catch (_) {}
    });
    var lsKeys =
      role === 'student'
        ? ['cm_auth_student']
        : role === 'hod'
        ? ['cm_auth_hod']
        : ['cm_auth_teacher', 'cm_auth_hod'];
    lsKeys.forEach(function (k) {
      try {
        var r = readStore(localStorage, k);
        if (!curTok || (r && r.token === curTok)) localStorage.removeItem(k);
      } catch (_) {}
    });
    try {
      if (!curTok || localStorage.getItem('cm_token') === curTok) {
        localStorage.removeItem('cm_token');
        localStorage.removeItem('cm_user');
      }
    } catch (_) {}
  }

  function guardPage(pageRole) {
    var s = getSession(pageRole);
    if (!s || !s.token || !s.user) {
      location.replace('login.html');
      return null;
    }
    // Verify silently without bouncing on transient errors or page refresh
    try {
      fetch(apiBase() + '/api/auth/me', {
        headers: { Authorization: 'Bearer ' + s.token },
      })
        .then(function (r) {
          if (r.status === 401) {
            if (typeof window.toast === 'function') {
              window.toast('Your session expired or was logged out. Please log in again to make changes.');
            }
          }
        })
        .catch(function () {});
    } catch (_) {}
    return s;
  }

  window.ClassMitraSession = {
    saveLogin: saveLogin,
    getSession: getSession,
    getToken: getToken,
    getUser: getUser,
    logout: logout,
    guardPage: guardPage,
  };
})();
