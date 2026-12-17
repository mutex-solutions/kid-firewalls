/* Family Console companion — synthetic lab.
 * Vanilla JS, no external code, no network beyond the lab endpoints on this
 * origin. All server-provided text is rendered with textContent only.
 *
 * State: GET /api/manage every 5 s (a superset of the /api/family rich
 * state). If a server exposes no /api/manage, the console falls back to
 * GET /api/family and disables the manage-only sections.
 *
 * Writes:
 *   manage routes (return the rich manage state, applied directly):
 *     POST /api/profile/create, /api/profile/rename, /api/schedule,
 *     /api/exception, /api/exception/cancel, /api/request/decide
 *   legacy routes (return the OLD shape — the console always refreshes
 *   GET /api/manage afterwards instead of trusting the reply):
 *     POST /api/invite, /api/revoke, /api/assign, /api/profile/publish,
 *     /api/profile/restore
 * Race safety: every write carries the latest known global `version`
 * (expectedVersion); polls that started before a completed write are
 * discarded; dirty drafts (policy + schedule) are never clobbered by
 * polling; malformed replies are ignored and never replace the last
 * validated state.
 */
(function () {
  'use strict';

  var POLL_MS = 5000;          // state poll interval
  var TICK_MS = 1000;          // contact/invite/exception ticker
  var TIMEOUT_MS = 8000;       // per-request cap, matching the lab contract
  var SERVICES = ['facebook', 'instagram', 'youtube', 'zalo', 'tiktok'];
  var RULES = ['allow', 'limit', 'block'];
  var SCHED_SERVICES = ['facebook', 'youtube', 'instagram', 'zalo', 'tiktok', 'all'];
  var WINDOW_KINDS = ['study', 'bedtime', 'weekend', 'holiday'];
  var SCHEMA = 'kidfw.lab/1';
  var STALE_WINDOW_MS = 30000; // "no recent contact" beyond this
  var SKEW_TOLERANCE_MS = 5000; // tolerate small clock skew for future ACKs
  var CONFIRM_WINDOW_MS = 6000;
  var BUILTIN_PROFILES = ['home', 'study', 'weekend'];
  var MAX_PROFILES = 12;
  var MAX_WINDOWS = 32;
  var MAX_HOLIDAYS = 60;
  var MINUTES_MIN = 1;
  var MINUTES_MAX = 120;
  var NAME_RE = /^[A-Za-z0-9 _-]{1,32}$/;
  var TIME_RE = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;
  var DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  var DAY_NAMES = { 1: 'Mon', 2: 'Tue', 3: 'Wed', 4: 'Thu', 5: 'Fri', 6: 'Sat', 7: 'Sun' };
  var SECTIONS = ['overview', 'devices', 'profiles', 'schedules', 'exceptions', 'requests', 'audit'];
  var WRITE_ROLES = ['assign', 'restore', 'revoke', 'exception-submit',
    'exception-cancel', 'request-approve', 'request-deny', 'profile-create-submit',
    'profile-rename-submit'];

  function $(id) { return document.getElementById(id); }

  var el = {};
  var current = null;          // last validated rich state (core shape)
  var r8 = emptyR8();          // manage extras (schedules, effective, exceptions, requests, audit)
  var manageMode = 'unknown';  // 'manage' | 'family' | 'unknown'
  var activeProfileId = null;  // selected profile tab
  var activeSection = 'overview';
  var drafts = {};             // profileId -> { base: policy, draft: draftObject }
  var schedDrafts = {};        // profileId -> { base, windows, holidays, dirty }
  var scheduleProfileId = null;
  var formBase = null;         // policy the live form was built from
  var formDirty = false;
  var renamePrefillPid = null;
  var busy = false;            // a write is in flight
  var writeSeq = 0;            // increments on each completed write (poll guard)
  var pollTimer = null;
  var tickTimer = null;
  var inviteTimer = null;
  var inviteDeadline = 0;
  var restoreArm = null;
  var connected10 = false;
  var revokeArm = null;        // { label, timer }
  var exceptionCancelArm = null; // { id, button, timer }
  var contactRows = [];        // { label, device, dot, main, sub }
  var exceptionRows = [];      // { id, deadlineMs, remainingEl }
  var tabButtons = [];         // { id, button, countEl }
  var rosterSig = null;        // signature of the last rendered roster
  var historySig = null;       // signature of the last rendered history
  var effectiveSig = null;
  var scheduleRowSig = null;
  var exceptionSig = null;
  var requestSig = null;
  var auditSig = null;

  function emptyR8() {
    return {
      available: false, timezone: '', now: '', serverMs: NaN, pollClientMs: 0,
      schedules: {}, effective: {}, exceptions: [], requests: [], audit: []
    };
  }

  /* ── HTTP ─────────────────────────────────────────────────── */

  function request(method, path, body) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, TIMEOUT_MS);
    var headers = {};
    var init = { method: method, headers: headers, signal: controller.signal, cache: 'no-store' };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    if (method !== 'GET') headers['X-Kidfw-Lab'] = '1';
    return fetch(path, init).then(function (res) {
      return res.json().catch(function () { return null; }).then(function (data) {
        if (!res.ok) {
          var reason = (data && typeof data.error === 'string') ? data.error : ('Request failed (' + res.status + ')');
          return { ok: false, status: res.status, error: reason };
        }
        return { ok: true, status: res.status, data: data };
      });
    }, function () {
      return { ok: false, status: 0, error: 'Cannot reach the lab server on this origin.' };
    }).then(function (result) {
      clearTimeout(timer);
      return result;
    }, function (err) {
      clearTimeout(timer);
      var message = (err && err.name === 'AbortError') ? 'Request timed out after 8 s.' : 'Network error while contacting the lab server.';
      return { ok: false, status: 0, error: message };
    });
  }

  /* ── Connection status ────────────────────────────────────── */

  function setConn(state, text) {
    el.connDot.className = 'conn-dot ' + state;
    el.connStatus.textContent = text;
    connected10 = state === 'ok';
    if (!connected10) renderExperience();
  }

  /* ── Validation of the rich state (core) ─────────────────── */

  function policyLooksValid(p) {
    return !!p && typeof p === 'object' && p.schema === SCHEMA &&
      typeof p.revision === 'number' &&
      typeof p.startHour === 'number' && typeof p.endHour === 'number' &&
      typeof p.downtimeEnabled === 'boolean' &&
      !!p.services && typeof p.services === 'object';
  }

  function profileLooksValid(p) {
    return !!p && typeof p.id === 'string' && typeof p.name === 'string' &&
      policyLooksValid(p.policy) && Array.isArray(p.history) &&
      p.history.every(function (h) {
        return !!h && typeof h.revision === 'number' && typeof h.action === 'string' &&
          policyLooksValid(h.policy);
      });
  }

  function deviceLooksValid(d) {
    return !!d && typeof d.label === 'string' && typeof d.platform === 'string' &&
      typeof d.profileId === 'string' &&
      typeof d.targetRevision === 'number' && typeof d.lastRevision === 'number' &&
      (d.status === 'synced' || d.status === 'pending' || d.status === 'revoked') &&
      (d.lastSyncAt === null || typeof d.lastSyncAt === 'string');
  }

  function stateLooksValid(data) {
    return !!data && typeof data.version === 'number' && data.version >= 1 &&
      Array.isArray(data.profiles) && data.profiles.length > 0 &&
      data.profiles.every(profileLooksValid) &&
      Array.isArray(data.devices) && data.devices.every(deviceLooksValid) &&
      typeof data.persistent === 'boolean';
  }

  /* ── Validation of the /api/manage extras ────────────────── */

  function windowLooksValid(w) {
    return !!w && typeof w === 'object' &&
      WINDOW_KINDS.indexOf(w.kind) >= 0 &&
      Array.isArray(w.days) && w.days.length > 0 &&
      w.days.every(function (d) { return typeof d === 'number' && d >= 1 && d <= 7 && d === Math.floor(d); }) &&
      uniqueOf(w.days) &&
      typeof w.start === 'string' && TIME_RE.test(w.start) &&
      typeof w.end === 'string' && TIME_RE.test(w.end) && w.start !== w.end &&
      SCHED_SERVICES.indexOf(w.service) >= 0 &&
      RULES.indexOf(w.rule) >= 0;
  }

  function dateLooksReal(s) {
    if (typeof s !== 'string' || !DATE_RE.test(s)) return false;
    var parts = s.split('-');
    var y = +parts[0], m = +parts[1], d = +parts[2];
    var dt = new Date(Date.UTC(y, m - 1, d));
    return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
  }

  function exceptionLooksValid(e) {
    return !!e && typeof e === 'object' &&
      typeof e.id === 'string' && typeof e.label === 'string' &&
      SERVICES.indexOf(e.service) >= 0 &&
      typeof e.expiresAt === 'string' && !isNaN(parseIso(e.expiresAt)) &&
      (e.source === 'admin' || e.source === 'request');
  }

  function requestLooksValid(q) {
    return !!q && typeof q === 'object' &&
      typeof q.id === 'string' && typeof q.label === 'string' &&
      SERVICES.indexOf(q.service) >= 0 &&
      typeof q.minutes === 'number' && q.minutes >= MINUTES_MIN && q.minutes <= MINUTES_MAX &&
      (q.status === 'pending' || q.status === 'approved' || q.status === 'denied' || q.status === 'cancelled') &&
      typeof q.createdAt === 'string' &&
      (q.decidedAt === null || typeof q.decidedAt === 'string');
  }

  function auditLooksValid(a) {
    return !!a && typeof a === 'object' &&
      typeof a.id === 'string' && typeof a.at === 'string' && typeof a.action === 'string' &&
      (a.label === null || typeof a.label === 'string') &&
      (a.profileId === null || typeof a.profileId === 'string') &&
      typeof a.detail === 'string';
  }

  function uniqueOf(arr) {
    var seen = {};
    for (var i = 0; i < arr.length; i++) {
      if (seen[arr[i]]) return false;
      seen[arr[i]] = true;
    }
    return true;
  }

  // Returns {timezone, now, schedules, effective, exceptions, requests, audit}
  // or null when any manage field is present with the wrong shape.
  function validateManageExtras(data) {
    if (!data || typeof data !== 'object') return null;
    if (data.timezone !== undefined && typeof data.timezone !== 'string') return null;
    if (data.now !== undefined && typeof data.now !== 'string') return null;

    var schedules = {};
    if (data.schedules !== undefined) {
      if (!data.schedules || typeof data.schedules !== 'object' || Array.isArray(data.schedules)) return null;
      var keys = Object.keys(data.schedules);
      for (var k = 0; k < keys.length; k++) {
        var sv = data.schedules[keys[k]];
        if (!sv || typeof sv !== 'object' || Array.isArray(sv)) return null;
        if (!Array.isArray(sv.windows) || !Array.isArray(sv.holidays)) return null;
        if (!sv.windows.every(windowLooksValid)) return null;
        if (!sv.holidays.every(dateLooksReal)) return null;
        if (!uniqueOf(sv.holidays)) return null;
        schedules[keys[k]] = {
          windows: sv.windows.map(function (w) {
            return { kind: w.kind, days: w.days.slice(), start: w.start, end: w.end, service: w.service, rule: w.rule };
          }),
          holidays: sv.holidays.slice()
        };
      }
    }

    var effective = {};
    if (data.effective !== undefined) {
      if (!data.effective || typeof data.effective !== 'object' || Array.isArray(data.effective)) return null;
      var ekeys = Object.keys(data.effective);
      for (var i = 0; i < ekeys.length; i++) {
        if (!policyLooksValid(data.effective[ekeys[i]])) return null;
        effective[ekeys[i]] = data.effective[ekeys[i]];
      }
    }

    var exceptions = [];
    if (data.exceptions !== undefined) {
      if (!Array.isArray(data.exceptions) || !data.exceptions.every(exceptionLooksValid)) return null;
      exceptions = data.exceptions;
    }

    var requests = [];
    if (data.requests !== undefined) {
      if (!Array.isArray(data.requests) || !data.requests.every(requestLooksValid)) return null;
      requests = data.requests;
    }

    var audit = [];
    if (data.audit !== undefined) {
      if (!Array.isArray(data.audit) || !data.audit.every(auditLooksValid)) return null;
      audit = data.audit;
    }

    return {
      available: true,
      timezone: typeof data.timezone === 'string' ? data.timezone : '',
      now: typeof data.now === 'string' ? data.now : '',
      schedules: schedules,
      effective: effective,
      exceptions: exceptions,
      requests: requests,
      audit: audit
    };
  }

  function findProfile(pid) {
    if (!current) return null;
    for (var i = 0; i < current.profiles.length; i++) {
      if (current.profiles[i].id === pid) return current.profiles[i];
    }
    return null;
  }

  function findDevice(label) {
    if (!current) return null;
    for (var i = 0; i < current.devices.length; i++) {
      if (current.devices[i].label === label) return current.devices[i];
    }
    return null;
  }

  function profileName(pid) {
    var p = findProfile(pid);
    return p ? p.name : pid;
  }

  function isCustomProfile(p) {
    return !!p && BUILTIN_PROFILES.indexOf(p.id) < 0;
  }

  function countDevicesFor(pid) {
    if (!current) return 0;
    var n = 0;
    current.devices.forEach(function (d) {
      if (d.profileId === pid && d.status !== 'revoked') n++;
    });
    return n;
  }

  function activeDevices() {
    if (!current) return [];
    return current.devices.filter(function (d) { return d.status !== 'revoked'; });
  }

  function devicesText(n) {
    return n + (n === 1 ? ' device' : ' devices');
  }

  /* ── Time formatting ──────────────────────────────────────── */

  function fmtClock(ms) {
    try { return new Date(ms).toLocaleTimeString(); } catch (e) { return '—'; }
  }

  function fmtStamp(ms) {
    try {
      return new Date(ms).toLocaleString(undefined, {
        month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit'
      });
    } catch (e) { return '—'; }
  }

  function fmtTz(ms, tz, withDate) {
    if (isNaN(ms)) return '—';
    var opts = { hour: '2-digit', minute: '2-digit', hour12: false };
    if (withDate) { opts.year = 'numeric'; opts.month = 'short'; opts.day = 'numeric'; }
    if (tz) opts.timeZone = tz;
    try { return new Date(ms).toLocaleString('en-GB', opts); }
    catch (e) { return fmtStamp(ms); }
  }

  function fmtDayStamp(ms) {
    try {
      return new Date(ms).toLocaleString(undefined, {
        month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
      });
    } catch (e) { return '—'; }
  }

  function parseIso(value) {
    if (typeof value !== 'string') return NaN;
    var ms = Date.parse(value);
    return isNaN(ms) ? NaN : ms;
  }

  function serviceName(s) {
    if (s === 'all') return 'All services';
    if (typeof s !== 'string' || !s) return '—';
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  /* ── Status card / persistence badge / overview ───────────── */

  function renderStatusCard() {
    el.globalVersion.textContent = 'v' + current.version;
    el.globalVersionPill.textContent = 'v' + current.version;
    var on = !!current.persistent;
    el.persistenceBadge.textContent = on ? 'Private persistence on' : 'Ephemeral session';
    el.persistenceBadge.className = 'pill ' + (on ? 'synced' : 'neutral');
    el.persistenceBadge.title = on
      ? 'Synthetic state is saved to a private SQLite database on this lab machine. No real data, no telemetry.'
      : 'Nothing is saved — all synthetic state is lost when the server stops.';
    el.cardPersistence.textContent = on
      ? 'Synthetic state is saved to a private SQLite database on this lab machine (no real data, no telemetry).'
      : 'Ephemeral — all synthetic state is lost when the server stops.';
    var parts = current.profiles.map(function (p) {
      return p.name + ' r' + p.policy.revision;
    });
    el.cardProfiles.textContent = parts.join(' · ');

    var paired = 0, revoked = 0;
    current.devices.forEach(function (d) { if (d.status === 'revoked') revoked++; else paired++; });
    el.cardDevices.textContent = paired === 0
      ? 'No paired devices yet'
      : devicesText(paired) + ' paired' + (revoked ? ' · ' + revoked + ' revoked' : '');

    var pending = r8.requests.filter(function (q) { return q.status === 'pending'; }).length;
    el.cardRequests.textContent = r8.available
      ? (pending === 0 ? 'None' : pending + ' pending')
      : 'Unavailable on this server';

    el.cardExceptions.textContent = r8.available
      ? (r8.exceptions.length === 0 ? 'None' : r8.exceptions.length + ' active')
      : 'Unavailable on this server';

    var winCount = 0, profCount = 0;
    Object.keys(r8.schedules).forEach(function (pid) {
      var n = (r8.schedules[pid].windows || []).length;
      if (n > 0) { winCount += n; profCount++; }
    });
    el.cardSchedules.textContent = r8.available
      ? (winCount === 0 ? 'None — base policy only' : winCount + ' window' + (winCount === 1 ? '' : 's') + ' across ' + profCount + ' profile' + (profCount === 1 ? '' : 's'))
      : 'Unavailable on this server';

    el.cardTimezone.textContent = r8.available && r8.timezone ? r8.timezone : '—';
    el.effectiveTz.textContent = r8.available && r8.timezone ? r8.timezone : 'Asia/Ho_Chi_Minh';
    el.scheduleTz.textContent = r8.available && r8.timezone ? r8.timezone : 'Asia/Ho_Chi_Minh';
    updateServerClock();
  }

  function updateServerClock() {
    if (r8.available && !isNaN(r8.serverMs)) {
      var live = r8.serverMs + (Date.now() - r8.pollClientMs);
      el.cardServerTime.textContent = fmtTz(live, r8.timezone, true);
    } else {
      el.cardServerTime.textContent = r8.available ? '—' : 'Unavailable on this server';
    }
  }

  function renderNavBadges() {
    var pending = r8.available ? r8.requests.filter(function (q) { return q.status === 'pending'; }).length : 0;
    el.navBadgeRequests.textContent = String(pending);
    el.navBadgeRequests.hidden = pending === 0;
    el.navBadgeExceptions.textContent = String(r8.available ? r8.exceptions.length : 0);
    el.navBadgeExceptions.hidden = !r8.available || r8.exceptions.length === 0;
  }

  /* ── Section navigation ───────────────────────────────────── */

  function activateSection(id) {
    if (SECTIONS.indexOf(id) < 0) id = 'overview';
    if (id !== 'profiles' && restoreArm) disarmRestore();
    activeSection = id;
    SECTIONS.forEach(function (sid) {
      var tab = $('navtab-' + sid);
      var panel = $('section-' + sid);
      if (!tab || !panel) return;
      var sel = sid === id;
      tab.setAttribute('aria-selected', sel ? 'true' : 'false');
      tab.tabIndex = sel ? 0 : -1;
      panel.hidden = !sel;
    });
    try { history.replaceState(null, '', '#' + id); } catch (e) { /* non-fatal */ }
  }

  function onNavClick(ev) {
    var btn = ev.target.closest ? ev.target.closest('.navtab') : null;
    if (!btn) return;
    var sid = btn.getAttribute('data-section');
    if (sid) activateSection(sid);
  }

  function onNavKeydown(ev) {
    var keys = { ArrowLeft: 1, ArrowRight: 1, Home: 1, End: 1 };
    if (!keys[ev.key]) return;
    var idx = SECTIONS.indexOf(activeSection);
    if (idx < 0) idx = 0;
    var next = idx;
    if (ev.key === 'ArrowRight') next = (idx + 1) % SECTIONS.length;
    else if (ev.key === 'ArrowLeft') next = (idx - 1 + SECTIONS.length) % SECTIONS.length;
    else if (ev.key === 'Home') next = 0;
    else if (ev.key === 'End') next = SECTIONS.length - 1;
    ev.preventDefault();
    activateSection(SECTIONS[next]);
    var btn = $('navtab-' + SECTIONS[next]);
    if (btn) btn.focus();
  }

  /* ── State application ────────────────────────────────────── */

  function applyState(data, isManage) {
    if (!stateLooksValid(data)) {
      setConn('bad', 'Malformed state ignored — keeping last known values.');
      return false;
    }
    var extras = isManage ? validateManageExtras(data) : null;
    if (isManage && !extras) {
      setConn('bad', 'Malformed /api/manage fields ignored — keeping last known values.');
      return false;
    }
    current = data;
    r8 = extras || emptyR8();
    if (r8.available) {
      r8.serverMs = parseIso(r8.now);
      r8.pollClientMs = Date.now();
    }
    manageMode = isManage ? 'manage' : 'family';
    setConn('ok', isManage
      ? 'Live · polling every ' + (POLL_MS / 1000) + ' s'
      : 'Live · legacy fallback (/api/family)');
    el.manageMissing.hidden = isManage;
    renderAll();
    return true;
  }

  function renderAll() {
    renderStatusCard();
    renderNavBadges();
    renderTabs();
    renderProfileMgmt();
    renderRoster();
    renderEffective();
    renderProfilePanel(false);
    renderSchedule();
    renderExceptions();
    renderRequests();
    renderAudit();
    updateWriteControls();
    renderExperience();
  }

  function pollState() {
    var seq = writeSeq;
    request('GET', '/api/manage').then(function (res) {
      if (seq < writeSeq) return; // a write completed meanwhile; next poll is fresh
      if (res.ok) {
        applyState(res.data, true);
      } else if (res.status === 404) {
        // Server without /api/manage: fall back to the legacy rich state.
        request('GET', '/api/family').then(function (res2) {
          if (writeSeq !== seq) return;
          if (res2.ok) {
            applyState(res2.data, false);
          } else {
            setConn('bad', 'Poll failed: ' + res2.error + (current ? ' — showing last known state.' : ''));
          }
        });
      } else {
        setConn('bad', 'Poll failed: ' + res.error + (current ? ' — showing last known state.' : ''));
      }
    });
  }

  function refreshOnce() { pollState(); }

  // Refresh after a LEGACY write (the reply is the old shape and is never
  // applied directly); the callback runs once the fresh manage state is in.
  function refreshThen(cb) {
    request('GET', '/api/manage').then(function (res) {
      if (res.ok) {
        applyState(res.data, true);
      } else if (res.status === 404) {
        request('GET', '/api/family').then(function (res2) {
          if (res2.ok) applyState(res2.data, false);
        });
      }
      if (cb) cb();
    }, function () {
      if (cb) cb();
    });
  }

  /* ── Writes ───────────────────────────────────────────────── */

  function performWrite(path, body, handlers) {
    if (busy) return;
    busy = true;
    updateWriteControls();
    request('POST', path, body).then(function (res) {
      busy = false;
      if (res.ok) {
        writeSeq++;
        if (handlers.rich) {
          // Manage route: the reply is the full manage state — apply it directly.
          if (handlers.beforeApply) handlers.beforeApply(res);
          var ok = applyState(res.data, true);
          if (!ok) refreshOnce();
          if (handlers.onSuccess) handlers.onSuccess(res, ok);
        } else {
          // Legacy route: reply is the old shape; refresh via /api/manage.
          refreshThen(function () {
            if (handlers.onSuccess) handlers.onSuccess(res, !!current);
          });
        }
      } else if (isStaleError(res)) {
        if (handlers.onConflict) handlers.onConflict(res);
        else showResult(el.publishError, 'Rejected: ' + res.error);
        refreshOnce();
      } else {
        if (handlers.onError) handlers.onError(res);
        else showResult(el.publishError, 'Request failed: ' + res.error);
      }
      updateWriteControls();
    });
  }

  function updateWriteControls() {
    for (var i = 0; i < WRITE_ROLES.length; i++) {
      var nodes = document.querySelectorAll('[data-role="' + WRITE_ROLES[i] + '"]');
      for (var j = 0; j < nodes.length; j++) {
        nodes[j].disabled = busy || nodes[j].getAttribute('data-blocked') === '1';
      }
    }
    updateDraftUi();
    updateScheduleChrome();
  }

  /* ── Roster ───────────────────────────────────────────────── */

  function slug(label) {
    return String(label).toLowerCase().replace(/[^a-z0-9]+/g, '-');
  }

  function renderRoster() {
    var sig = JSON.stringify(current.devices) + '|' + JSON.stringify(current.profiles.map(function (p) { return [p.id, p.name]; }));
    if (sig === rosterSig) return; // nothing changed; keep open dropdowns and armed buttons
    rosterSig = sig;
    el.rosterBody.textContent = '';
    contactRows = [];
    var list = Array.isArray(current.devices) ? current.devices : [];
    el.rosterEmpty.hidden = list.length > 0;
    var activeCount = 0, revokedCount = 0;
    list.forEach(function (d) {
      if (d.status === 'revoked') revokedCount++; else activeCount++;
    });
    el.rosterCount.textContent = activeCount + ' paired' + (revokedCount ? ' · ' + revokedCount + ' revoked' : '');

    list.forEach(function (d) {
      var tr = document.createElement('tr');
      tr.setAttribute('data-label', d.label);
      tr.setAttribute('data-testid', 'roster-row');

      var tdLabel = document.createElement('td');
      var strong = document.createElement('strong');
      strong.textContent = d.label;
      tdLabel.appendChild(strong);

      var tdPlatform = document.createElement('td');
      tdPlatform.textContent = (d.platform === 'ios') ? 'iOS' : (d.platform === 'android' ? 'Android' : '—');

      var tdProfile = document.createElement('td');
      if (d.status === 'revoked') {
        var none = document.createElement('span');
        none.className = 'fine';
        none.textContent = '—';
        none.title = 'Revoked devices are not assigned. Re-pairing resets the device to Home.';
        tdProfile.appendChild(none);
      } else {
        var sel = document.createElement('select');
        sel.className = 'cell-select';
        sel.setAttribute('data-role', 'assign');
        sel.setAttribute('data-testid', 'assign-' + slug(d.label));
        sel.setAttribute('data-label', d.label);
        sel.setAttribute('aria-label', 'Profile assignment for ' + d.label);
        current.profiles.forEach(function (p) {
          var opt = document.createElement('option');
          opt.value = p.id;
          opt.textContent = p.name;
          if (p.id === d.profileId) opt.selected = true;
          sel.appendChild(opt);
        });
        if (!findProfile(d.profileId)) sel.value = '';
        sel.addEventListener('change', function () { onAssignChange(sel); });
        tdProfile.appendChild(sel);
      }

      var tdTarget = document.createElement('td');
      var targetStrong = document.createElement('strong');
      targetStrong.textContent = 'r' + d.targetRevision;
      targetStrong.setAttribute('data-testid', 'roster-target');
      var targetSub = document.createElement('small');
      targetSub.className = 'cell-sub';
      targetSub.textContent = d.lastRevision > 0 ? ('ACKed r' + d.lastRevision) : 'no ACK yet';
      tdTarget.appendChild(targetStrong);
      tdTarget.appendChild(targetSub);

      var tdAck = document.createElement('td');
      var ackCell = document.createElement('div');
      ackCell.className = 'ack-cell';
      var dot = document.createElement('span');
      dot.className = 'ack-dot off';
      dot.setAttribute('aria-hidden', 'true');
      var ackText = document.createElement('div');
      var ackMain = document.createElement('span');
      ackMain.className = 'ack-main';
      var ackSub = document.createElement('span');
      ackSub.className = 'ack-sub';
      ackText.appendChild(ackMain);
      ackText.appendChild(ackSub);
      ackCell.appendChild(dot);
      ackCell.appendChild(ackText);
      tdAck.appendChild(ackCell);

      var tdStatus = document.createElement('td');
      var status = (d.status === 'synced' || d.status === 'pending' || d.status === 'revoked') ? d.status : 'pending';
      var pill = document.createElement('span');
      pill.className = 'pill ' + status;
      pill.setAttribute('data-testid', 'roster-status');
      pill.textContent = status;
      tdStatus.appendChild(pill);

      var tdAction = document.createElement('td');
      if (d.status !== 'revoked') {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'danger small';
        btn.textContent = 'Revoke';
        btn.setAttribute('data-role', 'revoke');
        btn.setAttribute('data-label', d.label);
        btn.setAttribute('data-testid', 'revoke-' + slug(d.label));
        if (revokeArm && revokeArm.label === d.label) setRevokeArmed(btn, true);
        btn.addEventListener('click', function () { onRevoke(btn, d.label); });
        tdAction.appendChild(btn);
      }

      tr.appendChild(tdLabel);
      tr.appendChild(tdPlatform);
      tr.appendChild(tdProfile);
      tr.appendChild(tdTarget);
      tr.appendChild(tdAck);
      tr.appendChild(tdStatus);
      tr.appendChild(tdAction);
      el.rosterBody.appendChild(tr);

      var row = { label: d.label, device: d, dot: dot, main: ackMain, sub: ackSub };
      contactRows.push(row);
      updateContactRow(row);
    });
  }

  function updateContactRow(row) {
    var d = row.device;
    if (d.status === 'revoked') {
      row.dot.className = 'ack-dot off';
      row.main.textContent = 'Pairing revoked';
      row.sub.textContent = 'Stays listed until paired anew.';
      return;
    }
    var ms = parseIso(d.lastSyncAt);
    var now = Date.now();
    var recent = !isNaN(ms) && (now - ms) <= STALE_WINDOW_MS && (now - ms) >= -SKEW_TOLERANCE_MS;
    if (recent) {
      row.dot.className = 'ack-dot ok';
      row.main.textContent = 'Last ACK ' + fmtClock(ms);
      row.sub.textContent = 'recent contact (within 30 s)';
    } else {
      row.dot.className = 'ack-dot off';
      row.main.textContent = 'No recent contact';
      row.sub.textContent = isNaN(ms) ? 'never acknowledged' : ('last ACK ' + fmtStamp(ms));
    }
  }

  function onAssignChange(sel) {
    var label = sel.getAttribute('data-label');
    var dev = findDevice(label);
    if (!current || !dev) { revertAssign(sel, label); return; }
    var newPid = sel.value;
    if (newPid === dev.profileId || !newPid) { revertAssign(sel, label); return; }
    if (busy) { revertAssign(sel, label); return; }
    hideError();
    hideSuccess();
    performWrite('/api/assign', {
      label: label,
      profileId: newPid,
      expectedVersion: current.version
    }, {
      onSuccess: function () {
        var moved = findDevice(label);
        showResult(el.deviceSuccess, 'Moved ' + label + ' to ' + profileName(newPid) +
          ' at global version v' + (current ? current.version : '?') + '. Its target is now r' +
          (moved ? moved.targetRevision : '?') +
          '; it stays pending until it acknowledges.');
      },
      onConflict: function (res) {
        revertAssign(sel, label);
        showResult(el.deviceError, 'Assignment rejected: ' + res.error);
      },
      onError: function (res) {
        revertAssign(sel, label);
        showResult(el.deviceError, 'Assignment failed: ' + res.error);
      }
    });
  }

  function revertAssign(sel, label) {
    var dev = findDevice(label);
    if (dev && findProfile(dev.profileId)) sel.value = dev.profileId;
  }

  function setRevokeArmed(btn, armed) {
    btn.textContent = armed ? 'Confirm revoke' : 'Revoke';
    btn.setAttribute('aria-pressed', armed ? 'true' : 'false');
  }

  function resetRevokeButton(label) {
    var btn = el.rosterBody.querySelector('[data-role="revoke"][data-label="' + label + '"]');
    if (btn) setRevokeArmed(btn, false);
  }

  function onRevoke(btn, label) {
    if (busy) return;
    if (!revokeArm || revokeArm.label !== label) {
      if (revokeArm) {
        clearTimeout(revokeArm.timer);
        resetRevokeButton(revokeArm.label);
      }
      revokeArm = {
        label: label,
        timer: setTimeout(function () {
          if (revokeArm && revokeArm.label === label) {
            resetRevokeButton(label);
            revokeArm = null;
          }
        }, CONFIRM_WINDOW_MS)
      };
      setRevokeArmed(btn, true);
      return;
    }
    clearTimeout(revokeArm.timer);
    revokeArm = null;
    hideError();
    hideSuccess();
    performWrite('/api/revoke', { label: label }, {
      onSuccess: function () {
        showResult(el.deviceSuccess, 'Revoked “' + label + '”. Its pairing is invalid; it stays listed until paired anew.');
      },
      onConflict: function (res) {
        showResult(el.deviceError, 'Revoke rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.deviceError, 'Revoke failed: ' + res.error);
      }
    });
  }

  /* ── Effective policy per device ──────────────────────────── */

  function fillDeviceSelect(sel, labels, ariaLabel) {
    var prev = sel.value;
    sel.textContent = '';
    labels.forEach(function (label) {
      var opt = document.createElement('option');
      opt.value = label;
      opt.textContent = label;
      if (label === prev) opt.selected = true;
      sel.appendChild(opt);
    });
    if (prev && labels.indexOf(prev) >= 0) sel.value = prev;
    else if (labels.length) sel.value = labels[0];
  }

  function renderEffective() {
    var labels = activeDevices().map(function (d) { return d.label; });
    fillDeviceSelect(el.effectiveDevice, labels);
    el.effectiveEmpty.hidden = labels.length > 0;
    el.effectiveBody.hidden = labels.length === 0;
    el.effectiveManageNote.hidden = r8.available || labels.length === 0;
    if (!labels.length) { effectiveSig = null; return; }

    var label = el.effectiveDevice.value || labels[0];
    var snap = r8.available ? r8.effective[label] : null;
    var dev = findDevice(label);
    var excs = r8.available ? r8.exceptions.filter(function (e) { return e.label === label; }) : [];
    var sig = JSON.stringify([label, snap || null, excs, r8.available]);
    if (sig === effectiveSig) return;
    effectiveSig = sig;

    if (!snap) {
      el.effectiveRevision.textContent = 'r—';
      el.effectiveDowntime.textContent = r8.available
        ? 'No snapshot yet for this device.'
        : 'Unavailable on this server.';
      el.effectiveServices.textContent = '—';
      el.effectiveNotes.textContent = r8.available ? '—' : '—';
      el.effectiveJson.textContent = '{}';
      return;
    }

    el.effectiveRevision.textContent = 'r' + snap.revision;
    var wrap = snap.endHour < snap.startHour ? ' (ends next day)' : '';
    el.effectiveDowntime.textContent = snap.startHour + ':00 → ' + snap.endHour + ':00' + wrap +
      (snap.downtimeEnabled ? ' · enabled' : ' · disabled' +
        (dev && findProfile(dev.profileId) ? ' (a schedule window or exception is active for ' + profileName(dev.profileId) + ')' : ''));
    el.effectiveServices.textContent = SERVICES.map(function (s) {
      return serviceName(s) + ': ' + (snap.services && snap.services[s] ? snap.services[s] : '—');
    }).join(' · ');
    if (excs.length) {
      el.effectiveNotes.textContent = excs.map(function (e) {
        return 'Temporary allow: ' + serviceName(e.service) + ' until ' + fmtTz(parseIso(e.expiresAt), r8.timezone, true);
      }).join(' · ');
    } else {
      el.effectiveNotes.textContent = 'No temporary exceptions — base policy (plus any matching schedule window) applies.';
    }
    el.effectiveJson.textContent = JSON.stringify(snap, null, 2);
  }

  /* ── Profile tabs ─────────────────────────────────────────── */

  function tabDomId(pid) {
    return 'tab-' + String(pid).replace(/[^a-zA-Z0-9_-]/g, '');
  }

  function buildTabs() {
    el.profileTabs.textContent = '';
    tabButtons = [];
    current.profiles.forEach(function (p) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tab';
      btn.id = tabDomId(p.id);
      btn.setAttribute('role', 'tab');
      btn.setAttribute('data-profile', p.id);
      btn.setAttribute('data-testid', 'profile-tab-' + p.id);
      btn.setAttribute('aria-selected', 'false');
      btn.tabIndex = -1;
      var name = document.createElement('span');
      name.className = 'tab-name';
      name.textContent = p.name;
      var count = document.createElement('span');
      count.className = 'tab-count';
      count.textContent = '';
      btn.appendChild(name);
      btn.appendChild(count);
      btn.addEventListener('click', function () { activateProfile(p.id); });
      el.profileTabs.appendChild(btn);
      tabButtons.push({ id: p.id, button: btn, countEl: count });
    });
  }

  function renderTabs() {
    var ids = current.profiles.map(function (p) { return p.id; });
    var same = tabButtons.length === ids.length && tabButtons.every(function (t, i) { return t.id === ids[i]; });
    if (!same) buildTabs();
    if (!activeProfileId || !findProfile(activeProfileId)) {
      activeProfileId = current.profiles[0].id;
    }
    current.profiles.forEach(function (p, i) {
      var t = tabButtons[i];
      var n = countDevicesFor(p.id);
      t.countEl.textContent = devicesText(n);
      var selected = p.id === activeProfileId;
      t.button.setAttribute('aria-selected', selected ? 'true' : 'false');
      t.button.tabIndex = selected ? 0 : -1;
    });
    el.profilePanel.setAttribute('aria-labelledby', tabDomId(activeProfileId));
  }

  function onTabKeydown(ev) {
    if (!current) return;
    var keys = { ArrowLeft: 1, ArrowRight: 1, Home: 1, End: 1 };
    if (!keys[ev.key]) return;
    var ids = current.profiles.map(function (p) { return p.id; });
    var idx = ids.indexOf(activeProfileId);
    if (idx < 0) idx = 0;
    var next = idx;
    if (ev.key === 'ArrowRight') next = (idx + 1) % ids.length;
    else if (ev.key === 'ArrowLeft') next = (idx - 1 + ids.length) % ids.length;
    else if (ev.key === 'Home') next = 0;
    else if (ev.key === 'End') next = ids.length - 1;
    ev.preventDefault();
    activateProfile(ids[next]);
    var btn = $(tabDomId(ids[next]));
    if (btn) btn.focus();
  }

  function activateProfile(pid) {
    if (pid === activeProfileId) return;
    disarmRestore();
    saveCurrentDraft();
    activeProfileId = pid;
    hideError();
    hideSuccess();
    hideHistoryResult();
    // Follow the profile tab in the schedule editor unless it has unsaved edits.
    var sd = schedDrafts[scheduleProfileId];
    if (!sd || !sd.dirty) {
      scheduleProfileId = pid;
      scheduleRowSig = null;
    }
    renderTabs();
    renderProfilePanel(false);
    renderSchedule();
  }

  /* ── Draft handling (policy editor) ───────────────────────── */

  function saveCurrentDraft() {
    if (!activeProfileId) return;
    if (formDirty && formBase) {
      drafts[activeProfileId] = { base: formBase, draft: collectDraft() };
    }
    // A clean form keeps any previously stored draft for this profile;
    // drafts are only removed explicitly (discard/adopt/publish/restore).
  }

  function settingsOf(obj) {
    var services = {};
    SERVICES.forEach(function (s) {
      services[s] = (obj.services && typeof obj.services[s] === 'string') ? obj.services[s] : null;
    });
    return JSON.stringify([obj.startHour, obj.endHour, !!obj.downtimeEnabled, services]);
  }

  /* ── Form ↔ policy ────────────────────────────────────────── */

  function buildHourOptions() {
    for (var h = 0; h <= 23; h++) {
      [el.startHour, el.endHour].forEach(function (sel) {
        var opt = document.createElement('option');
        opt.value = String(h);
        opt.textContent = String(h) + ':00';
        sel.appendChild(opt);
      });
    }
  }

  function setFormFields(draft) {
    el.startHour.value = String(draft.startHour);
    el.endHour.value = String(draft.endHour);
    el.downtimeEnabled.checked = !!draft.downtimeEnabled;
    SERVICES.forEach(function (s) {
      var rule = draft.services && draft.services[s];
      var input = document.querySelector('input[name="rule-' + s + '"][value="' + (RULES.indexOf(rule) >= 0 ? rule : 'allow') + '"]');
      if (input) input.checked = true;
    });
  }

  function buildFormFromPolicy(policy) {
    setFormFields(policy);
    formBase = policy;
    formDirty = false;
    updateDraftUi();
  }

  function buildFormFromDraft(stored) {
    setFormFields(stored.draft);
    formBase = stored.base;
    formDirty = true;
    updateDraftUi();
  }

  function collectDraft() {
    var draft = {
      startHour: parseInt(el.startHour.value, 10),
      endHour: parseInt(el.endHour.value, 10),
      downtimeEnabled: el.downtimeEnabled.checked,
      services: {}
    };
    for (var i = 0; i < SERVICES.length; i++) {
      var s = SERVICES[i];
      var checked = document.querySelector('input[name="rule-' + s + '"]:checked');
      draft.services[s] = checked ? checked.value : null;
    }
    return draft;
  }

  function draftErrors(draft) {
    var errs = [];
    if (!(draft.startHour >= 0 && draft.startHour <= 23)) errs.push('Start hour must be 0–23.');
    if (!(draft.endHour >= 0 && draft.endHour <= 23)) errs.push('End hour must be 0–23.');
    if (draft.startHour === draft.endHour) errs.push('Start and end hour must be different.');
    SERVICES.forEach(function (s) {
      if (RULES.indexOf(draft.services[s]) < 0) errs.push('Choose a rule for ' + s + '.');
    });
    return errs;
  }

  function updateWindowPreview() {
    var start = parseInt(el.startHour.value, 10);
    var end = parseInt(el.endHour.value, 10);
    if (!(start >= 0 && start <= 23) || !(end >= 0 && end <= 23) || start === end) {
      el.windowPreview.textContent = 'Window preview: choose two different hours.';
      return;
    }
    var wrap = end < start ? ' (ends next day)' : '';
    el.windowPreview.textContent = 'Downtime window: ' + start + ':00 → ' + end + ':00' + wrap +
      (el.downtimeEnabled.checked ? ' · enabled' : ' · currently disabled');
  }

  function updatePolicyPreview() {
    if (!formBase) {
      el.policyPreview.textContent = '{}';
      el.previewBase.textContent = '';
      return;
    }
    var draft = collectDraft();
    var preview = {
      schema: SCHEMA,
      revision: formBase.revision,
      startHour: draft.startHour,
      endHour: draft.endHour,
      downtimeEnabled: draft.downtimeEnabled,
      services: draft.services
    };
    el.policyPreview.textContent = JSON.stringify(preview, null, 2);
    var p = findProfile(activeProfileId);
    el.previewBase.textContent = p
      ? 'Draft based on ' + p.name + ' revision r' + formBase.revision + ' — this is exactly what publishing would store.'
      : '';
  }

  function updateDraftUi() {
    if (!el.publishSubmit) return; // cacheEls not done yet
    var p = findProfile(activeProfileId);
    var hint = '';
    var disabled = false;
    if (!current || !p) {
      hint = 'Waiting for the server state…';
      disabled = true;
    } else {
      var draft = collectDraft();
      var errs = draftErrors(draft);
      var moved = formDirty && formBase && formBase.revision !== p.policy.revision;
      if (busy) {
        hint = 'A write is in flight…';
        disabled = true;
      } else if (moved) {
        hint = 'The server moved ' + p.name + ' to r' + p.policy.revision +
          ' while this draft was open. Publishing from a stale base is blocked — load the server settings and re-apply your changes.';
        disabled = true;
      } else if (errs.length) {
        hint = 'Fix before publishing: ' + errs.join(' ');
        disabled = true;
      } else if (settingsOf(draft) === settingsOf(p.policy)) {
        hint = 'No changes from the current ' + p.name + ' policy — nothing to publish.';
        disabled = true;
      } else {
        hint = 'Publishing stores a new ' + p.name + ' revision (base r' + formBase.revision +
          ') at global version v' + current.version + '. Devices assigned to ' + p.name +
          ' receive the new target revision on their next sync.';
      }
      el.draftIndicator.textContent = formDirty ? 'Unsaved draft — publishing stores a new revision.' : '';
    }
    if (formDirty && formBase && p && formBase.revision !== p.policy.revision) {
      showNotice('The ' + p.name + ' policy moved to r' + p.policy.revision +
        ' on the server while you had unsaved edits. Your draft is untouched. Load the server settings to rebase, then re-apply your changes.');
    } else {
      hideNotice();
    }
    el.publishSubmit.disabled = disabled;
    el.publishHint.textContent = hint;
    updateWindowPreview();
    updatePolicyPreview();
  }

  function formMatchesServer(p) {
    return !formDirty && !!formBase && formBase.revision === p.policy.revision &&
      settingsOf(collectDraft()) === settingsOf(p.policy);
  }

  function formMatchesDraft(stored) {
    return formDirty && !!formBase && !!stored.base && stored.base.revision === formBase.revision &&
      settingsOf(collectDraft()) === settingsOf(stored.draft);
  }

  function markDirty() {
    if (restoreArm) disarmRestore();
    if (!formDirty) {
      formDirty = true;
      hideSuccess();
    }
    saveCurrentDraft();
    updateDraftUi();
  }

  /* ── Notices / results ────────────────────────────────────── */

  function showNotice(text) {
    el.policyNoticeText.textContent = text;
    el.policyNotice.hidden = false;
  }

  function hideNotice() { el.policyNotice.hidden = true; }

  function showResult(node, text) {
    node.textContent = text;
    node.hidden = false;
  }

  function hideSuccess() { el.publishSuccess.hidden = true; el.deviceSuccess.hidden = true; }
  function hideError() {
    el.publishError.hidden = true; el.publishError.textContent = '';
    el.deviceError.hidden = true; el.deviceError.textContent = '';
  }
  function hideHistoryResult() { el.historyResult.hidden = true; el.historyResult.textContent = ''; }

  function isStaleError(res) {
    return res.status === 409 || /stale|revision|version|out of date|moved/i.test(res.error || '');
  }

  /* ── Profile panel ────────────────────────────────────────── */

  function renderProfilePanel(forceForm) {
    var p = findProfile(activeProfileId);
    if (!current || !p) return;

    el.profileName.textContent = p.name;
    el.profileRevisionPill.textContent = 'r' + p.policy.revision;
    el.profileKindPill.hidden = false;
    el.profileKindPill.textContent = isCustomProfile(p) ? 'custom' : 'built-in';
    el.profileKindPill.className = 'pill ' + (isCustomProfile(p) ? 'pending' : 'neutral');
    var assigned = countDevicesFor(p.id);
    el.profileDevicesNote.textContent = assigned === 0
      ? 'No paired devices are assigned to ' + p.name + ' yet.'
      : devicesText(assigned) + ' assigned — receives this profile on their next sync.';

    // Rename affordance: custom profiles only, prefilled once per profile.
    if (isCustomProfile(p)) {
      el.profileRenameWrap.hidden = false;
      el.profileBuiltinNote.hidden = true;
      if (renamePrefillPid !== p.id) {
        el.renameProfileName.textContent = p.name;
        el.profileRenameName.value = p.name;
        renamePrefillPid = p.id;
      }
    } else {
      el.profileRenameWrap.hidden = true;
      el.profileBuiltinNote.hidden = false;
      renamePrefillPid = null;
    }

    var stored = drafts[p.id];
    if (forceForm || !stored) {
      delete drafts[p.id];
      if (forceForm || !formMatchesServer(p)) buildFormFromPolicy(p.policy);
      else updateDraftUi();
    } else if (formMatchesDraft(stored)) {
      updateDraftUi();
    } else {
      buildFormFromDraft(stored);
    }

    renderHistory(p);
    if (window.renderCompare) window.renderCompare(p, connected10);
  }

  /* ── Custom profile management (create / copy / rename) ───── */

  function validateProfileName(name, selfProfileId) {
    if (!NAME_RE.test(name)) return 'Name must be 1–32 characters: ASCII letters, digits, spaces, underscores or dashes.';
    var clash = current.profiles.some(function (p) {
      return p.id !== selfProfileId && p.name.toLowerCase() === name.toLowerCase();
    });
    if (clash) return 'A profile named “' + name + '” already exists (names are case-insensitive).';
    return null;
  }

  function renderProfileMgmt() {
    if (!current) return;
    // Copy-source select: keep a valid selection, otherwise follow the active tab.
    var prev = el.profileCreateCopy.value;
    el.profileCreateCopy.textContent = '';
    current.profiles.forEach(function (p) {
      var opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = p.name;
      el.profileCreateCopy.appendChild(opt);
    });
    if (prev && findProfile(prev)) el.profileCreateCopy.value = prev;
    else el.profileCreateCopy.value = activeProfileId || current.profiles[0].id;

    el.profileCountPill.textContent = current.profiles.length + ' / ' + MAX_PROFILES + ' profiles';
    var full = current.profiles.length >= MAX_PROFILES;
    el.profileCreateSubmit.setAttribute('data-blocked', full ? '1' : '0');
    el.profileCreateHint.textContent = full
      ? 'The lab allows at most ' + MAX_PROFILES + ' profiles — creation is full.'
      : 'Names: 1–32 characters (letters, digits, spaces, underscore, dash), unique case-insensitively.';
  }

  function onProfileCreateSubmit(ev) {
    ev.preventDefault();
    hideProfileManageError();
    hideProfileManageSuccess();
    if (busy || !current) return;
    var name = el.profileCreateName.value.trim();
    var copyFrom = el.profileCreateCopy.value;
    if (current.profiles.length >= MAX_PROFILES) {
      showResult(el.profileManageError, 'At most ' + MAX_PROFILES + ' profiles are supported — creation is full.');
      return;
    }
    var nameErr = validateProfileName(name, null);
    if (nameErr) { showResult(el.profileManageError, nameErr); return; }
    if (!findProfile(copyFrom)) {
      showResult(el.profileManageError, 'Choose an existing profile to copy settings from.');
      return;
    }
    performWrite('/api/profile/create', {
      name: name,
      copyFrom: copyFrom,
      expectedVersion: current.version
    }, {
      rich: true,
      onSuccess: function (res, ok) {
        if (!ok) return;
        var created = null;
        current.profiles.forEach(function (p) {
          if (p.name.toLowerCase() === name.toLowerCase()) created = p;
        });
        el.profileCreateName.value = '';
        if (created) {
          activateProfile(created.id);
          showResult(el.profileManageSuccess, 'Created “' + created.name + '” (' + created.id +
            ') by copying ' + profileName(copyFrom) + ' at global version v' + current.version +
            '. It starts at local r1 with an empty schedule.');
        } else {
          showResult(el.profileManageSuccess, 'Profile created at global version v' + current.version + '.');
        }
      },
      onConflict: function (res) {
        showResult(el.profileManageError, 'Create rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.profileManageError, 'Create failed: ' + res.error);
      }
    });
  }

  function onProfileRenameSubmit(ev) {
    ev.preventDefault();
    hideProfileManageError();
    hideProfileManageSuccess();
    if (busy || !current) return;
    var p = findProfile(activeProfileId);
    if (!p) return;
    if (!isCustomProfile(p)) {
      showResult(el.profileManageError, 'Built-in profiles cannot be renamed.');
      return;
    }
    var name = el.profileRenameName.value.trim();
    var nameErr = validateProfileName(name, p.id);
    if (nameErr) { showResult(el.profileManageError, nameErr); return; }
    if (name === p.name) {
      showResult(el.profileManageError, 'That is already the name of this profile.');
      return;
    }
    performWrite('/api/profile/rename', {
      profileId: p.id,
      name: name,
      expectedVersion: current.version
    }, {
      rich: true,
      onSuccess: function (res, ok) {
        if (!ok) return;
        var np = findProfile(p.id);
        renamePrefillPid = null;
        showResult(el.profileManageSuccess, 'Renamed ' + (np ? np.name : p.id) + ' at global version v' +
          current.version + '. Devices assigned to this profile keep it on their next sync.');
      },
      onConflict: function (res) {
        showResult(el.profileManageError, 'Rename rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.profileManageError, 'Rename failed: ' + res.error);
      }
    });
  }

  function hideProfileManageError() { el.profileManageError.hidden = true; el.profileManageError.textContent = ''; }
  function hideProfileManageSuccess() { el.profileManageSuccess.hidden = true; el.profileManageSuccess.textContent = ''; }

  /* ── Version history ──────────────────────────────────────── */

  function disarmRestore() {
    restoreArm = null;
    $('restore-review').hidden = true;
    if (window.clearRestorePreview) window.clearRestorePreview();
  }

  function renderRestore() {
    if (!restoreArm || !current) return;
    var a = restoreArm;
    if (a.profileId !== activeProfileId || a.version !== current.version) {
      disarmRestore();
      showResult(el.historyResult, window.KF9.lang() === 'vi'
        ? 'Dữ liệu đã thay đổi. Hãy xem lại phiên bản trước khi khôi phục.'
        : 'State changed. Review the selected revision again before restoring.');
      return;
    }
    var name = profileName(a.profileId);
    $('restore-review-text').textContent = window.KF9.lang() === 'vi'
      ? 'Khôi phục ' + name + ' từ r' + a.revision + ' thành phiên bản mới? Lịch vẫn giữ nguyên.'
      : 'Restore ' + name + ' from r' + a.revision + ' as a new revision? Schedules will not change.';
    $('restore-apply').disabled = !connected10 || busy;
    $('restore-review').hidden = false;
  }

  function onRestoreClick(btn, profileId, revision) {
    if (busy || !current || !connected10 || !window.previewRestore) return;
    if (formDirty || drafts[profileId]) {
      showResult(el.historyResult, window.KF9.lang() === 'vi'
        ? 'Hãy lưu hoặc bỏ bản nháp trước khi khôi phục phiên bản khác.'
        : 'Publish or discard this draft before restoring another revision.');
      return;
    }
    var profile = findProfile(profileId);
    if (!profile || !window.previewRestore(profile, revision)) return;
    restoreArm = {button: btn, profileId: profileId, revision: revision, version: current.version};
    hideError(); hideSuccess(); hideHistoryResult();
    renderRestore();
    focus10('policy-compare');
  }

  function applyRestore() {
    if (!restoreArm || !current || busy || !connected10) return;
    var profileId = restoreArm.profileId, revision = restoreArm.revision;
    var version = restoreArm.version;
    if (version !== current.version || profileId !== activeProfileId) { disarmRestore(); return; }
    disarmRestore();
    hideHistoryResult();
    hideError();
    hideSuccess();
    performWrite('/api/profile/restore', {
      profileId: profileId,
      expectedVersion: version,
      revision: revision
    }, {
      onSuccess: function () {
        delete drafts[profileId];
        formDirty = false;
        var np = findProfile(profileId);
        var affected = countDevicesFor(profileId);
        showResult(el.historyResult, 'Restored r' + revision + ' of ' + profileName(profileId) +
          ' as new revision r' + (np ? np.policy.revision : '?') +
          ' (global version v' + (current ? current.version : '?') + '). ' +
          (affected === 0
            ? 'No devices are assigned to ' + profileName(profileId) + ' yet.'
            : devicesText(affected) + ' on this profile will receive the new target on their next sync.'));
      },
      onConflict: function (res) {
        showResult(el.historyResult, 'Restore rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.historyResult, 'Restore failed: ' + res.error);
      }
    });
  }

  function renderHistory(p) {
    var sig = JSON.stringify([
      p.id, p.policy.revision,
      (p.history || []).map(function (h) {
        return [h.revision, h.action, h.restoredFrom, settingsOf(h.policy)];
      })
    ]);
    if (sig === historySig) return; // nothing changed; keep open disclosures and armed buttons
    historySig = sig;
    el.historyList.textContent = '';
    var entries = Array.isArray(p.history) ? p.history : [];
    el.historyEmpty.hidden = entries.length > 0;
    var currentSettings = settingsOf(p.policy);

    entries.forEach(function (entry) {
      var li = document.createElement('li');
      li.className = 'history-entry';
      li.setAttribute('data-revision', String(entry.revision));
      li.setAttribute('data-testid', 'history-entry');

      var badge = document.createElement('span');
      badge.className = 'pill neutral history-rev';
      badge.textContent = 'r' + entry.revision;
      li.appendChild(badge);

      var action = document.createElement('span');
      action.className = 'history-action';
      if (entry.action === 'initial') action.textContent = 'initial policy';
      else if (entry.action === 'restore') action.textContent = 'restored from r' + entry.restoredFrom;
      else action.textContent = 'published';
      li.appendChild(action);

      var when = document.createElement('span');
      when.className = 'history-time';
      var ms = parseIso(entry.createdAt);
      when.textContent = isNaN(ms) ? String(entry.createdAt) : fmtStamp(ms);
      li.appendChild(when);

      var spacer = document.createElement('span');
      spacer.className = 'history-spacer';
      li.appendChild(spacer);

      var isHead = entry.revision === p.policy.revision;
      var isNoop = settingsOf(entry.policy) === currentSettings;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary small';
      btn.textContent = 'Restore';
      btn.setAttribute('data-role', 'restore');
      btn.setAttribute('data-testid', 'restore-r' + entry.revision);
      btn.setAttribute('data-revision', String(entry.revision));
      btn.setAttribute('aria-pressed', 'false');
      if (isHead || isNoop) {
        btn.disabled = true;
        btn.setAttribute('data-blocked', '1');
        btn.title = isHead
          ? 'This revision is already the current one.'
          : 'This revision matches the current policy — restoring it would be a no-op.';
      } else {
        btn.addEventListener('click', function () { onRestoreClick(btn, p.id, entry.revision); });
      }
      li.appendChild(btn);

      var details = document.createElement('details');
      details.className = 'history-details';
      var summary = document.createElement('summary');
      summary.textContent = 'Policy at r' + entry.revision;
      var pre = document.createElement('pre');
      pre.textContent = JSON.stringify(entry.policy, null, 2);
      details.appendChild(summary);
      details.appendChild(pre);
      li.appendChild(details);

      el.historyList.appendChild(li);
    });

    // Re-apply a pending restore confirmation across the rebuild (poll-safe).
    renderRestore();
  }

  /* ── Publish (legacy route — refresh /api/manage afterwards) ─ */

  function onPublishSubmit(ev) {
    ev.preventDefault();
    hideError();
    hideSuccess();
    hideHistoryResult();
    if (busy) return;
    var p = findProfile(activeProfileId);
    if (!current || !p) {
      showResult(el.publishError, 'No server state yet — wait for the first poll.');
      return;
    }
    var draft = collectDraft();
    var errs = draftErrors(draft);
    if (errs.length) {
      showResult(el.publishError, errs.join(' '));
      return;
    }
    if (formBase && formBase.revision !== p.policy.revision) {
      showNotice('The ' + p.name + ' policy moved to r' + p.policy.revision +
        ' on the server while you had unsaved edits. Your draft is untouched. Load the server settings to rebase, then re-apply your changes.');
      updateDraftUi();
      return;
    }
    if (settingsOf(draft) === settingsOf(p.policy)) {
      showResult(el.publishError, 'No changes from the current ' + p.name +
        ' policy — the server rejects no-op publications.');
      return;
    }
    var policy = {
      schema: SCHEMA,
      revision: formBase.revision,
      startHour: draft.startHour,
      endHour: draft.endHour,
      downtimeEnabled: draft.downtimeEnabled,
      services: draft.services
    };
    var targetProfile = p.id;
    performWrite('/api/profile/publish', {
      profileId: targetProfile,
      expectedVersion: current.version,
      policy: policy
    }, {
      onSuccess: function () {
        delete drafts[targetProfile];
        formDirty = false;
        var np = findProfile(targetProfile);
        if (np) buildFormFromPolicy(np.policy);
        hideNotice();
        var affected = countDevicesFor(targetProfile);
        showResult(el.publishSuccess, 'Published ' + profileName(targetProfile) +
          ' revision r' + (np ? np.policy.revision : '?') +
          ' (global version v' + (current ? current.version : '?') + '). ' +
          (affected === 0
            ? 'No devices are assigned to ' + profileName(targetProfile) + ' yet.'
            : devicesText(affected) + ' on this profile will receive target r' +
              (current ? current.version : '?') + ' on their next sync and stay pending until acknowledged.'));
      },
      onConflict: function (res) {
        showNotice('Publish rejected (stale): ' + res.error +
          ' Your draft is kept. Load the server settings to rebase, then publish again.');
        refreshOnce();
      },
      onError: function (res) {
        showResult(el.publishError, 'Publish rejected: ' + res.error);
      }
    });
  }

  /* ── Invite flow (legacy route — refresh /api/manage afterwards) ─ */

  function stopInviteTimer() {
    if (inviteTimer) { clearInterval(inviteTimer); inviteTimer = null; }
  }

  function tickInvite() {
    if (!inviteTimer) return;
    var remaining = Math.max(0, Math.round((inviteDeadline - Date.now()) / 1000));
    var m = Math.floor(remaining / 60);
    var s = remaining % 60;
    if (remaining <= 0) {
      stopInviteTimer();
      el.inviteCode.textContent = '— expired —';
      el.inviteExpiry.textContent = 'This code expired. Create a new invite code.';
      return;
    }
    el.inviteExpiry.textContent = 'Expires in ' + m + ':' + (s < 10 ? '0' : '') + s + ' · one use, then invalid.';
  }

  function updateInvitePlatform() {
    var checked = document.querySelector('input[name="invite-label"]:checked');
    el.invitePlatform.textContent = checked
      ? 'Platform: ' + (checked.getAttribute('data-platform') === 'ios' ? 'iOS' : 'Android') + ' (fixed for this device)'
      : 'Platform: choose a device above.';
  }

  function onInviteSubmit(ev) {
    ev.preventDefault();
    el.inviteError.hidden = true;
    var checked = document.querySelector('input[name="invite-label"]:checked');
    if (!checked) {
      el.inviteError.textContent = 'Choose one approved device first.';
      el.inviteError.hidden = false;
      return;
    }
    var payload = { label: checked.value, platform: checked.getAttribute('data-platform') };
    var btn = el.inviteSubmit;
    btn.disabled = true;
    request('POST', '/api/invite', payload).then(function (res) {
      btn.disabled = false;
      if (!res.ok || !res.data || typeof res.data.code !== 'string') {
        el.inviteError.textContent = 'Invite failed: ' + (res.ok ? 'unexpected server reply' : res.error);
        el.inviteError.hidden = false;
        return;
      }
      el.inviteResult.hidden = false;
      el.inviteCode.textContent = res.data.code;
      inviteDeadline = Date.now() + (typeof res.data.expiresIn === 'number' ? res.data.expiresIn : 300) * 1000;
      stopInviteTimer();
      tickInvite();
      inviteTimer = setInterval(tickInvite, TICK_MS);
      refreshOnce();
    });
  }

  /* ── Schedule editor ──────────────────────────────────────── */

  function getServerSchedule(pid) {
    if (!r8.available || !r8.schedules || !pid) return null;
    return r8.schedules[pid] || { windows: [], holidays: [] };
  }

  function cloneWindows(list) {
    return list.map(function (w) {
      return { kind: w.kind, days: w.days.slice(), start: w.start, end: w.end, service: w.service, rule: w.rule };
    });
  }

  function serializeSchedule(windows, holidays) {
    return JSON.stringify(windows.map(function (w) {
      return [w.kind, w.days, w.start, w.end, w.service, w.rule];
    })) + '|' + JSON.stringify(holidays);
  }

  function countNonEmptyHolidays(list) {
    return list.filter(function (h) { return !!h; }).length;
  }

  function ensureSchedDraft(pid) {
    var d = schedDrafts[pid];
    if (!d) {
      var srv = getServerSchedule(pid) || { windows: [], holidays: [] };
      d = {
        base: serializeSchedule(srv.windows || [], srv.holidays || []),
        windows: cloneWindows(srv.windows || []),
        holidays: (srv.holidays || []).slice(),
        dirty: false
      };
      schedDrafts[pid] = d;
    }
    return d;
  }

  function markScheduleEdited() {
    var pid = scheduleProfileId;
    var d = ensureSchedDraft(pid);
    d.dirty = true;
    var srv = getServerSchedule(pid);
    if (srv && serializeSchedule(d.windows, d.holidays) === d.base) {
      // Edits were fully reverted — drop the draft again.
      delete schedDrafts[pid];
    }
    hideScheduleError();
    hideScheduleSuccess();
    updateScheduleChrome();
  }

  function hideScheduleError() { el.scheduleError.hidden = true; el.scheduleError.textContent = ''; }
  function hideScheduleSuccess() { el.scheduleSuccess.hidden = true; el.scheduleSuccess.textContent = ''; }

  function validateScheduleModel(d) {
    var errs = [];
    if (d.windows.length > MAX_WINDOWS) errs.push('At most ' + MAX_WINDOWS + ' windows per profile.');
    d.windows.forEach(function (w, i) {
      var at = 'Window ' + (i + 1) + ': ';
      if (WINDOW_KINDS.indexOf(w.kind) < 0) errs.push(at + 'choose a kind.');
      if (!Array.isArray(w.days) || w.days.length === 0) errs.push(at + 'select at least one active day.');
      if (w.kind === 'weekend' && Array.isArray(w.days) && w.days.some(function (dd) { return dd !== 6 && dd !== 7; })) {
        errs.push(at + 'weekend windows can only start on Sat or Sun.');
      }
      if (!TIME_RE.test(w.start)) errs.push(at + 'start must be a strict HH:MM time.');
      if (!TIME_RE.test(w.end)) errs.push(at + 'end must be a strict HH:MM time.');
      if (TIME_RE.test(w.start) && TIME_RE.test(w.end) && w.start === w.end) {
        errs.push(at + 'start and end must differ (start inclusive, end exclusive).');
      }
      if (SCHED_SERVICES.indexOf(w.service) < 0) errs.push(at + 'choose a service.');
      if (RULES.indexOf(w.rule) < 0) errs.push(at + 'choose a rule.');
    });
    var seen = {};
    d.holidays.forEach(function (h, i) {
      if (!h) return;
      if (!dateLooksReal(h)) errs.push('Holiday date ' + (i + 1) + ': not a valid calendar date (YYYY-MM-DD).');
      else if (seen[h]) errs.push('Holiday date ' + h + ' is listed twice — dates must be unique.');
      else seen[h] = true;
    });
    if (countNonEmptyHolidays(d.holidays) > MAX_HOLIDAYS) errs.push('At most ' + MAX_HOLIDAYS + ' holiday dates per profile.');
    return errs;
  }

  function windowSummary(w) {
    var days = (w.days || []).slice().sort(function (a, b) { return a - b; });
    var daysTxt = days.length === 7 ? 'Every day' : days.map(function (d) { return DAY_NAMES[d] || String(d); }).join(', ');
    var overnight = (w.end && w.start && w.end < w.start) ? ' · ends after midnight (belongs to the previous local day)' : '';
    return daysTxt + ' · ' + (w.start || '?') + ' → ' + (w.end || '?') + overnight +
      ' · ' + serviceName(w.service) + ' · ' + (RULES.indexOf(w.rule) >= 0 ? w.rule : '?');
  }

  function makeSelect(options, value, ariaLabel) {
    var sel = document.createElement('select');
    if (ariaLabel) sel.setAttribute('aria-label', ariaLabel);
    options.forEach(function (o) {
      var opt = document.createElement('option');
      opt.value = o.value;
      opt.textContent = o.label;
      if (o.value === value) opt.selected = true;
      sel.appendChild(opt);
    });
    return sel;
  }

  function syncDayCheckboxes(row, w) {
    var boxes = row.querySelectorAll('input[data-day]');
    for (var i = 0; i < boxes.length; i++) {
      var day = parseInt(boxes[i].getAttribute('data-day'), 10);
      var checked = (w.days || []).indexOf(day) >= 0;
      boxes[i].checked = checked;
      boxes[i].disabled = (w.kind === 'weekend') && (day < 6);
    }
  }

  function renderWindowRows(pid, windows) {
    el.scheduleWindows.textContent = '';
    windows.forEach(function (w, idx) {
      var row = document.createElement('fieldset');
      row.className = 'window-row';
      row.setAttribute('data-index', String(idx));
      row.setAttribute('data-testid', 'schedule-window-row');

      var legend = document.createElement('legend');
      legend.textContent = 'Window ' + (idx + 1);
      row.appendChild(legend);

      var grid = document.createElement('div');
      grid.className = 'window-grid';

      var kindLabel = document.createElement('label');
      kindLabel.textContent = 'Kind';
      var kindSel = makeSelect(
        WINDOW_KINDS.map(function (k) { return { value: k, label: k.charAt(0).toUpperCase() + k.slice(1) }; }),
        w.kind, 'Window ' + (idx + 1) + ' kind');
      kindLabel.appendChild(kindSel);
      grid.appendChild(kindLabel);

      var svcLabel = document.createElement('label');
      svcLabel.textContent = 'Service';
      var svcSel = makeSelect(
        SCHED_SERVICES.map(function (s) { return { value: s, label: serviceName(s) }; }),
        w.service, 'Window ' + (idx + 1) + ' service');
      svcLabel.appendChild(svcSel);
      grid.appendChild(svcLabel);

      var ruleLabel = document.createElement('label');
      ruleLabel.textContent = 'Rule';
      var ruleSel = makeSelect(
        RULES.map(function (r) { return { value: r, label: r.charAt(0).toUpperCase() + r.slice(1) }; }),
        w.rule, 'Window ' + (idx + 1) + ' rule');
      ruleLabel.appendChild(ruleSel);
      grid.appendChild(ruleLabel);

      var startLabel = document.createElement('label');
      startLabel.textContent = 'Start';
      var startInput = document.createElement('input');
      startInput.type = 'time';
      startInput.step = '60';
      startInput.value = w.start || '';
      startInput.setAttribute('aria-label', 'Window ' + (idx + 1) + ' start time');
      startLabel.appendChild(startInput);
      grid.appendChild(startLabel);

      var endLabel = document.createElement('label');
      endLabel.textContent = 'End';
      var endInput = document.createElement('input');
      endInput.type = 'time';
      endInput.step = '60';
      endInput.value = w.end || '';
      endInput.setAttribute('aria-label', 'Window ' + (idx + 1) + ' end time');
      endLabel.appendChild(endInput);
      grid.appendChild(endLabel);

      row.appendChild(grid);

      var daySet = document.createElement('fieldset');
      daySet.className = 'day-set';
      var dayLegend = document.createElement('legend');
      dayLegend.textContent = 'Active days (server local time)';
      daySet.appendChild(dayLegend);
      for (var day = 1; day <= 7; day++) {
        var lbl = document.createElement('label');
        lbl.className = 'check day-check';
        var box = document.createElement('input');
        box.type = 'checkbox';
        box.setAttribute('data-day', String(day));
        box.setAttribute('aria-label', DAY_NAMES[day]);
        lbl.appendChild(box);
        var txt = document.createElement('span');
        txt.textContent = DAY_NAMES[day];
        lbl.appendChild(txt);
        daySet.appendChild(lbl);
      }
      row.appendChild(daySet);

      var summary = document.createElement('p');
      summary.className = 'fine window-summary';
      summary.textContent = windowSummary(w);
      row.appendChild(summary);

      var removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'danger small';
      removeBtn.textContent = 'Remove window';
      removeBtn.setAttribute('data-role', 'schedule-remove-window');
      removeBtn.setAttribute('data-index', String(idx));
      removeBtn.setAttribute('aria-label', 'Remove window ' + (idx + 1));
      row.appendChild(removeBtn);

      // Events always re-resolve the live draft so reverted drafts cannot orphan.
      kindSel.addEventListener('change', function () {
        var wd = ensureSchedDraft(pid).windows[idx];
        if (!wd) return;
        wd.kind = kindSel.value;
        if (wd.kind === 'weekend') wd.days = wd.days.filter(function (dd) { return dd === 6 || dd === 7; });
        if (wd.kind === 'holiday' && wd.days.length === 0) wd.days = [1, 2, 3, 4, 5, 6, 7];
        syncDayCheckboxes(row, wd);
        markScheduleEdited();
        summary.textContent = windowSummary(wd);
      });
      svcSel.addEventListener('change', function () {
        var wd = ensureSchedDraft(pid).windows[idx];
        if (!wd) return;
        wd.service = svcSel.value;
        markScheduleEdited();
        summary.textContent = windowSummary(wd);
      });
      ruleSel.addEventListener('change', function () {
        var wd = ensureSchedDraft(pid).windows[idx];
        if (!wd) return;
        wd.rule = ruleSel.value;
        markScheduleEdited();
        summary.textContent = windowSummary(wd);
      });
      startInput.addEventListener('input', function () {
        var wd = ensureSchedDraft(pid).windows[idx];
        if (!wd) return;
        wd.start = startInput.value;
        markScheduleEdited();
        summary.textContent = windowSummary(wd);
      });
      endInput.addEventListener('input', function () {
        var wd = ensureSchedDraft(pid).windows[idx];
        if (!wd) return;
        wd.end = endInput.value;
        markScheduleEdited();
        summary.textContent = windowSummary(wd);
      });
      daySet.addEventListener('change', function (ev) {
        var box = ev.target;
        if (!box || box.getAttribute('type') !== 'checkbox') return;
        var wd = ensureSchedDraft(pid).windows[idx];
        if (!wd) return;
        var days = [];
        var boxes = row.querySelectorAll('input[data-day]');
        for (var i = 0; i < boxes.length; i++) {
          if (boxes[i].checked) days.push(parseInt(boxes[i].getAttribute('data-day'), 10));
        }
        wd.days = days;
        markScheduleEdited();
        summary.textContent = windowSummary(wd);
      });
      removeBtn.addEventListener('click', function () {
        var d = ensureSchedDraft(pid);
        d.windows.splice(idx, 1);
        markScheduleEdited();
        scheduleRowSig = null;
        renderSchedule();
      });

      syncDayCheckboxes(row, w);
      el.scheduleWindows.appendChild(row);
    });
  }

  function renderHolidayRows(pid, holidays) {
    el.scheduleHolidays.textContent = '';
    holidays.forEach(function (val, idx) {
      var wrap = document.createElement('div');
      wrap.className = 'holiday-row';
      wrap.setAttribute('data-index', String(idx));

      var input = document.createElement('input');
      input.type = 'date';
      input.value = val || '';
      input.className = 'holiday-input';
      input.setAttribute('aria-label', 'Holiday date ' + (idx + 1));
      wrap.appendChild(input);

      var removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'danger small';
      removeBtn.textContent = 'Remove';
      removeBtn.setAttribute('data-role', 'schedule-remove-holiday');
      removeBtn.setAttribute('data-index', String(idx));
      removeBtn.setAttribute('aria-label', 'Remove holiday date ' + (idx + 1));
      wrap.appendChild(removeBtn);

      input.addEventListener('input', function () {
        var d = ensureSchedDraft(pid);
        d.holidays[idx] = input.value;
        markScheduleEdited();
      });
      input.addEventListener('change', function () {
        var d = ensureSchedDraft(pid);
        d.holidays[idx] = input.value;
        markScheduleEdited();
      });
      removeBtn.addEventListener('click', function () {
        var d = ensureSchedDraft(pid);
        d.holidays.splice(idx, 1);
        markScheduleEdited();
        scheduleRowSig = null;
        renderSchedule();
      });

      el.scheduleHolidays.appendChild(wrap);
    });
  }

  function renderSchedule() {
    if (!current || !el.scheduleSave) return;

    // Profile select: keep a valid selection, otherwise follow the profile tab.
    var prev = el.scheduleProfile.value;
    el.scheduleProfile.textContent = '';
    current.profiles.forEach(function (p) {
      var opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = p.name;
      el.scheduleProfile.appendChild(opt);
    });
    if (prev && findProfile(prev)) el.scheduleProfile.value = prev;
    else if (scheduleProfileId && findProfile(scheduleProfileId)) el.scheduleProfile.value = scheduleProfileId;
    else el.scheduleProfile.value = activeProfileId || current.profiles[0].id;
    scheduleProfileId = el.scheduleProfile.value;

    var pid = scheduleProfileId;
    var srv = getServerSchedule(pid);
    if (!r8.available || !srv) {
      el.scheduleWindows.textContent = '';
      el.scheduleHolidays.textContent = '';
      el.scheduleWindowsEmpty.hidden = false;
      el.scheduleHolidaysEmpty.hidden = false;
      scheduleRowSig = null;
      updateScheduleChrome();
      return;
    }

    var d = schedDrafts[pid];
    var modelWindows = d ? d.windows : cloneWindows(srv.windows || []);
    var modelHolidays = d ? d.holidays : (srv.holidays || []).slice();
    var rowSig = JSON.stringify([pid, modelWindows, modelHolidays, r8.available]);
    if (rowSig !== scheduleRowSig) {
      scheduleRowSig = rowSig;
      renderWindowRows(pid, modelWindows);
      renderHolidayRows(pid, modelHolidays);
    }
    updateScheduleChrome();
  }

  function updateScheduleChrome() {
    renderR9();
    if (!el.scheduleSave) return;
    var pid = scheduleProfileId;
    var p = pid ? findProfile(pid) : null;
    var srv = getServerSchedule(pid || '');
    var d = pid ? schedDrafts[pid] : null;
    var available = r8.available && !!srv && !!p;
    el.scheduleManageNote.hidden = available;
    if (!available) {
      el.scheduleMeta.textContent = '—';
      el.scheduleSave.disabled = true;
      el.scheduleDiscard.disabled = true;
      el.scheduleAddWindow.disabled = true;
      el.scheduleHolidayAdd.disabled = true;
      el.scheduleNotice.hidden = true;
      el.scheduleHint.textContent = '';
      el.scheduleDraftIndicator.textContent = '';
      return;
    }

    var modelWindows = d ? d.windows : (srv.windows || []);
    var modelHolidays = d ? d.holidays : (srv.holidays || []);
    var conflict = !!(d && d.base !== serializeSchedule(srv.windows || [], srv.holidays || []));

    el.scheduleMeta.textContent = modelWindows.length + ' window' + (modelWindows.length === 1 ? '' : 's') +
      ' · ' + countNonEmptyHolidays(modelHolidays) + ' holiday' + (countNonEmptyHolidays(modelHolidays) === 1 ? '' : 's');
    el.scheduleWindowsEmpty.hidden = modelWindows.length > 0;
    el.scheduleHolidaysEmpty.hidden = countNonEmptyHolidays(modelHolidays) > 0;

    if (conflict) {
      el.scheduleNoticeText.textContent = 'The stored schedule for ' + p.name +
        ' changed on the server while you had unsaved window edits. Your edits are untouched and saving is blocked — load the server schedule to rebase, then re-apply your changes.';
      el.scheduleNotice.hidden = false;
    } else {
      el.scheduleNotice.hidden = true;
    }

    var fullWindows = modelWindows.length >= MAX_WINDOWS;
    el.scheduleAddWindow.disabled = busy || fullWindows;
    el.scheduleAddHint.textContent = fullWindows ? 'At most ' + MAX_WINDOWS + ' windows per profile.' : '';
    var fullHolidays = countNonEmptyHolidays(modelHolidays) >= MAX_HOLIDAYS;
    el.scheduleHolidayAdd.disabled = busy || fullHolidays;
    el.scheduleHolidayHint.textContent = fullHolidays ? 'At most ' + MAX_HOLIDAYS + ' dates per profile.' : '';

    var dirty = !!(d && d.dirty);
    var errs = dirty ? validateScheduleModel(d) : [];
    el.scheduleSave.disabled = busy || conflict || !dirty || errs.length > 0;
    el.scheduleDiscard.disabled = busy || !dirty;
    el.scheduleDraftIndicator.textContent = dirty ? 'Unsaved schedule changes.' : '';
    if (!dirty) {
      el.scheduleHint.textContent = 'No unsaved changes — edit a window or holiday date, then save. Saving replaces the entire stored schedule for this profile.';
    } else if (errs.length) {
      el.scheduleHint.textContent = 'Fix before saving: ' + errs.join(' ');
    } else {
      el.scheduleHint.textContent = 'Saving replaces the whole stored schedule for ' + p.name +
        ' at global version v' + (current ? current.version : '?') +
        '. Devices on this profile receive it on their next sync.';
    }
  }

  function onScheduleProfileChange() {
    scheduleProfileId = el.scheduleProfile.value;
    scheduleRowSig = null;
    hideScheduleError();
    hideScheduleSuccess();
    renderSchedule();
  }

  function onScheduleAddWindow() {
    if (busy || !current) return;
    var pid = scheduleProfileId;
    if (!getServerSchedule(pid)) return;
    var d = ensureSchedDraft(pid);
    if (d.windows.length >= MAX_WINDOWS) return;
    d.windows.push({ kind: 'study', days: [1, 2, 3, 4, 5], start: '08:00', end: '17:00', service: 'all', rule: 'block' });
    d.dirty = true;
    hideScheduleError();
    hideScheduleSuccess();
    scheduleRowSig = null;
    renderSchedule();
  }

  function onScheduleAddHoliday() {
    if (busy || !current) return;
    var pid = scheduleProfileId;
    if (!getServerSchedule(pid)) return;
    var d = ensureSchedDraft(pid);
    if (countNonEmptyHolidays(d.holidays) >= MAX_HOLIDAYS) return;
    d.holidays.push('');
    d.dirty = true;
    hideScheduleError();
    hideScheduleSuccess();
    scheduleRowSig = null;
    renderSchedule();
  }

  function onScheduleDiscard() {
    delete schedDrafts[scheduleProfileId];
    scheduleRowSig = null;
    hideScheduleError();
    hideScheduleSuccess();
    renderSchedule();
  }

  function onScheduleAdopt() {
    delete schedDrafts[scheduleProfileId];
    scheduleRowSig = null;
    hideScheduleError();
    hideScheduleSuccess();
    renderSchedule();
  }

  function onScheduleSave() {
    hideScheduleError();
    hideScheduleSuccess();
    if (busy || !current) return;
    var pid = scheduleProfileId;
    var srv = getServerSchedule(pid);
    if (!srv) return;
    var d = schedDrafts[pid];
    if (!d || !d.dirty) {
      showResult(el.scheduleError, 'No changes from the stored schedule — the server rejects no-op saves.');
      return;
    }
    if (d.base !== serializeSchedule(srv.windows || [], srv.holidays || [])) {
      el.scheduleNoticeText.textContent = 'The stored schedule changed on the server while this draft was open. Load the server schedule to rebase, then save again.';
      el.scheduleNotice.hidden = false;
      return;
    }
    var errs = validateScheduleModel(d);
    if (errs.length) {
      showResult(el.scheduleError, errs.join(' '));
      return;
    }
    var windows = d.windows.map(function (w) {
      return {
        kind: w.kind,
        days: (w.days || []).slice().sort(function (a, b) { return a - b; }),
        start: w.start,
        end: w.end,
        service: w.service,
        rule: w.rule
      };
    });
    var seen = {};
    var holidays = d.holidays.filter(function (h) { return !!h; })
      .filter(function (h) { if (seen[h]) return false; seen[h] = true; return true; })
      .sort();
    performWrite('/api/schedule', {
      profileId: pid,
      windows: windows,
      holidays: holidays,
      expectedVersion: current.version
    }, {
      rich: true,
      beforeApply: function () {
        delete schedDrafts[pid];
        scheduleRowSig = null;
      },
      onSuccess: function (res, ok) {
        if (!ok) return;
        var srv2 = getServerSchedule(pid);
        showResult(el.scheduleSuccess, 'Saved the schedule for ' + profileName(pid) +
          ': ' + (srv2 ? srv2.windows.length : 0) + ' window' + (srv2 && srv2.windows.length === 1 ? '' : 's') +
          ' · ' + (srv2 ? srv2.holidays.length : 0) + ' holiday date' + (srv2 && srv2.holidays.length === 1 ? '' : 's') +
          ' at global version v' + current.version +
          '. Devices on this profile receive the new schedule on their next sync.');
      },
      onConflict: function (res) {
        if (/no.?op|identical|unchanged/i.test(res.error || '')) {
          delete schedDrafts[pid];
          scheduleRowSig = null;
          showResult(el.scheduleError, 'The server rejected the save as a no-op — the stored schedule already matches your changes.');
          renderSchedule();
        } else {
          showResult(el.scheduleError, 'Schedule save rejected: ' + res.error);
        }
      },
      onError: function (res) {
        showResult(el.scheduleError, 'Schedule save failed: ' + res.error);
      }
    });
  }

  /* ── Exceptions ───────────────────────────────────────────── */

  function hideExceptionResults() {
    el.exceptionError.hidden = true; el.exceptionError.textContent = '';
    el.exceptionSuccess.hidden = true; el.exceptionSuccess.textContent = '';
  }

  function setExceptionCancelArmed(btn, armed) {
    btn.textContent = armed ? 'Confirm cancel' : 'Cancel exception';
    btn.setAttribute('aria-pressed', armed ? 'true' : 'false');
  }

  function findExceptionButton(id) {
    var nodes = el.exceptionList.querySelectorAll('[data-role="exception-cancel"]');
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i].getAttribute('data-exc-id') === id) return nodes[i];
    }
    return null;
  }

  function resetExceptionCancelButton(id) {
    var btn = findExceptionButton(id);
    if (btn) setExceptionCancelArmed(btn, false);
  }

  function updateExceptionReplaceNote() {
    var label = el.exceptionLabel.value;
    var service = el.exceptionService.value;
    var match = null;
    if (r8.available && label) {
      r8.exceptions.forEach(function (e) {
        if (e.label === label && e.service === service) match = e;
      });
    }
    if (match) {
      el.exceptionReplaceNote.textContent = 'An active exception for ' + serviceName(service) +
        ' on ' + label + ' already exists (until ' + fmtTz(parseIso(match.expiresAt), r8.timezone, true) +
        '). Granting again replaces it.';
      el.exceptionReplaceNote.hidden = false;
    } else {
      el.exceptionReplaceNote.hidden = true;
    }
  }

  function renderExceptions() {
    var labels = activeDevices().map(function (d) { return d.label; });
    fillDeviceSelect(el.exceptionLabel, labels);
    el.exceptionSubmit.setAttribute('data-blocked', (!r8.available || labels.length === 0) ? '1' : '0');
    el.exceptionManageNote.hidden = r8.available;

    var list = r8.available ? r8.exceptions : [];
    el.exceptionCount.textContent = r8.available ? (list.length + ' active') : '—';

    var sig = JSON.stringify([r8.available, list]);
    if (sig === exceptionSig) { updateExceptionReplaceNote(); return; }
    exceptionSig = sig;
    el.exceptionList.textContent = '';
    exceptionRows = [];
    el.exceptionEmpty.hidden = !r8.available || list.length > 0;

    list.forEach(function (e) {
      var li = document.createElement('li');
      li.className = 'record-row';
      li.setAttribute('data-testid', 'exception-row');
      li.setAttribute('data-exc-id', e.id);

      var main = document.createElement('div');
      main.className = 'record-main';
      var strong = document.createElement('strong');
      strong.textContent = e.label;
      main.appendChild(strong);
      var det = document.createElement('span');
      det.textContent = ' · ' + serviceName(e.service) + ' allowed';
      main.appendChild(det);
      li.appendChild(main);

      var pill = document.createElement('span');
      pill.className = 'pill ' + (e.source === 'request' ? 'pending' : 'neutral');
      pill.textContent = e.source === 'request' ? 'from device request' : 'from admin';
      pill.setAttribute('data-testid', 'exception-source');
      li.appendChild(pill);

      var when = document.createElement('span');
      when.className = 'fine record-when';
      var expiresMs = parseIso(e.expiresAt);
      when.textContent = 'Expires ' + fmtTz(expiresMs, r8.timezone, true) + ' · ';
      var remaining = document.createElement('span');
      remaining.className = 'exc-remaining';
      remaining.setAttribute('data-testid', 'exception-remaining');
      when.appendChild(remaining);
      li.appendChild(when);

      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'danger small';
      btn.textContent = 'Cancel exception';
      btn.setAttribute('data-role', 'exception-cancel');
      btn.setAttribute('data-exc-id', e.id);
      btn.setAttribute('data-testid', 'exception-cancel-' + slug(e.id));
      btn.setAttribute('aria-label', 'Cancel the temporary allow for ' + serviceName(e.service) + ' on ' + e.label);
      btn.setAttribute('aria-pressed', 'false');
      if (exceptionCancelArm && exceptionCancelArm.id === e.id) setExceptionCancelArmed(btn, true);
      btn.addEventListener('click', function () { onExceptionCancel(btn, e.id); });
      li.appendChild(btn);

      el.exceptionList.appendChild(li);
      exceptionRows.push({ id: e.id, deadlineMs: expiresMs, remainingEl: remaining });
    });

    tickExceptions();
    updateExceptionReplaceNote();
  }

  function tickExceptions() {
    exceptionRows.forEach(function (row) {
      var remaining = row.deadlineMs - Date.now();
      if (isNaN(remaining)) { row.remainingEl.textContent = 'unknown expiry'; return; }
      if (remaining <= 0) { row.remainingEl.textContent = 'expiring…'; return; }
      var totalSecs = Math.floor(remaining / 1000);
      var mins = Math.floor(totalSecs / 60);
      var secs = totalSecs % 60;
      if (mins >= 60) row.remainingEl.textContent = 'in ' + Math.floor(mins / 60) + 'h ' + (mins % 60) + 'm';
      else if (mins > 0) row.remainingEl.textContent = 'in ' + mins + 'm ' + secs + 's';
      else row.remainingEl.textContent = 'in ' + secs + 's';
    });
  }

  function onExceptionCancel(btn, excId) {
    if (busy) return;
    if (!exceptionCancelArm || exceptionCancelArm.id !== excId) {
      if (exceptionCancelArm) {
        clearTimeout(exceptionCancelArm.timer);
        resetExceptionCancelButton(exceptionCancelArm.id);
      }
      exceptionCancelArm = {
        id: excId,
        button: btn,
        timer: setTimeout(function () {
          if (exceptionCancelArm && exceptionCancelArm.id === excId) {
            resetExceptionCancelButton(excId);
            exceptionCancelArm = null;
          }
        }, CONFIRM_WINDOW_MS)
      };
      setExceptionCancelArmed(btn, true);
      hideExceptionResults();
      return;
    }
    clearTimeout(exceptionCancelArm.timer);
    exceptionCancelArm = null;
    hideExceptionResults();
    performWrite('/api/exception/cancel', {
      id: excId,
      expectedVersion: current ? current.version : 0
    }, {
      rich: true,
      onSuccess: function (res, ok) {
        if (!ok) return;
        showResult(el.exceptionSuccess, 'Cancelled the temporary allow. The device falls back to schedule windows and the base policy immediately.');
      },
      onConflict: function (res) {
        showResult(el.exceptionError, 'Cancel rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.exceptionError, 'Cancel failed: ' + res.error);
      }
    });
  }

  function onExceptionSubmit(ev) {
    ev.preventDefault();
    hideExceptionResults();
    if (busy || !current) return;
    if (!r8.available) {
      showResult(el.exceptionError, 'Exceptions require the /api/manage state.');
      return;
    }
    var label = el.exceptionLabel.value;
    var dev = findDevice(label);
    if (!dev || dev.status === 'revoked') {
      showResult(el.exceptionError, 'Choose an active paired device.');
      return;
    }
    var service = el.exceptionService.value;
    var raw = String(el.exceptionMinutes.value || '').trim();
    var minutes = parseInt(raw, 10);
    if (!/^\d{1,3}$/.test(raw) || !(minutes >= MINUTES_MIN && minutes <= MINUTES_MAX)) {
      showResult(el.exceptionError, 'Duration must be a whole number of minutes from ' + MINUTES_MIN + ' to ' + MINUTES_MAX + '.');
      return;
    }
    performWrite('/api/exception', {
      label: label,
      service: service,
      minutes: minutes,
      expectedVersion: current.version
    }, {
      rich: true,
      onSuccess: function (res, ok) {
        if (!ok) return;
        var exc = null;
        r8.exceptions.forEach(function (e) {
          if (e.label === label && e.service === service) exc = e;
        });
        showResult(el.exceptionSuccess, 'Granted a temporary allow: ' + serviceName(service) + ' on ' + label +
          ' for ' + minutes + ' minute' + (minutes === 1 ? '' : 's') +
          (exc ? ' — active until ' + fmtTz(parseIso(exc.expiresAt), r8.timezone, true) + '.' : '.') +
          ' It overrides schedule windows and the base policy until then, then closes automatically.');
      },
      onConflict: function (res) {
        showResult(el.exceptionError, 'Exception rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.exceptionError, 'Exception failed: ' + res.error);
      }
    });
  }

  /* ── Requests ─────────────────────────────────────────────── */

  function hideRequestResults() {
    el.requestError.hidden = true; el.requestError.textContent = '';
    el.requestSuccess.hidden = true; el.requestSuccess.textContent = '';
  }

  function renderRequests() {
    el.requestManageNote.hidden = r8.available;
    var list = r8.available ? r8.requests.slice() : [];
    list.sort(function (a, b) {
      var ma = parseIso(a.createdAt), mb = parseIso(b.createdAt);
      if (isNaN(ma) && isNaN(mb)) return 0;
      if (isNaN(ma)) return 1;
      if (isNaN(mb)) return -1;
      return mb - ma;
    });
    var pending = list.filter(function (q) { return q.status === 'pending'; }).length;
    el.requestCount.textContent = r8.available ? (pending === 0 ? 'No pending' : pending + ' pending') : '—';

    var sig = JSON.stringify([r8.available, list]);
    if (sig === requestSig) return;
    requestSig = sig;
    el.requestList.textContent = '';
    el.requestEmpty.hidden = !r8.available || list.length > 0;

    list.forEach(function (q) {
      var li = document.createElement('li');
      li.className = 'record-row';
      li.setAttribute('data-testid', 'request-row');
      li.setAttribute('data-req-id', q.id);
      li.setAttribute('data-status', q.status);

      var main = document.createElement('div');
      main.className = 'record-main';
      var strong = document.createElement('strong');
      strong.textContent = q.label;
      main.appendChild(strong);
      var det = document.createElement('span');
      det.textContent = ' · ' + serviceName(q.service) + ' · ' + q.minutes + ' minute' + (q.minutes === 1 ? '' : 's');
      main.appendChild(det);
      li.appendChild(main);

      var pill = document.createElement('span');
      pill.className = 'pill ' + (q.status === 'approved' ? 'synced' : q.status === 'denied' ? 'revoked' : q.status === 'cancelled' ? 'neutral' : 'pending');
      pill.textContent = q.status;
      pill.setAttribute('data-testid', 'request-status');
      li.appendChild(pill);

      var when = document.createElement('span');
      when.className = 'fine record-when';
      when.textContent = 'requested ' + fmtDayStamp(parseIso(q.createdAt)) +
        (q.decidedAt ? ' · decided ' + fmtDayStamp(parseIso(q.decidedAt)) : '');
      li.appendChild(when);

      if (q.status === 'pending' && r8.available) {
        var approve = document.createElement('button');
        approve.type = 'button';
        approve.className = 'primary small';
        approve.textContent = 'Approve';
        approve.setAttribute('data-role', 'request-approve');
        approve.setAttribute('data-req-id', q.id);
        approve.setAttribute('data-testid', 'request-approve-' + slug(q.id));
        approve.setAttribute('aria-label', 'Approve the ' + serviceName(q.service) + ' request on ' + q.label);
        approve.addEventListener('click', function () { onDecide(q.id, 'approve'); });
        li.appendChild(approve);

        var deny = document.createElement('button');
        deny.type = 'button';
        deny.className = 'danger small';
        deny.textContent = 'Deny';
        deny.setAttribute('data-role', 'request-deny');
        deny.setAttribute('data-req-id', q.id);
        deny.setAttribute('data-testid', 'request-deny-' + slug(q.id));
        deny.setAttribute('aria-label', 'Deny the ' + serviceName(q.service) + ' request on ' + q.label);
        deny.addEventListener('click', function () { onDecide(q.id, 'deny'); });
        li.appendChild(deny);
      }

      el.requestList.appendChild(li);
    });
  }

  function onDecide(reqId, decision) {
    if (busy || !current) return;
    hideRequestResults();
    performWrite('/api/request/decide', {
      id: reqId,
      decision: decision,
      expectedVersion: current.version
    }, {
      rich: true,
      onSuccess: function (res, ok) {
        if (!ok) return;
        var q = null;
        r8.requests.forEach(function (x) { if (x.id === reqId) q = x; });
        var what = q ? ' (' + serviceName(q.service) + ' on ' + q.label + ')' : '';
        if (decision === 'approve') {
          showResult(el.requestSuccess, 'Approved the request' + what +
            ' — a temporary allow is now active and appears under Exceptions until it expires.');
        } else {
          showResult(el.requestSuccess, 'Denied the request' + what + ' — policy is unchanged.');
        }
      },
      onConflict: function (res) {
        showResult(el.requestError, 'Decision rejected: ' + res.error);
      },
      onError: function (res) {
        showResult(el.requestError, 'Decision failed: ' + res.error);
      }
    });
  }

  /* ── Audit ────────────────────────────────────────────────── */

  function renderAudit() {
    if (!el.auditList) return;
    el.auditManageNote.hidden = r8.available;
    var filter = (el.auditFilter.value || '').trim().toLowerCase();
    var entries = r8.available ? r8.audit : [];
    var filtered = entries.filter(function (a) {
      if (!filter) return true;
      var hay = [a.action, a.label || '', a.profileId ? profileName(a.profileId) : '', a.detail, a.id].join(' ').toLowerCase();
      return hay.indexOf(filter) >= 0;
    });
    var shown = filtered.slice(0, 200);
    el.auditCount.textContent = r8.available
      ? (filter ? 'showing ' + shown.length + ' of ' + filtered.length : entries.length + ' entries')
      : '—';
    el.auditEmpty.textContent = filter ? 'No audit entries match the filter.' : 'No audit entries yet.';

    var sig = JSON.stringify([r8.available, filter, entries]);
    if (sig === auditSig) return;
    auditSig = sig;
    el.auditList.textContent = '';
    el.auditEmpty.hidden = shown.length > 0;

    shown.forEach(function (a) {
      var li = document.createElement('li');
      li.className = 'record-row audit-row';
      li.setAttribute('data-testid', 'audit-entry');

      var when = document.createElement('span');
      when.className = 'fine audit-time';
      var ms = parseIso(a.at);
      when.textContent = isNaN(ms) ? a.at : fmtStamp(ms);
      li.appendChild(when);

      var act = document.createElement('span');
      act.className = 'audit-action';
      act.textContent = a.action;
      li.appendChild(act);

      var who = document.createElement('span');
      who.className = 'fine';
      who.textContent = (a.label ? a.label : '—') + (a.profileId ? ' · ' + profileName(a.profileId) : '');
      li.appendChild(who);

      var det = document.createElement('span');
      det.className = 'fine audit-detail';
      det.textContent = a.detail;
      li.appendChild(det);

      el.auditList.appendChild(li);
    });
  }

  /* ── Ticker ───────────────────────────────────────────────── */

  function tick() {
    if (current) {
      contactRows.forEach(function (row) {
        var dev = findDevice(row.label);
        if (dev) {
          row.device = dev;
          updateContactRow(row);
        }
      });
    }
    updateServerClock();
    if (window.tickHub && current && r8.available) window.tickHub(r8.serverMs + Date.now() - r8.pollClientMs);
    tickInvite();
    tickExceptions();
  }

  /* ── Wiring ───────────────────────────────────────────────── */

  function cacheEls() {
    el.connDot = $('conn-dot');
    el.connStatus = $('conn-status');
    el.persistenceBadge = $('persistence-badge');
    el.globalVersion = $('global-version');
    el.globalVersionPill = $('global-version-pill');
    el.cardPersistence = $('card-persistence');
    el.cardProfiles = $('card-profiles');
    el.cardDevices = $('card-devices');
    el.cardRequests = $('card-requests');
    el.cardExceptions = $('card-exceptions');
    el.cardSchedules = $('card-schedules');
    el.cardTimezone = $('card-timezone');
    el.cardServerTime = $('card-server-time');
    el.manageMissing = $('manage-missing');
    el.navBadgeRequests = $('nav-badge-requests');
    el.navBadgeExceptions = $('nav-badge-exceptions');
    el.mainnav = $('mainnav');
    el.effectiveDevice = $('effective-device');
    el.effectiveTz = $('effective-tz');
    el.effectiveBody = $('effective-body');
    el.effectiveRevision = $('effective-revision');
    el.effectiveDowntime = $('effective-downtime');
    el.effectiveServices = $('effective-services');
    el.effectiveNotes = $('effective-notes');
    el.effectiveJson = $('effective-json');
    el.effectiveEmpty = $('effective-empty');
    el.effectiveManageNote = $('effective-manage-note');
    el.inviteForm = $('invite-form');
    el.invitePlatform = $('invite-platform');
    el.inviteSubmit = $('invite-submit');
    el.inviteResult = $('invite-result');
    el.inviteCode = $('invite-code');
    el.inviteExpiry = $('invite-expiry');
    el.inviteError = $('invite-error');
    el.rosterBody = $('roster-body');
    el.rosterEmpty = $('roster-empty');
    el.rosterCount = $('roster-count');
    el.deviceError = $('device-error');
    el.deviceSuccess = $('device-success');
    el.profileCountPill = $('profile-count-pill');
    el.profileCreateForm = $('profile-create-form');
    el.profileCreateName = $('profile-create-name');
    el.profileCreateCopy = $('profile-create-copy');
    el.profileCreateSubmit = $('profile-create-submit');
    el.profileCreateHint = $('profile-create-hint');
    el.profileRenameWrap = $('profile-rename-wrap');
    el.renameProfileName = $('rename-profile-name');
    el.profileRenameForm = $('profile-rename-form');
    el.profileRenameName = $('profile-rename-name');
    el.profileRenameSubmit = $('profile-rename-submit');
    el.profileBuiltinNote = $('profile-builtin-note');
    el.profileManageError = $('profile-manage-error');
    el.profileManageSuccess = $('profile-manage-success');
    el.profileTabs = $('profile-tabs');
    el.profilePanel = $('profile-panel');
    el.profileName = $('profile-name');
    el.profileRevisionPill = $('profile-revision-pill');
    el.profileKindPill = $('profile-kind-pill');
    el.profileDevicesNote = $('profile-devices-note');
    el.policyNotice = $('policy-notice');
    el.policyNoticeText = $('policy-notice-text');
    el.adoptServer = $('adopt-server');
    el.publishForm = $('publish-form');
    el.startHour = $('start-hour');
    el.endHour = $('end-hour');
    el.windowPreview = $('window-preview');
    el.downtimeEnabled = $('downtime-enabled');
    el.publishSubmit = $('publish-submit');
    el.draftReset = $('draft-reset');
    el.draftIndicator = $('draft-indicator');
    el.publishError = $('publish-error');
    el.publishSuccess = $('publish-success');
    el.publishHint = $('publish-hint');
    el.policyPreview = $('policy-preview');
    el.previewBase = $('preview-base');
    el.historyList = $('history-list');
    el.historyEmpty = $('history-empty');
    el.historyResult = $('history-result');
    el.scheduleTz = $('schedule-tz');
    el.scheduleMeta = $('schedule-meta');
    el.scheduleProfile = $('schedule-profile');
    el.scheduleNotice = $('schedule-notice');
    el.scheduleNoticeText = $('schedule-notice-text');
    el.scheduleAdopt = $('schedule-adopt');
    el.scheduleWindows = $('schedule-windows');
    el.scheduleWindowsEmpty = $('schedule-windows-empty');
    el.scheduleAddWindow = $('schedule-add-window');
    el.scheduleAddHint = $('schedule-add-hint');
    el.scheduleHolidays = $('schedule-holidays');
    el.scheduleHolidaysEmpty = $('schedule-holidays-empty');
    el.scheduleHolidayAdd = $('schedule-holiday-add');
    el.scheduleHolidayHint = $('schedule-holiday-hint');
    el.scheduleSave = $('schedule-save');
    el.scheduleDiscard = $('schedule-discard');
    el.scheduleDraftIndicator = $('schedule-draft-indicator');
    el.scheduleError = $('schedule-error');
    el.scheduleSuccess = $('schedule-success');
    el.scheduleHint = $('schedule-hint');
    el.scheduleManageNote = $('schedule-manage-note');
    el.exceptionForm = $('exception-form');
    el.exceptionLabel = $('exception-label');
    el.exceptionService = $('exception-service');
    el.exceptionMinutes = $('exception-minutes');
    el.exceptionReplaceNote = $('exception-replace-note');
    el.exceptionSubmit = $('exception-submit');
    el.exceptionError = $('exception-error');
    el.exceptionSuccess = $('exception-success');
    el.exceptionManageNote = $('exception-manage-note');
    el.exceptionCount = $('exception-count');
    el.exceptionList = $('exception-list');
    el.exceptionEmpty = $('exception-empty');
    el.requestCount = $('request-count');
    el.requestList = $('request-list');
    el.requestEmpty = $('request-empty');
    el.requestError = $('request-error');
    el.requestSuccess = $('request-success');
    el.requestManageNote = $('request-manage-note');
    el.auditCount = $('audit-count');
    el.auditFilter = $('audit-filter');
    el.auditList = $('audit-list');
    el.auditEmpty = $('audit-empty');
    el.auditManageNote = $('audit-manage-note');
  }

  // Add-on panels share the validated snapshot and the draft/write lifecycle.
  function readPanel(method, path, body) {
    return request(method, path, body).then(function (res) {
      if (!res.ok) throw new Error(res.error || 'Request failed');
      return res.data;
    });
  }

  function writePanel(path, body) {
    return new Promise(function (resolve, reject) {
      if (!current || busy) return reject(new Error('Wait for the current operation to finish.'));
      function fail(res) { reject(new Error(res.error || 'Request rejected')); }
      performWrite(path, body, {
        rich: true,
        onSuccess: function (res, applied) {
          if (!applied) return reject(new Error('Refresh to check the saved state.'));
          resolve(current);
        },
        onConflict: fail, onError: fail
      });
    });
  }

  window.KF9 = {
    state: function () { return current; },
    lang: function () { return window.KF9Lang ? window.KF9Lang() : 'en'; },
    get: function (path) { return readPanel('GET', path); },
    post: function (path, body) { return readPanel('POST', path, body); },
    write: writePanel,
    draft: function () {
      var pid = scheduleProfileId;
      var d = schedDrafts[pid] || getServerSchedule(pid);
      if (!d) return null;
      return {profileId:pid, windows:cloneWindows(d.windows), holidays:d.holidays.slice()};
    },
    editSchedule: function (windows, holidays) {
      if (!current || busy || !getServerSchedule(scheduleProfileId)) return false;
      var d = ensureSchedDraft(scheduleProfileId);
      d.windows = cloneWindows(windows);
      d.holidays = holidays.slice();
      scheduleRowSig = null;
      markScheduleEdited();
      renderSchedule();
      return true;
    }
  };

  function renderR9() {
    if (!current || !r8.available) return;
    if (window.renderPlanner) window.renderPlanner();
    if (window.renderTools) window.renderTools();
  }
  window.addEventListener('kidfw-language', renderR9);

  function focus10(id) {
    var node = $(id);
    if (!node) return;
    for (var p = node.parentElement; p; p = p.parentElement) {
      if (p.tagName === 'DETAILS') p.open = true;
    }
    if (node.tabIndex < 0) node.tabIndex = -1;
    node.focus({preventScroll:true});
    node.scrollIntoView({block:'start'});
  }

  window.KF10 = {
    go: function (section, id) {
      if (SECTIONS.indexOf(section) < 0) return;
      activateSection(section);
      focus10(id && $(id) ? id : 'section-' + section);
    },
    chooseProfile: function (id) {
      if (!current || !findProfile(id)) return;
      activateProfile(id); window.KF10.go('profiles', 'h-policy');
    },
    schedule: function (id) {
      if (!current || !findProfile(id)) return;
      el.scheduleProfile.value = id;
      onScheduleProfileChange(); window.KF10.go('schedules', 'schedule-profile');
    }
  };
  function renderExperience() {
    if (window.renderHub) window.renderHub(current, connected10);
    if (current && window.renderCompare) window.renderCompare(findProfile(activeProfileId), connected10);
    renderRestore();
  }
  window.addEventListener('kidfw-language', renderExperience);

  function init() {
    var languageButtons = document.querySelectorAll('#language-switch [data-lang]');
    function syncLanguageButtons() {
      languageButtons.forEach(function (button) {
        button.setAttribute('aria-pressed', String(button.dataset.lang === window.KF9.lang()));
      });
    }
    languageButtons.forEach(function (button) {
      button.addEventListener('click', function () {
        if (window.KF9Lang) window.KF9Lang.set(button.dataset.lang);
      });
    });
    window.addEventListener('kidfw-language', syncLanguageButtons);
    syncLanguageButtons();
    cacheEls();
    $('restore-apply').addEventListener('click', applyRestore);
    $('restore-cancel').addEventListener('click', function () {
      var btn = restoreArm && restoreArm.button;
      disarmRestore();
      if (btn && btn.isConnected) btn.focus();
    });
    $('policy-compare').addEventListener('change', disarmRestore);
    $('policy-compare').addEventListener('click', function (e) {
      if (e.target.closest('button')) disarmRestore();
    });
    buildHourOptions();

    el.mainnav.addEventListener('click', onNavClick);
    el.mainnav.addEventListener('keydown', onNavKeydown);
    var initial = (location.hash || '').replace('#', '');
    activateSection(SECTIONS.indexOf(initial) >= 0 ? initial : 'overview');

    el.inviteForm.addEventListener('submit', onInviteSubmit);
    el.inviteForm.addEventListener('change', updateInvitePlatform);

    el.publishForm.addEventListener('submit', onPublishSubmit);
    el.publishForm.addEventListener('input', markDirty);
    el.publishForm.addEventListener('change', markDirty);
    el.draftReset.addEventListener('click', function () {
      delete drafts[activeProfileId];
      var p = findProfile(activeProfileId);
      if (p) buildFormFromPolicy(p.policy);
      hideError();
      hideSuccess();
    });
    el.adoptServer.addEventListener('click', function () {
      delete drafts[activeProfileId];
      var p = findProfile(activeProfileId);
      if (p) buildFormFromPolicy(p.policy);
      hideNotice();
    });
    el.profileTabs.addEventListener('keydown', onTabKeydown);

    el.profileCreateForm.addEventListener('submit', onProfileCreateSubmit);
    el.profileRenameForm.addEventListener('submit', onProfileRenameSubmit);

    el.scheduleProfile.addEventListener('change', onScheduleProfileChange);
    el.scheduleAddWindow.addEventListener('click', onScheduleAddWindow);
    el.scheduleHolidayAdd.addEventListener('click', onScheduleAddHoliday);
    el.scheduleSave.addEventListener('click', onScheduleSave);
    el.scheduleDiscard.addEventListener('click', onScheduleDiscard);
    el.scheduleAdopt.addEventListener('click', onScheduleAdopt);

    el.exceptionForm.addEventListener('submit', onExceptionSubmit);
    el.exceptionLabel.addEventListener('change', updateExceptionReplaceNote);
    el.exceptionService.addEventListener('change', updateExceptionReplaceNote);

    el.effectiveDevice.addEventListener('change', renderEffective);

    el.auditFilter.addEventListener('input', renderAudit);

    setConn('warn', 'Connecting…');
    pollState();
    pollTimer = setInterval(pollState, POLL_MS);
    tickTimer = setInterval(tick, TICK_MS);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
