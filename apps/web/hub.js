/* hub.js — family hub: dashboard metrics, focused parent shortcuts,
 * guided onboarding and nuanced device health for #family-hub on Overview.
 * Owns only this file and hub.css. Bilingual strings live here because the
 * container is data-localized. Read-only: navigation uses the shared
 * window.KF10 API. No storage, no network, no innerHTML, no eval, no
 * external resources. app.js calls window.renderHub(state, connected) on
 * apply, poll failure and language change (state may be null at startup),
 * and window.tickHub(serverMs) every second (server-estimated UTC ms). */
(function () {
  'use strict';

  var STALE_MS = 30000;   // "no recent contact" window
  var SKEW_MS = 5000;     // small clock skew tolerance for future ACKs
  var STEP_KEYS = ['pair', 'ack', 'policy', 'schedule'];
  var METRIC_KEYS = ['devices', 'requests', 'exceptions', 'profiles', 'windows', 'version'];
  var ACTION_KEYS = ['pair', 'requests', 'exception', 'profiles', 'schedules', 'audit'];
  var HEALTH_ORDER = { never: 0, behind: 1, stale: 2, fresh: 3, revoked: 4, legacy: 5 };
  var STEP_GO = { pair: ['devices', 'invite-form'], ack: ['devices', 'h-roster'], policy: ['profiles', 'h-policy'], schedule: ['schedules', 'schedule-profile'] };
  var ACTION_GO = { pair: ['devices', 'invite-form'], requests: ['requests', 'request-list'], exception: ['exceptions', 'exception-form'], profiles: ['profiles', 'h-policy'], schedules: ['schedules', 'schedule-profile'], audit: ['audit', 'audit-filter'] };

  var TEXT = {
    en: {
      eyebrow: 'Family hub', title: 'Dashboard', guide: 'Show setup guide', waiting: 'Connecting to the console…',
      onboardTitle: 'Set up the family console', dismiss: 'Hide guide',
      progress: function (a, b) { return a + ' of ' + b + ' steps done'; },
      complete: 'Setup complete. Try the policy simulator or review the audit log.',
      srDone: 'done', srCurrent: 'current step', srTodo: 'not started',
      stepPair: ['Pair a lab device', 'Create an invite code and pair one of the seven synthetic devices.', 'Pair a device'],
      stepAck: ['Wait for the first check-in', 'A device becomes synced once it acknowledges its policy revision.', 'View devices'],
      stepPolicy: ['Set your rules', 'Edit a profile and publish it, or restore history — every change stores a new revision.', 'Open profiles'],
      stepSchedule: ['Add a schedule window', 'Optional windows such as study time or bedtime override the base policy on matching days.', 'Open schedules'],
      metricsH: 'At a glance', mDevices: 'Paired devices', mSynced: 'synced', mRequests: 'Pending requests',
      mExceptions: 'Active exceptions', mProfiles: 'Profiles', mWindows: 'Schedule windows', mVersion: 'Global version',
      actionsH: 'Quick actions', aPair: 'Pair a device', aRequests: 'Review requests', aException: 'Grant an exception',
      aProfiles: 'Manage profiles', aSchedules: 'Set a schedule', aAudit: 'View audit',
      aRequestsAria: function (n) { return 'Review ' + n + ' pending requests'; },
      healthH: 'Device health',
      offline: 'Console offline — the health list reflects the last state received from the server.',
      legacy: 'Sync timing needs the /api/manage state, so last known pairing status is shown instead.',
      healthEmpty: 'No devices yet — pair one to see its health here.',
      badgeNever: 'Not synced yet', badgeBehind: 'Update pending', badgeStale: 'No recent contact',
      badgeFresh: 'Synced', badgeRevoked: 'Revoked', badgeLegacy: 'Paired',
      noteNever: 'Paired but never checked in. It moves to synced once it acknowledges its revision.',
      noteBehind: function (r) { return 'Revision r' + r + ' is not acknowledged yet — the device receives it on its next sync.'; },
      noteStale: 'Last sync was over 30 seconds ago. The device may be online with auto-sync off.',
      noteFresh: 'Acknowledged its revision and checked in recently.',
      noteRevoked: 'Pairing ended. Use a new code to start again on Home.',
      noteLegacy: 'Last known pairing status — sync timing needs /api/manage.',
      ageNever: 'never checked in', agePre: 'checked in ', open: 'Open', pairAgain: 'Pair again',
      openAria: function (label) { return 'Open ' + label + ' in the device roster'; },
      pairAria: function (label) { return 'Pair ' + label + ' again with a fresh code'; }
    },
    vi: {
      eyebrow: 'Trung tâm gia đình', title: 'Bảng điều khiển', guide: 'Hiện hướng dẫn thiết lập', waiting: 'Đang kết nối với máy chủ…',
      onboardTitle: 'Thiết lập ban đầu', dismiss: 'Ẩn hướng dẫn',
      progress: function (a, b) { return 'Đã hoàn thành ' + a + '/' + b + ' bước'; },
      complete: 'Đã thiết lập xong. Bạn có thể thử mô phỏng quy tắc hoặc xem nhật ký.',
      srDone: 'đã xong', srCurrent: 'bước hiện tại', srTodo: 'chưa làm',
      stepPair: ['Ghép nối thiết bị mẫu', 'Tạo mã mời và ghép nối một trong bảy thiết bị mô phỏng.', 'Ghép nối thiết bị'],
      stepAck: ['Đồng bộ lần đầu', 'Mở ứng dụng và nhấn Đồng bộ ngay để nhận bộ quy tắc đầu tiên.', 'Xem thiết bị'],
      stepPolicy: ['Chọn quy tắc', 'Chỉnh sửa và lưu quy tắc của một hồ sơ. Bạn có thể khôi phục phiên bản cũ.', 'Mở hồ sơ'],
      stepSchedule: ['Đặt khung giờ', 'Chọn giờ học hoặc giờ ngủ cho từng ngày trong tuần.', 'Mở lịch trình'],
      metricsH: 'Tổng quan nhanh', mDevices: 'Thiết bị đã ghép', mSynced: 'đã đồng bộ', mRequests: 'Yêu cầu đang chờ',
      mExceptions: 'Ngoại lệ đang bật', mProfiles: 'Hồ sơ', mWindows: 'Khung giờ', mVersion: 'Phiên bản toàn cục',
      actionsH: 'Thao tác nhanh', aPair: 'Ghép nối thiết bị', aRequests: 'Xem yêu cầu', aException: 'Cấp ngoại lệ',
      aProfiles: 'Quản lý hồ sơ', aSchedules: 'Thiết lập lịch trình', aAudit: 'Xem nhật ký',
      aRequestsAria: function (n) { return 'Xem ' + n + ' yêu cầu đang chờ'; },
      healthH: 'Tình trạng thiết bị',
      offline: 'Không kết nối được với máy chủ. Đây là trạng thái gần nhất đã nhận được.',
      legacy: 'Thời điểm đồng bộ cần trạng thái /api/manage, nên chỉ hiển thị trạng thái ghép nối cuối.',
      healthEmpty: 'Chưa có thiết bị — ghép nối một thiết bị để xem tình trạng tại đây.',
      badgeNever: 'Chưa đồng bộ', badgeBehind: 'Chờ cập nhật', badgeStale: 'Lâu chưa đồng bộ',
      badgeFresh: 'Đã đồng bộ', badgeRevoked: 'Đã thu hồi', badgeLegacy: 'Đã ghép nối',
      noteNever: 'Đã ghép nối. Hãy mở ứng dụng và nhấn Đồng bộ ngay.',
      noteBehind: function (r) { return 'Phiên bản r' + r + ' chưa được xác nhận — thiết bị sẽ nhận trong lần đồng bộ kế tiếp.'; },
      noteStale: 'Đã hơn 30 giây kể từ lần đồng bộ cuối. Thiết bị vẫn có thể trực tuyến nếu tắt tự động đồng bộ.',
      noteFresh: 'Thiết bị vừa xác nhận phiên bản mới nhất.',
      noteRevoked: 'Đã hủy ghép nối. Dùng mã mới để bắt đầu lại với hồ sơ Home.',
      noteLegacy: 'Trạng thái ghép nối cuối — thời điểm đồng bộ cần /api/manage.',
      ageNever: 'chưa đồng bộ', agePre: 'đồng bộ ', open: 'Mở', pairAgain: 'Ghép nối lại',
      openAria: function (label) { return 'Mở ' + label + ' trong danh sách thiết bị'; },
      pairAria: function (label) { return 'Ghép nối lại ' + label + ' bằng mã mới'; }
    }
  };

  function lang() {
    try {
      if (window.KF9 && typeof window.KF9.lang === 'function') return window.KF9.lang() === 'vi' ? 'vi' : 'en';
      if (typeof window.KF9Lang === 'function') return window.KF9Lang() === 'vi' ? 'vi' : 'en';
    } catch (e) { /* fall through to en */ }
    return 'en';
  }
  function T() { return TEXT[lang()]; }
  function $(id) { return document.getElementById(id); }
  function mk(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function parseIso(v) {
    if (typeof v !== 'string') return NaN;
    var ms = Date.parse(v);
    return isNaN(ms) ? NaN : ms;
  }
  function arr(v) { return Array.isArray(v) ? v : []; }
  function fmtAge(ms) {
    var vi = lang() === 'vi';
    if (!(ms >= 0)) return vi ? 'vừa xong' : 'just now';
    var s = Math.floor(ms / 1000);
    if (s < 60) return vi ? s + ' giây trước' : s + 's ago';
    var m = Math.floor(s / 60);
    if (m < 60) return vi ? m + ' phút trước' : m + 'm ago';
    var h = Math.floor(m / 60);
    if (h < 24) return vi ? h + ' giờ trước' : h + 'h ago';
    return Math.floor(h / 24) + (vi ? ' ngày trước' : 'd ago');
  }
  function ageText(syncMs, nowMs) {
    var t = T();
    return isNaN(syncMs) ? t.ageNever : t.agePre + fmtAge(nowMs - syncMs);
  }
  function go(tab, id) {
    if (window.KF10 && typeof window.KF10.go === 'function') { window.KF10.go(tab, id); return; }
    var btn = $('navtab-' + tab);
    if (btn) btn.click();
    var n = id ? $(id) : null;
    if (n) {
      if (n.tabIndex < 0) n.tabIndex = -1;
      n.focus();
      if (n.scrollIntoView) n.scrollIntoView({ block: 'start' });
    }
  }
  function focusNode(n) {
    if (!n) return;
    if (n.tabIndex < 0) n.tabIndex = -1;
    n.focus();
    if (n.scrollIntoView) n.scrollIntoView({ block: 'center' });
  }

  /* Module state — in-memory only, no storage */
  var root = null, bodyEl = null, built = false;
  var lastState = null, lastConn = false;
  var guideHidden = false;
  var serverMs = 0, baseServerMs = NaN, baseClientMs = 0, lastAgoSec = -1;
  var refs = {}, metricEls = {}, actionEls = {}, stepEls = {};
  var healthRows = [];
  var healthSig = '';

  function estNow() {
    if (serverMs > 0) return serverMs;
    if (!isNaN(baseServerMs)) return baseServerMs + (Date.now() - baseClientMs);
    return Date.now();
  }
  function ensureRoot() {
    if (root && document.body.contains(root)) return true;
    root = $('family-hub');
    if (!root) {
      var sim = $('lab-simulator');
      if (!sim || !sim.parentNode) return false;
      root = mk('div');
      root.id = 'family-hub';
      sim.parentNode.insertBefore(root, sim);
    }
    root.setAttribute('data-localized', 'true');
    return true;
  }

  /* One-time skeleton; later renders only touch text and visibility */
  function buildSkeleton() {
    var t = T();
    root.textContent = '';
    root.setAttribute('role', 'region');
    root.setAttribute('aria-labelledby', 'hub-title');

    var head = mk('div', 'hub-head');
    var headText = mk('div');
    refs.eyebrow = mk('p', 'eyebrow hub-eyebrow', t.eyebrow);
    refs.title = mk('h2', 'hub-title', t.title);
    refs.title.id = 'hub-title'; refs.title.setAttribute('data-testid', 'hub-title');
    headText.appendChild(refs.eyebrow); headText.appendChild(refs.title);
    refs.guide = mk('button', 'hub-guide', t.guide);
    refs.guide.type = 'button'; refs.guide.hidden = true;
    refs.guide.setAttribute('data-testid', 'hub-guide-toggle');
    refs.guide.addEventListener('click', function () { guideHidden = false; renderAll(); refs.dismiss.focus(); });
    head.appendChild(headText); head.appendChild(refs.guide);
    root.appendChild(head);

    refs.waiting = mk('p', 'hub-waiting', t.waiting);
    refs.waiting.setAttribute('data-testid', 'hub-waiting'); refs.waiting.hidden = true;
    root.appendChild(refs.waiting);

    bodyEl = mk('div', 'hub-body'); bodyEl.hidden = true;
    root.appendChild(bodyEl);

    refs.onboard = mk('section', 'hub-card hub-onboard');
    refs.onboard.setAttribute('data-testid', 'hub-onboarding');
    refs.onboard.setAttribute('aria-labelledby', 'hub-onboard-h');
    var obHead = mk('div', 'hub-onboard-head');
    refs.onboardH = mk('h3', 'hub-onboard-h', t.onboardTitle);
    refs.onboardH.id = 'hub-onboard-h';
    refs.dismiss = mk('button', 'hub-dismiss', t.dismiss);
    refs.dismiss.type = 'button'; refs.dismiss.setAttribute('data-testid', 'hub-onboard-dismiss');
    refs.dismiss.addEventListener('click', function () { guideHidden = true; renderAll(); refs.guide.focus(); });
    obHead.appendChild(refs.onboardH); obHead.appendChild(refs.dismiss);
    refs.onboard.appendChild(obHead);
    refs.progressText = mk('p', 'hub-progress', '');
    refs.progressText.setAttribute('data-testid', 'hub-onboard-progress');
    refs.onboard.appendChild(refs.progressText);
    refs.bar = mk('div', 'hub-bar');
    refs.bar.setAttribute('role', 'progressbar');
    refs.bar.setAttribute('aria-valuemin', '0'); refs.bar.setAttribute('aria-valuemax', String(STEP_KEYS.length));
    refs.bar.setAttribute('aria-valuenow', '0');
    refs.barFill = mk('div', 'hub-bar-fill');
    refs.bar.appendChild(refs.barFill);
    refs.onboard.appendChild(refs.bar);
    refs.steps = mk('ol', 'hub-steps');
    refs.steps.setAttribute('data-testid', 'hub-steps');
    STEP_KEYS.forEach(function (key) {
      var li = mk('li', 'hub-step');
      li.setAttribute('data-testid', 'hub-step-' + key);
      var mark = mk('span', 'hub-step-mark', ''); mark.setAttribute('aria-hidden', 'true');
      var sr = mk('span', 'visually-hidden', '');
      var box = mk('div', 'hub-step-box');
      var title = mk('strong', 'hub-step-title', '');
      var desc = mk('p', 'hub-step-desc', '');
      var act = mk('button', 'hub-step-action', '');
      act.type = 'button'; act.setAttribute('data-testid', 'hub-step-action-' + key);
      act.addEventListener('click', function () { go.apply(null, STEP_GO[key]); });
      box.appendChild(title); box.appendChild(desc); box.appendChild(act);
      li.appendChild(mark); li.appendChild(sr); li.appendChild(box);
      refs.steps.appendChild(li);
      stepEls[key] = { li: li, mark: mark, sr: sr, title: title, desc: desc, act: act };
    });
    refs.onboard.appendChild(refs.steps);
    refs.complete = mk('p', 'hub-complete', t.complete);
    refs.complete.setAttribute('data-testid', 'hub-onboard-complete'); refs.complete.hidden = true;
    refs.onboard.appendChild(refs.complete);
    bodyEl.appendChild(refs.onboard);

    var grid = mk('div', 'hub-grid');

    var mcard = mk('section', 'hub-card');
    mcard.setAttribute('data-testid', 'hub-metrics'); mcard.setAttribute('aria-labelledby', 'hub-metrics-h');
    refs.metricsH = mk('h3', 'hub-card-h', t.metricsH);
    refs.metricsH.id = 'hub-metrics-h';
    mcard.appendChild(refs.metricsH);
    var mUl = mk('ul', 'hub-metrics');
    METRIC_KEYS.forEach(function (key) {
      var li = mk('li', 'hub-metric');
      li.setAttribute('data-testid', 'hub-metric-' + key);
      var val = mk('span', 'hub-metric-value', '—'); val.setAttribute('data-hub', 'value');
      var lab = mk('span', 'hub-metric-label', '');
      var sub = mk('span', 'hub-metric-sub', ''); sub.hidden = true;
      li.appendChild(val); li.appendChild(lab); li.appendChild(sub);
      mUl.appendChild(li);
      metricEls[key] = { val: val, lab: lab, sub: sub };
    });
    mcard.appendChild(mUl);
    grid.appendChild(mcard);

    var acard = mk('section', 'hub-card');
    acard.setAttribute('data-testid', 'hub-actions'); acard.setAttribute('aria-labelledby', 'hub-actions-h');
    refs.actionsH = mk('h3', 'hub-card-h', t.actionsH);
    refs.actionsH.id = 'hub-actions-h';
    acard.appendChild(refs.actionsH);
    var aWrap = mk('div', 'hub-action-wrap');
    ACTION_KEYS.forEach(function (key) {
      var b = mk('button', 'hub-action');
      b.type = 'button'; b.setAttribute('data-testid', 'hub-action-' + key);
      var lab = mk('span', 'hub-action-label', '');
      var cnt = mk('span', 'hub-count', ''); cnt.hidden = true;
      b.appendChild(lab); b.appendChild(cnt);
      b.addEventListener('click', function () { go.apply(null, ACTION_GO[key]); });
      aWrap.appendChild(b);
      actionEls[key] = { b: b, lab: lab, cnt: cnt };
    });
    acard.appendChild(aWrap);
    grid.appendChild(acard);
    bodyEl.appendChild(grid);

    var hcard = mk('section', 'hub-card');
    hcard.setAttribute('data-testid', 'hub-health'); hcard.setAttribute('aria-labelledby', 'hub-health-h');
    refs.healthH = mk('h3', 'hub-card-h', t.healthH);
    refs.healthH.id = 'hub-health-h';
    hcard.appendChild(refs.healthH);
    refs.offline = mk('p', 'hub-offline', '');
    refs.offline.setAttribute('data-testid', 'hub-health-offline'); refs.offline.setAttribute('role', 'status');
    refs.offline.hidden = true;
    hcard.appendChild(refs.offline);
    refs.legacy = mk('p', 'hub-fine', '');
    refs.legacy.setAttribute('data-testid', 'hub-health-legacy'); refs.legacy.hidden = true;
    hcard.appendChild(refs.legacy);
    refs.healthList = mk('ul', 'hub-health-list');
    refs.healthList.setAttribute('data-testid', 'hub-health-list');
    hcard.appendChild(refs.healthList);
    refs.healthEmpty = mk('p', 'hub-empty-note', '');
    refs.healthEmpty.setAttribute('data-testid', 'hub-health-empty'); refs.healthEmpty.hidden = true;
    hcard.appendChild(refs.healthEmpty);
    bodyEl.appendChild(hcard);

    built = true;
  }

  /* Derived data */
  function counts(state) {
    var devices = arr(state.devices);
    var active = 0, synced = 0;
    devices.forEach(function (d) {
      if (d.status !== 'revoked') active++;
      if (d.status === 'synced') synced++;
    });
    var rich = typeof state.now === 'string' && Array.isArray(state.requests);
    var pending = 0, exceptions = 0, windows = 0;
    if (rich) {
      arr(state.requests).forEach(function (r) { if (r.status === 'pending') pending++; });
      exceptions = arr(state.exceptions).length;
      var sch = state.schedules || {};
      Object.keys(sch).forEach(function (pid) { windows += arr(sch[pid] && sch[pid].windows).length; });
    }
    return {
      devices: devices, active: active, synced: synced, rich: rich,
      requests: rich ? pending : null, exceptions: rich ? exceptions : null,
      profiles: rich ? arr(state.profiles).length : null,
      windows: rich ? windows : null,
      version: typeof state.version === 'number' ? state.version : null
    };
  }
  function stepState(state, c) {
    var profiles = arr(state.profiles);
    var shaped = profiles.some(function (p) { return arr(p.history).length > 1; });
    var sch = state.schedules || {};
    var anyWindow = profiles.some(function (p) { return arr(sch[p.id] && sch[p.id].windows).length > 0; });
    return { pair: c.active > 0, ack: c.devices.some(function (d) { return d.status !== 'revoked' && d.lastRevision > 0 && !!d.lastSyncAt; }), policy: shaped, schedule: anyWindow };
  }
  function classify(d, nowMs, rich) {
    if (d.status === 'revoked') return 'revoked';
    if (!rich) return 'legacy';
    var sync = parseIso(d.lastSyncAt);
    if (isNaN(sync) || !(d.lastRevision > 0)) return 'never';
    if (typeof d.targetRevision === 'number' && d.targetRevision > d.lastRevision) return 'behind';
    var age = nowMs - sync;
    return (age <= STALE_MS && age >= -SKEW_MS) ? 'fresh' : 'stale';
  }
  function openDevice(label, revoked) {
    var safe = String(label).replace(/[^A-Za-z0-9 _-]/g, '');
    go('devices', revoked ? 'invite-form' : 'h-roster');
    if (revoked) return;
    focusNode(document.querySelector('#roster-body tr[data-label="' + safe + '"]'));
  }

  /* Region renders — text and visibility updates only */
  function setNum(ref, n, label) {
    ref.val.textContent = n == null ? '—' : String(n);
    ref.lab.textContent = label;
    ref.sub.hidden = true;
  }
  function renderMetrics(c) {
    var t = T(), m = metricEls;
    refs.metricsH.textContent = t.metricsH;
    m.devices.val.textContent = String(c.active);
    m.devices.lab.textContent = t.mDevices;
    m.devices.sub.hidden = false;
    m.devices.sub.textContent = c.synced + ' ' + t.mSynced;
    setNum(m.requests, c.requests, t.mRequests);
    setNum(m.exceptions, c.exceptions, t.mExceptions);
    setNum(m.profiles, c.profiles, t.mProfiles);
    setNum(m.windows, c.windows, t.mWindows);
    m.version.val.textContent = c.version == null ? '—' : 'v' + c.version;
    m.version.lab.textContent = t.mVersion;
    m.version.sub.hidden = true;
  }
  function renderActions(c) {
    var t = T(), a = actionEls;
    refs.actionsH.textContent = t.actionsH;
    a.pair.lab.textContent = t.aPair; a.pair.b.hidden = false;
    a.requests.lab.textContent = t.aRequests;
    a.requests.cnt.hidden = c.requests == null;
    a.requests.cnt.textContent = c.requests == null ? '' : String(c.requests);
    a.requests.b.setAttribute('aria-label', c.requests == null ? t.aRequests : t.aRequestsAria(c.requests));
    a.requests.b.classList.toggle('hub-primary', c.requests > 0);
    a.exception.lab.textContent = t.aException;
    a.profiles.lab.textContent = t.aProfiles;
    a.schedules.lab.textContent = t.aSchedules;
    a.audit.lab.textContent = t.aAudit;
    a.requests.b.hidden = !c.rich; a.exception.b.hidden = !c.rich;
    a.profiles.b.hidden = !c.rich; a.schedules.b.hidden = !c.rich; a.audit.b.hidden = !c.rich;
  }
  function renderOnboard(state, c) {
    var t = T();
    refs.onboardH.textContent = t.onboardTitle;
    refs.dismiss.textContent = t.dismiss;
    var done = stepState(state, c);
    var doneCount = 0;
    STEP_KEYS.forEach(function (k) { if (done[k]) doneCount++; });
    refs.progressText.textContent = t.progress(doneCount, STEP_KEYS.length);
    refs.barFill.style.width = Math.round(100 * doneCount / STEP_KEYS.length) + '%';
    refs.bar.setAttribute('aria-valuenow', String(doneCount));
    refs.bar.setAttribute('aria-valuetext', t.progress(doneCount, STEP_KEYS.length));
    var currentFound = false;
    STEP_KEYS.forEach(function (key) {
      var e = stepEls[key];
      var spec = t['step' + key.charAt(0).toUpperCase() + key.slice(1)];
      e.title.textContent = spec[0];
      e.desc.textContent = spec[1];
      e.act.textContent = spec[2];
      var isDone = done[key];
      var isCurrent = !isDone && !currentFound;
      if (isCurrent) currentFound = true;
      e.li.setAttribute('data-done', String(isDone));
      e.li.setAttribute('data-current', String(isCurrent));
      e.li.classList.toggle('hub-step-done', isDone);
      e.li.classList.toggle('hub-step-current', isCurrent);
      e.mark.textContent = isDone ? '✓' : isCurrent ? '●' : '○';
      e.sr.textContent = isDone ? t.srDone : isCurrent ? t.srCurrent : t.srTodo;
      e.act.hidden = !isCurrent;
    });
    refs.complete.textContent = t.complete;
    refs.complete.hidden = doneCount < STEP_KEYS.length;
  }
  function badgeText(kind, t) {
    var map = { never: t.badgeNever, behind: t.badgeBehind, stale: t.badgeStale, fresh: t.badgeFresh, revoked: t.badgeRevoked };
    return map[kind] || t.badgeLegacy;
  }
  function noteText(kind, d, t) {
    if (kind === 'behind') {
      var rev = typeof d.targetRevision === 'number' ? d.targetRevision : d.lastRevision;
      return t.noteBehind(rev);
    }
    var map = { never: t.noteNever, stale: t.noteStale, fresh: t.noteFresh, revoked: t.noteRevoked };
    return map[kind] || t.noteLegacy;
  }
  function updateAges() {
    var now = estNow();
    healthRows.forEach(function (row) {
      var text = ageText(row.sync, now);
      if (row.ageEl.textContent !== text) row.ageEl.textContent = text;
    });
  }

  function renderHealth(c) {
    var t = T();
    refs.healthH.textContent = t.healthH;
    refs.offline.textContent = t.offline;
    refs.offline.hidden = lastConn;
    refs.legacy.textContent = t.legacy;
    refs.legacy.hidden = c.rich;

    var now = estNow();
    var rows = c.devices.map(function (d) { return { d: d, kind: classify(d, now, c.rich) }; });
    rows.sort(function (x, y) {
      var o = HEALTH_ORDER[x.kind] - HEALTH_ORDER[y.kind];
      return o !== 0 ? o : String(x.d.label).localeCompare(String(y.d.label));
    });
    refs.healthEmpty.hidden = rows.length > 0;
    refs.healthEmpty.textContent = t.healthEmpty;
    refs.healthList.hidden = rows.length === 0;

    var sig = lang() + '|' + (lastConn ? '1' : '0') + '|' + rows.map(function (r) {
      return r.d.label + ':' + r.kind + ':' + r.d.lastRevision + ':' + r.d.targetRevision + ':' + r.d.lastSyncAt;
    }).join(';');
    if (sig === healthSig) { updateAges(); return; }
    healthSig = sig;

    var focusRow = document.activeElement && document.activeElement.closest('[data-testid="hub-health-row"]');
    var focusedLabel = focusRow && focusRow.getAttribute('data-label');
    refs.healthList.textContent = '';
    healthRows = [];
    rows.forEach(function (r) {
      var d = r.d, kind = r.kind;
      var li = mk('li', 'hub-health-row');
      li.setAttribute('data-testid', 'hub-health-row');
      li.setAttribute('data-label', String(d.label)); li.setAttribute('data-health', kind);
      var top = mk('div', 'hub-health-top');
      top.appendChild(mk('strong', 'hub-health-name', String(d.label)));
      var plat = d.platform === 'ios' ? 'iOS' : d.platform === 'android' ? 'Android' : '';
      if (plat) top.appendChild(mk('span', 'hub-health-platform', plat));
      top.appendChild(mk('span', 'hub-badge hub-badge-' + kind, badgeText(kind, t)));
      li.appendChild(top);
      li.appendChild(mk('p', 'hub-health-note', noteText(kind, d, t)));
      var foot = mk('div', 'hub-health-foot');
      var age = mk('span', 'hub-health-age', '');
      age.setAttribute('data-hub', 'age');
      if (kind === 'revoked' || kind === 'legacy') age.hidden = true;
      var btn = mk('button', 'hub-health-open', kind === 'revoked' ? t.pairAgain : t.open);
      btn.type = 'button'; btn.setAttribute('data-testid', 'hub-health-open');
      btn.setAttribute('aria-label', kind === 'revoked' ? t.pairAria(String(d.label)) : t.openAria(String(d.label)));
      btn.addEventListener('click', function () { openDevice(d.label, kind === 'revoked'); });
      foot.appendChild(age); foot.appendChild(btn);
      li.appendChild(foot);
      refs.healthList.appendChild(li);
      if (focusedLabel === d.label) btn.focus({preventScroll: true});
      healthRows.push({ ageEl: age, sync: parseIso(d.lastSyncAt) });
    });
    updateAges();
  }

  function renderAll() {
    var t = T();
    var state = lastState;
    var hasState = !!state && Array.isArray(state.devices);
    refs.eyebrow.textContent = t.eyebrow;
    refs.title.textContent = t.title;
    refs.guide.textContent = t.guide;
    refs.waiting.textContent = t.waiting;
    refs.waiting.hidden = hasState;
    bodyEl.hidden = !hasState;
    refs.guide.hidden = !guideHidden || !hasState;
    var c = hasState ? counts(state) : null;
    var showOnboard = hasState && c.rich && !guideHidden;
    refs.onboard.hidden = !showOnboard;
    if (hasState) {
      renderMetrics(c);
      renderActions(c);
      if (showOnboard) renderOnboard(state, c);
      renderHealth(c);
    }
  }

  /* Public API used by app.js */
  window.renderHub = function (state, connected) {
    lastState = state && typeof state === 'object' ? state : null;
    lastConn = !!connected;
    if (lastState && typeof lastState.now === 'string') {
      var ms = parseIso(lastState.now);
      if (!isNaN(ms)) { baseServerMs = ms; baseClientMs = Date.now(); }
    }
    if (!ensureRoot()) return;
    if (!built) buildSkeleton();
    renderAll();
  };
  window.tickHub = function (ms) {
    if (typeof ms === 'number' && isFinite(ms) && ms > 0) serverMs = ms;
    if (!built || !healthRows.length) return;
    var sec = Math.floor(estNow() / 1000);
    if (sec === lastAgoSec) return;
    lastAgoSec = sec;
    updateAges();
  };

  function initHub() {
    if (!ensureRoot()) return;
    if (!built) buildSkeleton();
    renderAll();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initHub);
  else initHub();
})();
