/* compare.js — policy version comparison and restore preview.
 * Owns #policy-compare only. DOM built with createElement/textContent; no
 * network, storage, external resources or dynamic code.
 * API:
 *   window.renderCompare(profile, connected)  profile={id,name,policy,history}
 *   window.previewRestore(profile, revision)  -> true when settings differ
 */
(function () {
  'use strict';

  var SERVICES = ['facebook', 'instagram', 'youtube', 'zalo', 'tiktok'];
  var SERVICE_NAMES = { facebook: 'Facebook', instagram: 'Instagram', youtube: 'YouTube', zalo: 'Zalo', tiktok: 'TikTok' };
  var TIMEZONE = 'Asia/Ho_Chi_Minh';

  var TEXT = {
    en: {
      eyebrow: 'Version diff',
      title: 'Compare policy versions',
      desc: 'Pick two revisions of this profile to see only the settings that changed. Defaults to the latest and previous revisions.',
      older: 'Older version',
      newer: 'Newer version',
      swap: 'Swap versions',
      setting: 'Setting',
      olderShort: 'Older',
      newerShort: 'Newer',
      current: 'Current',
      target: 'Target',
      selectedTitle: 'Saved revisions',
      downtime: 'Bedtime / downtime',
      notSet: 'Not set',
      allow: 'Allow',
      limit: 'Limit',
      block: 'Block',
      on: 'Enabled',
      off: 'Disabled',
      nextDay: '(ends next day)',
      initial: 'Initial policy',
      published: 'Published',
      restoredFrom: 'Restored from r{n}',
      noProfile: 'No profile is selected yet.',
      noHistory: 'No revisions are available to compare yet.',
      oneVersion: 'Only one revision exists (r{n}). Publish a change or restore a revision to compare versions.',
      identical: 'No differences — these two revisions have identical settings.',
      previewPill: 'Restore preview',
      previewTitle: 'Current r{from} → target r{to}',
      previewLead: 'Restoring r{to} of {name} stores these settings as a new revision. It does not change schedules or other profiles; only devices assigned to {name} receive the new target on their next sync.',
      previewNote: 'Nothing is restored until you confirm with the console restore action.',
      restoreNotice: 'Restoring any historical revision creates a new revision with that revision’s settings. It does not touch schedules or other profiles.',
      online: 'Console online',
      offline: 'Console offline',
      tableCaption: 'Changed settings between r{from} and r{to}'
    },
    vi: {
      eyebrow: 'So sánh khác biệt',
      title: 'So sánh các phiên bản chính sách',
      desc: 'Chọn hai phiên bản của hồ sơ này để chỉ xem những cài đặt đã thay đổi. Mặc định là phiên bản mới nhất và trước đó.',
      older: 'Phiên bản cũ hơn',
      newer: 'Phiên bản mới hơn',
      swap: 'Đổi chỗ hai phiên bản',
      setting: 'Cài đặt',
      olderShort: 'Cũ hơn',
      newerShort: 'Mới hơn',
      current: 'Hiện tại',
      target: 'Đích',
      selectedTitle: 'Các phiên bản đã lưu',
      downtime: 'Giờ ngủ / tạm dừng',
      notSet: 'Chưa đặt',
      allow: 'Cho phép',
      limit: 'Giới hạn',
      block: 'Chặn',
      on: 'Đang bật',
      off: 'Đang tắt',
      nextDay: '(kết thúc sang ngày hôm sau)',
      initial: 'Chính sách ban đầu',
      published: 'Đã xuất bản',
      restoredFrom: 'Khôi phục từ r{n}',
      noProfile: 'Chưa chọn hồ sơ nào.',
      noHistory: 'Chưa có phiên bản nào để so sánh.',
      oneVersion: 'Chỉ có một phiên bản (r{n}). Hãy xuất bản thay đổi hoặc khôi phục một phiên bản để so sánh.',
      identical: 'Không có khác biệt — hai phiên bản này có cài đặt giống nhau.',
      previewPill: 'Xem trước khôi phục',
      previewTitle: 'Hiện tại r{from} → đích r{to}',
      previewLead: 'Khôi phục r{to} của {name} sẽ lưu các cài đặt này thành một phiên bản mới. Thao tác không thay đổi lịch trình hay hồ sơ khác; chỉ thiết bị được gán {name} nhận đích mới ở lần đồng bộ kế tiếp.',
      previewNote: 'Chưa có gì được khôi phục cho đến khi bạn xác nhận bằng thao tác khôi phục của console.',
      restoreNotice: 'Khôi phục bất kỳ phiên bản lịch sử nào sẽ tạo một phiên bản mới với cài đặt của phiên bản đó. Thao tác không ảnh hưởng lịch trình hay hồ sơ khác.',
      online: 'Console trực tuyến',
      offline: 'Console ngoại tuyến',
      tableCaption: 'Cài đặt thay đổi giữa r{from} và r{to}'
    }
  };

  var state = {
    root: null, wrap: null, els: null, bindings: [],
    profileId: null, currentRev: null, older: null, newer: null,
    versionsKey: null, bodySig: null, lang: null,
    preview: null, lastProfile: null, lastConnected: true
  };

  function readLang() {
    try {
      if (window.KF9 && typeof window.KF9.lang === 'function') {
        return window.KF9.lang() === 'vi' ? 'vi' : 'en';
      }
    } catch (e) { /* ignore */ }
    return 'en';
  }

  function dict() { return TEXT[readLang()]; }

  function tr(key, vars) {
    var s = dict()[key];
    if (s === undefined) return key;
    if (vars) {
      s = s.replace(/\{(\w+)\}/g, function (_, k) {
        return vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : '{' + k + '}';
      });
    }
    return s;
  }

  function h(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function bind(list, node, key) {
    list.push({ node: node, key: key });
    node.textContent = dict()[key];
    return node;
  }

  function applyBindings() {
    var T = dict();
    for (var i = 0; i < state.bindings.length; i++) {
      var b = state.bindings[i];
      var text = T[b.key] !== undefined ? T[b.key] : b.key;
      if (b.node.textContent !== text) b.node.textContent = text;
    }
  }

  function serviceLabel(s) {
    if (SERVICE_NAMES[s]) return SERVICE_NAMES[s];
    var t = String(s || '');
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : '—';
  }

  function actionText(entry, T) {
    if (!entry) return '';
    if (entry.action === 'initial') return T.initial;
    if (entry.action === 'restore') {
      return T.restoredFrom.replace('{n}', entry.restoredFrom !== undefined && entry.restoredFrom !== null ? String(entry.restoredFrom) : '?');
    }
    if (entry.action === 'publish' || entry.action === 'published') return T.published;
    return entry.action ? String(entry.action) : '';
  }

  function timeText(iso) {
    if (typeof iso !== 'string' || !iso) return '—';
    var ms = Date.parse(iso);
    if (isNaN(ms)) return iso;
    var locale = state.lang === 'vi' ? 'vi-VN' : 'en-GB';
    try {
      return new Date(ms).toLocaleString(locale, {
        timeZone: TIMEZONE, year: 'numeric', month: 'short', day: 'numeric',
        hour: '2-digit', minute: '2-digit', hour12: false
      });
    } catch (e) {
      try { return new Date(ms).toLocaleString(); } catch (e2) { return iso; }
    }
  }

  function versionsOf(profile) {
    var out = [], seen = {};
    var hist = profile && Array.isArray(profile.history) ? profile.history : [];
    for (var i = 0; i < hist.length; i++) {
      var e = hist[i];
      if (!e || typeof e.revision !== 'number' || !e.policy || typeof e.policy !== 'object') continue;
      if (seen[e.revision]) continue;
      seen[e.revision] = true;
      out.push({
        revision: e.revision, policy: e.policy,
        createdAt: typeof e.createdAt === 'string' ? e.createdAt : null,
        action: typeof e.action === 'string' ? e.action : '',
        restoredFrom: e.restoredFrom
      });
    }
    if (profile && profile.policy && typeof profile.policy.revision === 'number' && !seen[profile.policy.revision]) {
      out.push({
        revision: profile.policy.revision, policy: profile.policy,
        createdAt: null, action: 'published', restoredFrom: null
      });
    }
    out.sort(function (a, b) { return b.revision - a.revision; });
    return out;
  }

  function findVersion(versions, rev) {
    if (!versions || rev === null || rev === undefined) return null;
    for (var i = 0; i < versions.length; i++) {
      if (versions[i].revision === rev) return versions[i];
    }
    return null;
  }

  function policyParts(policy) {
    var services = policy && policy.services && typeof policy.services === 'object' ? policy.services : {};
    return {
      startHour: policy ? policy.startHour : undefined,
      endHour: policy ? policy.endHour : undefined,
      downtimeEnabled: !!(policy && policy.downtimeEnabled),
      services: services
    };
  }

  function hourText(v) {
    return typeof v === 'number' && isFinite(v) ? String(v) + ':00' : '—';
  }

  function downtimeText(part, T) {
    var s = hourText(part.startHour) + ' → ' + hourText(part.endHour);
    if (typeof part.startHour === 'number' && typeof part.endHour === 'number' && part.endHour < part.startHour) {
      s += ' ' + T.nextDay;
    }
    return s + ' · ' + (part.downtimeEnabled ? T.on : T.off);
  }

  function ruleKey(value) {
    return value === undefined || value === null || value === '' ? null : String(value);
  }

  function ruleText(value, T) {
    var k = ruleKey(value);
    if (k === null) return T.notSet;
    if (k === 'allow') return T.allow;
    if (k === 'limit') return T.limit;
    if (k === 'block') return T.block;
    return k;
  }

  function diffRows(aPolicy, bPolicy, T) {
    var A = policyParts(aPolicy), B = policyParts(bPolicy), rows = [];
    if (A.startHour !== B.startHour || A.endHour !== B.endHour || A.downtimeEnabled !== B.downtimeEnabled) {
      rows.push({ type: 'downtime', a: downtimeText(A, T), b: downtimeText(B, T) });
    }
    var keys = SERVICES.slice();
    function addKeys(obj) {
      Object.keys(obj || {}).forEach(function (k) {
        if (keys.indexOf(k) < 0) keys.push(k);
      });
    }
    addKeys(A.services);
    addKeys(B.services);
    keys.forEach(function (s) {
      var av = A.services[s], bv = B.services[s];
      if (ruleKey(av) !== ruleKey(bv)) {
        rows.push({ type: 'service', service: s, a: ruleText(av, T), b: ruleText(bv, T) });
      }
    });
    return rows;
  }

  function metaRow(entry, role, T) {
    var div = h('div', 'compare-meta');
    div.appendChild(h('span', 'pill compare-side ' + role, T[role]));
    div.appendChild(h('span', 'compare-meta-rev', 'r' + entry.revision));
    var action = actionText(entry, T);
    if (action) div.appendChild(h('span', 'compare-meta-action', action));
    var time = h('span', 'compare-meta-time', timeText(entry.createdAt));
    if (typeof entry.createdAt === 'string' && entry.createdAt) time.title = entry.createdAt;
    div.appendChild(time);
    return div;
  }

  function buildDiffTable(rows, left, right, leftKey, rightKey, T) {
    var table = h('table', 'compare-table');
    table.setAttribute('data-testid', 'compare-table');
    var cap = h('caption', 'visually-hidden', T.tableCaption
      .replace('{from}', String(left.revision)).replace('{to}', String(right.revision)));
    table.appendChild(cap);

    var thead = document.createElement('thead');
    var hr = document.createElement('tr');
    var th0 = h('th', 'compare-th-setting', T.setting);
    th0.setAttribute('scope', 'col');
    hr.appendChild(th0);
    var thL = h('th', 'compare-th-old', T[leftKey] + ' · r' + left.revision);
    thL.setAttribute('scope', 'col');
    hr.appendChild(thL);
    var thR = h('th', 'compare-th-new', T[rightKey] + ' · r' + right.revision);
    thR.setAttribute('scope', 'col');
    hr.appendChild(thR);
    thead.appendChild(hr);
    table.appendChild(thead);

    var tbody = document.createElement('tbody');
    rows.forEach(function (row) {
      var tr = h('tr', 'compare-row');
      tr.setAttribute('data-testid', 'compare-row');
      tr.setAttribute('data-setting', row.type === 'downtime' ? 'downtime' : row.service);
      var th = h('th', '', row.type === 'downtime' ? T.downtime : serviceLabel(row.service));
      th.setAttribute('scope', 'row');
      tr.appendChild(th);
      tr.appendChild(h('td', 'compare-val-old', row.a));
      tr.appendChild(h('td', 'compare-val-new', row.b));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    return table;
  }

  function ensureShell(root) {
    if (state.root === root && state.wrap && root.contains(state.wrap) && state.els) return;
    state.root = root;
    root.setAttribute('data-localized', 'true');
    clearNode(root);
    var b = [];
    state.bindings = b;

    var wrap = h('div', 'compare-card');
    wrap.setAttribute('data-compare-panel', '1');
    state.wrap = wrap;

    var head = h('div', 'compare-head');
    var headText = h('div');
    headText.appendChild(bind(b, h('p', 'eyebrow'), 'eyebrow'));
    var heading = bind(b, h('h3'), 'title');
    heading.id = 'compare-heading';
    headText.appendChild(heading);
    head.appendChild(headText);
    var status = h('span', 'pill compare-status');
    status.setAttribute('data-testid', 'compare-status');
    head.appendChild(status);
    wrap.appendChild(head);

    wrap.appendChild(bind(b, h('p', 'muted compare-desc'), 'desc'));

    var controls = h('div', 'compare-controls');
    var olderId = 'compare-older', newerId = 'compare-newer';

    var olderField = h('div', 'compare-field');
    var olderLabel = h('label');
    olderLabel.setAttribute('for', olderId);
    olderLabel.appendChild(bind(b, h('span', 'compare-field-label'), 'older'));
    var olderSel = h('select');
    olderSel.id = olderId;
    olderSel.setAttribute('data-testid', 'compare-older');
    olderLabel.appendChild(olderSel);
    olderField.appendChild(olderLabel);
    controls.appendChild(olderField);

    var swapBtn = h('button', 'secondary small compare-swap');
    swapBtn.type = 'button';
    swapBtn.setAttribute('data-testid', 'compare-swap');
    bind(b, swapBtn, 'swap');
    controls.appendChild(swapBtn);

    var newerField = h('div', 'compare-field');
    var newerLabel = h('label');
    newerLabel.setAttribute('for', newerId);
    newerLabel.appendChild(bind(b, h('span', 'compare-field-label'), 'newer'));
    var newerSel = h('select');
    newerSel.id = newerId;
    newerSel.setAttribute('data-testid', 'compare-newer');
    newerLabel.appendChild(newerSel);
    newerField.appendChild(newerLabel);
    controls.appendChild(newerField);

    wrap.appendChild(controls);

    var body = h('div', 'compare-body');
    body.setAttribute('data-testid', 'compare-body');
    wrap.appendChild(body);

    var note = bind(b, h('p', 'fine compare-restore-note'), 'restoreNotice');
    note.setAttribute('data-testid', 'compare-restore-note');
    wrap.appendChild(note);

    root.appendChild(wrap);

    state.els = {
      olderSel: olderSel, newerSel: newerSel, swapBtn: swapBtn,
      body: body, note: note, status: status
    };

    function rerenderFromSelection() {
      var prof = state.lastProfile;
      var versions = prof && prof.policy ? versionsOf(prof) : null;
      syncControls(versions);
      if (versions) renderBody(prof, versions);
    }
    olderSel.addEventListener('change', function () {
      var v = parseInt(olderSel.value, 10);
      if (!isFinite(v)) return;
      state.older = v;
      rerenderFromSelection();
    });
    newerSel.addEventListener('change', function () {
      var v = parseInt(newerSel.value, 10);
      if (!isFinite(v)) return;
      state.newer = v;
      rerenderFromSelection();
    });
    swapBtn.addEventListener('click', function () {
      var tmp = state.older;
      state.older = state.newer;
      state.newer = tmp;
      rerenderFromSelection();
    });
  }

  function rebuildOptions(versions, T) {
    var o = state.els.olderSel, n = state.els.newerSel;
    clearNode(o);
    clearNode(n);
    versions.forEach(function (v) {
      var text = 'r' + v.revision + ' · ' + actionText(v, T);
      var a = document.createElement('option');
      a.value = String(v.revision);
      a.textContent = text;
      var c = document.createElement('option');
      c.value = String(v.revision);
      c.textContent = text;
      o.appendChild(a);
      n.appendChild(c);
    });
  }

  function syncControls(versions) {
    var multi = !!versions && versions.length >= 2;
    var o = state.els.olderSel, n = state.els.newerSel, s = state.els.swapBtn;
    if (state.older !== null && state.older !== undefined) o.value = String(state.older);
    if (state.newer !== null && state.newer !== undefined) n.value = String(state.newer);
    o.disabled = !multi;
    n.disabled = !multi;
    s.disabled = !multi || state.older === state.newer;
  }

  function bodySignature(profile, versions) {
    if (!profile || !profile.policy || !versions || !versions.length) {
      return JSON.stringify([state.lang, 'empty', profile && profile.policy ? 'nohist' : 'noprofile']);
    }
    var older = findVersion(versions, state.older);
    var newer = findVersion(versions, state.newer);
    var pv = state.preview;
    var target = pv ? findVersion(versions, pv.targetRev) : null;
    return JSON.stringify([
      state.lang, profile.id, profile.name, state.older, state.newer, versions.length,
      older ? [older.revision, older.action, older.restoredFrom, older.createdAt, older.policy] : null,
      newer ? [newer.revision, newer.action, newer.restoredFrom, newer.createdAt, newer.policy] : null,
      versions.length === 1 ? [versions[0].revision, versions[0].action, versions[0].restoredFrom, versions[0].createdAt, versions[0].policy] : null,
      pv && target ? [pv.baseRev, pv.targetRev, profile.policy, target.revision, target.action, target.restoredFrom, target.createdAt, target.policy] : null
    ]);
  }

  function buildPreview(profile, versions, T) {
    var pv = state.preview;
    var target = findVersion(versions, pv.targetRev);
    if (!target) return null;
    var current = findVersion(versions, pv.baseRev) || {
      revision: pv.baseRev, policy: profile.policy, action: 'published', createdAt: null, restoredFrom: null
    };
    var rows = diffRows(profile.policy, target.policy, T);
    var card = h('div', 'compare-preview');
    card.setAttribute('data-testid', 'compare-preview');
    card.setAttribute('role', 'region');
    card.setAttribute('aria-label', T.previewPill);

    var head = h('div', 'compare-preview-head');
    head.appendChild(h('span', 'pill pending compare-preview-pill', T.previewPill));
    head.appendChild(h('strong', 'compare-preview-title',
      T.previewTitle.replace('{from}', String(pv.baseRev)).replace('{to}', String(pv.targetRev))));
    card.appendChild(head);

    card.appendChild(h('p', 'fine compare-preview-lead',
      T.previewLead.replace('{to}', String(pv.targetRev)).replace(/\{name\}/g, profile.name || '')));

    var pair = h('div', 'compare-meta-pair');
    pair.appendChild(metaRow(current, 'current', T));
    pair.appendChild(metaRow(target, 'target', T));
    card.appendChild(pair);

    if (rows.length) {
      var wrap = h('div', 'compare-table-wrap');
      wrap.appendChild(buildDiffTable(rows, current, target, 'current', 'target', T));
      card.appendChild(wrap);
    } else {
      var same = h('p', 'compare-empty compare-identical', T.identical);
      same.setAttribute('role', 'status');
      card.appendChild(same);
    }
    card.appendChild(h('p', 'fine compare-preview-note', T.previewNote));
    return card;
  }

  function renderBody(profile, versions) {
    var T = dict();
    var sig = bodySignature(profile, versions);
    if (sig === state.bodySig) return;
    state.bodySig = sig;
    var body = state.els.body;
    clearNode(body);

    if (!profile || !profile.policy || !versions || !versions.length) {
      var empty = h('p', 'compare-empty', profile && profile.policy ? T.noHistory : T.noProfile);
      empty.setAttribute('role', 'status');
      body.appendChild(empty);
      return;
    }

    if (versions.length === 1) {
      var only = versions[0];
      var pairOne = h('div', 'compare-meta-pair');
      pairOne.appendChild(metaRow(only, 'current', T));
      body.appendChild(pairOne);
      var one = h('p', 'compare-empty compare-one-version', T.oneVersion.replace('{n}', String(only.revision)));
      one.setAttribute('data-testid', 'compare-one-version');
      one.setAttribute('role', 'status');
      body.appendChild(one);
      return;
    }

    if (state.preview) {
      var card = buildPreview(profile, versions, T);
      if (card) body.appendChild(card);
    }

    var older = findVersion(versions, state.older);
    var newer = findVersion(versions, state.newer);
    if (!older || !newer) return;

    if (state.preview) body.appendChild(h('h4', 'compare-subtitle', T.selectedTitle));
    var pair = h('div', 'compare-meta-pair');
    pair.appendChild(metaRow(older, 'older', T));
    pair.appendChild(metaRow(newer, 'newer', T));
    body.appendChild(pair);

    var rows = diffRows(older.policy, newer.policy, T);
    if (!rows.length) {
      var same = h('p', 'compare-empty compare-identical', T.identical);
      same.setAttribute('data-testid', 'compare-identical');
      same.setAttribute('role', 'status');
      body.appendChild(same);
    } else {
      var wrap = h('div', 'compare-table-wrap');
      wrap.appendChild(buildDiffTable(rows, older, newer, 'olderShort', 'newerShort', T));
      body.appendChild(wrap);
    }
  }

  function renderCompare(profile, connected) {
    state.lastProfile = profile || null;
    state.lastConnected = !!connected;
    var root = document.getElementById('policy-compare');
    if (!root) return;
    ensureShell(root);
    state.lang = readLang();
    var T = dict();
    applyBindings();

    var status = state.els.status;
    status.textContent = connected ? T.online : T.offline;
    status.className = 'pill compare-status ' + (connected ? 'synced' : 'pending');
    status.setAttribute('data-connected', connected ? 'true' : 'false');

    if (!profile || typeof profile.id !== 'string' || !profile.policy || typeof profile.policy !== 'object') {
      state.profileId = null;
      state.currentRev = null;
      state.older = null;
      state.newer = null;
      state.versionsKey = null;
      state.preview = null;
      clearNode(state.els.olderSel);
      clearNode(state.els.newerSel);
      state.els.olderSel.disabled = true;
      state.els.newerSel.disabled = true;
      state.els.swapBtn.disabled = true;
      renderBody(null, null);
      return;
    }

    var versions = versionsOf(profile);
    var currentRev = profile.policy.revision;
    var changedProfile = state.profileId !== profile.id;
    var currentMoved = !changedProfile && state.currentRev !== null && state.currentRev !== currentRev;
    if (changedProfile || currentMoved) {
      state.older = null;
      state.newer = null;
    }
    state.profileId = profile.id;
    state.currentRev = currentRev;

    if (state.preview) {
      var pv = state.preview;
      if (pv.profileId !== profile.id || pv.baseRev !== currentRev || !findVersion(versions, pv.targetRev)) {
        state.preview = null;
      }
    }

    if (state.older === null || state.newer === null ||
        !findVersion(versions, state.older) || !findVersion(versions, state.newer)) {
      if (versions.length >= 2) {
        state.older = versions[1].revision;
        state.newer = versions[0].revision;
      } else if (versions.length === 1) {
        state.older = versions[0].revision;
        state.newer = versions[0].revision;
      } else {
        state.older = null;
        state.newer = null;
      }
    }

    var key = JSON.stringify([state.lang, versions.map(function (v) {
      return [v.revision, actionText(v, T)];
    })]);
    if (key !== state.versionsKey) {
      rebuildOptions(versions, T);
      state.versionsKey = key;
    }
    syncControls(versions);
    renderBody(profile, versions);
  }

  function previewRestore(profile, revision) {
    if (!profile || typeof profile !== 'object' || typeof profile.id !== 'string' || !profile.policy) return false;
    var rev = Number(revision);
    if (!isFinite(rev)) return false;
    var versions = versionsOf(profile);
    var target = findVersion(versions, rev);
    if (!target) return false;
    if (target.revision === profile.policy.revision) return false;
    var rows = diffRows(profile.policy, target.policy, dict());
    if (!rows.length) return false;
    state.preview = { profileId: profile.id, baseRev: profile.policy.revision, targetRev: target.revision };
    renderCompare(profile, state.lastConnected !== undefined ? state.lastConnected : true);
    return true;
  }

  window.renderCompare = renderCompare;
  window.previewRestore = previewRestore;
  window.clearRestorePreview = function () {
    if (!state.preview) return;
    state.preview = null;
    if (state.lastProfile) renderCompare(state.lastProfile, state.lastConnected);
  };

  window.addEventListener('kidfw-language', function () {
    if (state.lastProfile) renderCompare(state.lastProfile, state.lastConnected);
  });
})();
