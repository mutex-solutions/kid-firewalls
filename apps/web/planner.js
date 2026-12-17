/* Family Console — #weekly-planner (planner.js). Strict IIFE; native JS only;
 * DOM via createElement/textContent; no external resources. Visual compact week
 * grid over the schedule draft; edits the draft ONLY via KF9.editSchedule (no
 * autosave, no server writes). Debounced POST /api/conflicts via KF9.post with
 * stale-result discard; overlaps + winner shown before the schedule save. EN/VI via
 * KF9.lang(); the console calls window.renderPlanner() on load/manage/draft/
 * language changes; signature-gated so typing and stale drafts are safe. */
(function () {
  'use strict';
  var MAX_WINDOWS = 32, DEBOUNCE_MS = 350, ARM_MS = 6000, DAY_MIN = 1440;
  var KINDS = ['study', 'bedtime', 'weekend', 'holiday'];
  var SERVICES = ['facebook', 'youtube', 'instagram', 'zalo', 'tiktok', 'all'];
  var RULES = ['allow', 'limit', 'block'];
  var TIME_RE = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;
  var SVC = { facebook: 'Facebook', youtube: 'YouTube', instagram: 'Instagram', zalo: 'Zalo', tiktok: 'TikTok' };
  var TICKS = [[0, '00'], [0.25, '06'], [0.5, '12'], [0.75, '18'], [1, '24']];
  /* EN/VI string pairs [en, vi]. Templates replace draft windows only;
   * holiday dates are never touched by a template. */
  var TEMPLATES = [
    { key: 'school', label: 'tplSchool', windows: [
      { kind: 'study', days: [1, 2, 3, 4, 5], start: '08:00', end: '17:00', service: 'all', rule: 'block' },
      { kind: 'bedtime', days: [1, 2, 3, 4, 5], start: '21:30', end: '06:00', service: 'all', rule: 'block' } ] },
    { key: 'weekend', label: 'tplWeekend', windows: [
      { kind: 'weekend', days: [6, 7], start: '09:00', end: '21:00', service: 'all', rule: 'limit' } ] },
    { key: 'summer', label: 'tplSummer', windows: [
      { kind: 'study', days: [1, 2, 3, 4, 5, 6, 7], start: '09:00', end: '12:00', service: 'all', rule: 'limit' },
      { kind: 'study', days: [1, 2, 3, 4, 5, 6, 7], start: '14:00', end: '17:00', service: 'all', rule: 'limit' },
      { kind: 'bedtime', days: [1, 2, 3, 4, 5, 6, 7], start: '22:00', end: '06:00', service: 'all', rule: 'block' } ] }
  ];
  var STR = {
    title: ['Weekly planner', 'Lập kế hoạch tuần'],
    hint: ['Visual week for the selected profile draft. Click a bar to edit it, click an empty slot or a day name to add a window. Everything stays in the draft — save with the schedule form below.', 'Tuần trực quan cho bản nháp của hồ sơ đã chọn. Nhấp vào thanh để sửa, nhấp ô trống hoặc tên ngày để thêm khung giờ. Mọi thay đổi chỉ nằm trong bản nháp — hãy lưu ở biểu mẫu lịch bên dưới.'],
    notReady: ['Planner unavailable — waiting for console state.', 'Trình lập kế hoạch chưa sẵn sàng — đang chờ trạng thái console.'],
    templates: ['Templates', 'Mẫu lịch'],
    tplHint: ['Templates replace the draft windows; holiday dates are kept.', 'Mẫu lịch thay thế các khung trong bản nháp; ngày lễ được giữ nguyên.'],
    tplSchool: ['School week', 'Tuần đi học'], tplWeekend: ['Weekend', 'Cuối tuần'], tplSummer: ['Summer break', 'Nghỉ hè'],
    addWindow: ['Add window', 'Thêm khung giờ'], maxWindows: ['At most 32 windows per profile.', 'Tối đa 32 khung giờ mỗi hồ sơ.'],
    confirmReplace: ['Confirm replace', 'Xác nhận thay thế'], editWindow: ['Edit window', 'Sửa khung'],
    fKind: ['Kind', 'Loại'], fService: ['Service', 'Dịch vụ'], fRule: ['Rule', 'Luật'], fStart: ['Start', 'Bắt đầu'], fEnd: ['End', 'Kết thúc'],
    daysLabel: ['Days (server local time)', 'Các ngày (giờ máy chủ)'], delWindow: ['Delete window', 'Xóa khung giờ'], close: ['Close', 'Đóng'],
    overnight: ['Overnight — the after-midnight part belongs to the previous start day.', 'Khung qua đêm — phần sau nửa đêm thuộc về ngày bắt đầu trước đó.'],
    contMark: ['continues from the previous day', 'nối tiếp từ hôm trước'],
    checkTitle: ['Overlap check', 'Kiểm tra trùng lặp'], checking: ['Checking overlaps…', 'Đang kiểm tra trùng lặp…'],
    noOverlaps: ['No overlaps — review, then save in the schedule form below.', 'Không có trùng lặp — hãy xem lại rồi lưu ở biểu mẫu lịch bên dưới.'],
    someOverlaps: ['{n} overlap(s) found — resolve before saving:', 'Phát hiện {n} điểm trùng lặp — hãy xử lý trước khi lưu:'],
    noWindows: ['No windows yet — overlap results appear here once windows exist.', 'Chưa có khung giờ — kết quả trùng lặp sẽ hiện ở đây khi có khung giờ.'],
    checkFailed: ['The overlap check could not run. Saving still happens in the schedule form below.', 'Không thể chạy kiểm tra trùng lặp. Việc lưu vẫn thực hiện ở biểu mẫu lịch bên dưới.'],
    conflictLine: ['Windows {a} and {b} overlap on {days} — {reason}', 'Khung {a} và {b} trùng vào {days} — {reason}'],
    reasonLater: ['equal priority — later window W{w} wins', 'cùng mức ưu tiên — khung sau W{w} thắng'],
    reasonKind: ['window W{w} wins — {kw} has higher priority than {kl}', 'khung W{w} thắng — {kw} có mức ưu tiên cao hơn {kl}'],
    ariaAddDay: ['Add a window on {day}', 'Thêm khung giờ vào {day}'],
    ariaBlock: ['{kind} window {n}: {days}, {start} to {end}, {service}, {rule}. Select to edit.', '{kind} thứ {n}: {days}, {start} đến {end}, {service}, {rule}. Chọn để sửa.'],
    wWord: ['windows', 'khung giờ'], hWord: ['holidays', 'ngày lễ'], svcAll: ['All services', 'Tất cả dịch vụ'],
    kind: { study: ['Study', 'Học tập'], bedtime: ['Bedtime', 'Giờ ngủ'], weekend: ['Weekend', 'Cuối tuần'], holiday: ['Holiday', 'Ngày lễ'] },
    rule: { allow: ['Allow', 'Cho phép'], limit: ['Limit', 'Giới hạn'], block: ['Block', 'Chặn'] },
    days: [['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']],
    daysFull: [['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'], ['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']]
  };
  var root = null, ui = null, built = false, edInputs = null;
  var sel = -1, armedKey = null, armTimer = null;
  var gridSig = null, editorSig = null, draftSig = null;
  var conflictTimer = null, conflictSeq = 0;
  function lang() { try { return window.KF9 && KF9.lang && KF9.lang() === 'vi' ? 'vi' : 'en'; } catch (e) { return 'en'; } }
  function pick(v) { return Array.isArray(v) ? v[lang() === 'vi' ? 1 : 0] : v; }
  function txt(key, map) {
    var v = pick(STR[key]);
    if (typeof v !== 'string') return '';
    return map ? v.replace(/\{(\w+)\}/g, function (m, k) { return map[k] != null ? String(map[k]) : m; }) : v;
  }
  function kindName(k) { return pick(STR.kind[k]) || k; }
  function ruleName(r) { return pick(STR.rule[r]) || r; }
  function svcName(s) { return s === 'all' ? txt('svcAll') : (SVC[s] || s); }
  function dayShort(d) { return pick(STR.days)[d - 1] || String(d); }
  function dayFull(d) { return pick(STR.daysFull)[d - 1] || String(d); }
  function dayList(days) { return (days || []).slice().sort(function (a, b) { return a - b; }).map(dayShort).join(', '); }
  function toMin(s) { return TIME_RE.test(s || '') ? parseInt(s.slice(0, 2), 10) * 60 + parseInt(s.slice(3, 5), 10) : null; }
  function hhmm(m) { var hh = Math.floor(m / 60), mm = m % 60; return (hh < 10 ? '0' : '') + hh + ':' + (mm < 10 ? '0' : '') + mm; }
  function cloneW(w) { return { kind: w.kind, days: (w.days || []).slice(), start: w.start, end: w.end, service: w.service, rule: w.rule }; }
  function cloneList(list) { return list.map(cloneW); }
  function h(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function kfReady() {
    try { return !!(window.KF9 && typeof KF9.draft === 'function' && typeof KF9.editSchedule === 'function' && typeof KF9.post === 'function'); }
    catch (e) { return false; }
  }
  function readDraft() {
    if (!kfReady()) return null;
    try {
      var d = KF9.draft();
      if (d && typeof d === 'object' && Array.isArray(d.windows) && Array.isArray(d.holidays)) return d;
    } catch (e) { }
    return null;
  }
  function applyEdit(fn) {
    var d = readDraft();
    if (!d) return false;
    var windows = cloneList(d.windows), holidays = d.holidays.slice();
    fn(windows, holidays);
    if (windows.length > MAX_WINDOWS) return false;
    try { KF9.editSchedule(windows, holidays); } catch (e) { return false; }
    render();
    return true;
  }
  function buildSkeleton() {
    root.textContent = '';
    ui = { rootEl: root };
    root.setAttribute('data-localized', 'true');
    var head = h('div', 'planner-head');
    ui.title = h('h3'); ui.meta = h('span', 'pill neutral');
    head.appendChild(ui.title); head.appendChild(ui.meta);
    root.appendChild(head);
    ui.hint = h('p', 'fine planner-hint'); root.appendChild(ui.hint);
    ui.note = h('p', 'notice info planner-note'); ui.note.hidden = true; root.appendChild(ui.note);
    var bar = h('div', 'planner-bar');
    var tplSet = h('fieldset', 'planner-templates');
    ui.tplLegend = h('legend'); tplSet.appendChild(ui.tplLegend);
    ui.tplButtons = {};
    TEMPLATES.forEach(function (tpl) {
      var b = h('button', 'secondary small');
      b.type = 'button';
      b.setAttribute('data-template', tpl.key);
      b.setAttribute('data-testid', 'planner-template-' + tpl.key);
      b.addEventListener('click', function () { onTemplate(tpl.key); });
      ui.tplButtons[tpl.key] = b; tplSet.appendChild(b);
    });
    bar.appendChild(tplSet);
    ui.addBtn = h('button', 'secondary'); ui.addBtn.type = 'button';
    ui.addBtn.setAttribute('data-testid', 'planner-add-window');
    ui.addBtn.addEventListener('click', function () { addWindow(480, [1, 2, 3, 4, 5]); });
    bar.appendChild(ui.addBtn);
    ui.barNote = h('span', 'fine'); bar.appendChild(ui.barNote);
    root.appendChild(bar);
    ui.tplHint = h('p', 'fine planner-tpl-hint'); root.appendChild(ui.tplHint);
    ui.grid = h('div', 'planner-grid');
    ui.grid.setAttribute('role', 'group'); ui.grid.setAttribute('data-testid', 'planner-grid');
    root.appendChild(ui.grid);
    ui.ruler = h('div', 'planner-ruler'); ui.ruler.setAttribute('aria-hidden', 'true');
    TICKS.forEach(function (t) { var s = h('span', null, t[1]); s.style.left = (t[0] * 100) + '%'; ui.ruler.appendChild(s); });
    root.appendChild(ui.ruler);
    ui.editor = h('div', 'planner-editor'); ui.editor.hidden = true; root.appendChild(ui.editor);
    ui.conflicts = h('div', 'planner-conflicts'); ui.conflicts.setAttribute('data-testid', 'planner-conflicts');
    ui.conflictTitle = h('p', 'eyebrow'); ui.conflicts.appendChild(ui.conflictTitle);
    ui.conflictStatus = h('p', 'fine planner-status');
    ui.conflictStatus.setAttribute('role', 'status'); ui.conflictStatus.setAttribute('data-testid', 'planner-conflict-status');
    ui.conflicts.appendChild(ui.conflictStatus);
    ui.conflictList = h('ul', 'planner-overlaps'); ui.conflictList.setAttribute('data-testid', 'planner-overlap-list');
    ui.conflicts.appendChild(ui.conflictList);
    root.appendChild(ui.conflicts);
    built = true;
  }
  function buildGrid(d) {
    ui.grid.textContent = '';
    var gut = h('div', 'planner-gutter'); gut.setAttribute('aria-hidden', 'true');
    TICKS.forEach(function (t) { var s = h('span', null, t[1]); s.style.top = (t[0] * 100) + '%'; gut.appendChild(s); });
    ui.grid.appendChild(gut);
    for (var day = 1; day <= 7; day++) ui.grid.appendChild(buildDay(day, d.windows));
  }
  function buildDay(day, wins) {
    var col = h('div', 'day-col');
    var headBtn = h('button', 'day-head');
    headBtn.type = 'button';
    headBtn.setAttribute('data-day', String(day));
    headBtn.setAttribute('data-testid', 'planner-day-add');
    headBtn.setAttribute('aria-label', txt('ariaAddDay', { day: dayFull(day) }));
    headBtn.appendChild(h('span', 'day-name', dayShort(day)));
    var plus = h('span', 'day-plus', '+'); plus.setAttribute('aria-hidden', 'true');
    headBtn.appendChild(plus);
    headBtn.addEventListener('click', function () { addWindow(540, [day]); });
    col.appendChild(headBtn);
    var track = h('div', 'day-track');
    track.setAttribute('data-day', String(day));
    track.setAttribute('data-testid', 'planner-day-track');
    track.addEventListener('click', function (ev) { onTrackClick(ev, day); });
    var segs = segmentsFor(day, wins);
    track.style.setProperty('--day-lanes', String(Math.max(1, assignLanes(segs))));
    segs.forEach(function (seg) { track.appendChild(makeBlock(seg, wins)); });
    col.appendChild(track);
    return col;
  }
  /* Overnight windows split: [start,24) on each listed start day, [0,end) on
   * the following day (that portion belongs to the previous local start day). */
  function segmentsFor(day, wins) {
    var segs = [];
    wins.forEach(function (w, idx) {
      var s = toMin(w.start), e = toMin(w.end);
      if (s == null || e == null || s === e) return;
      var days = w.days || [];
      if (s < e) {
        if (days.indexOf(day) >= 0) segs.push({ idx: idx, t0: s / DAY_MIN, t1: e / DAY_MIN, cont: false });
      } else {
        if (days.indexOf(day) >= 0) segs.push({ idx: idx, t0: s / DAY_MIN, t1: 1, cont: false });
        var prev = day === 1 ? 7 : day - 1;
        if (days.indexOf(prev) >= 0) segs.push({ idx: idx, t0: 0, t1: e / DAY_MIN, cont: true });
      }
    });
    segs.sort(function (a, b) { return a.t0 - b.t0 || a.idx - b.idx; });
    return segs;
  }
  /* Greedy lane packing: overlapping simultaneous intervals on one day get
   * separate layout lanes (lane count = max simultaneous overlaps). Ends are
   * exclusive, so a lane is reusable when its last end <= this start. */
  function assignLanes(segs) {
    var laneEnd = [];
    segs.forEach(function (seg) {
      var lane = -1;
      for (var i = 0; i < laneEnd.length; i++) {
        if (laneEnd[i] <= seg.t0) { lane = i; break; }
      }
      if (lane < 0) { lane = laneEnd.length; laneEnd.push(0); }
      laneEnd[lane] = seg.t1;
      seg.lane = lane;
    });
    return laneEnd.length;
  }
  function makeBlock(seg, wins) {
    var w = wins[seg.idx];
    var b = h('button', 'win-block rule-' + w.rule + (seg.cont ? ' cont' : ''));
    b.type = 'button';
    b.style.setProperty('--t0', seg.t0.toFixed(4));
    b.style.setProperty('--t1', seg.t1.toFixed(4));
    b.style.setProperty('--lane', String(seg.lane || 0));
    b.style.zIndex = String(seg.idx + 1);
    b.setAttribute('data-index', String(seg.idx));
    b.setAttribute('data-testid', 'planner-window-block');
    b.setAttribute('aria-pressed', 'false');
    b.setAttribute('aria-label', txt('ariaBlock', {
      kind: kindName(w.kind), n: seg.idx + 1, days: dayList(w.days),
      start: w.start || '?', end: w.end || '?', service: svcName(w.service), rule: ruleName(w.rule)
    }));
    b.textContent = (w.start || '?') + '–' + (w.end || '?');
    if (seg.cont) b.setAttribute('title', txt('contMark'));
    b.addEventListener('click', function () { selectWindow(seg.idx); });
    return b;
  }
  function selectWindow(idx) { sel = idx; render(); }
  function onTrackClick(ev, day) {
    if (ev.target !== ev.currentTarget || !kfReady()) return;
    var d = readDraft();
    if (!d || d.windows.length >= MAX_WINDOWS) return;
    var r = ev.currentTarget.getBoundingClientRect();
    var frac = r.height >= r.width ? (ev.clientY - r.top) / r.height : (ev.clientX - r.left) / r.width;
    frac = Math.max(0, Math.min(1, frac));
    addWindow(Math.min(Math.round(frac * 1410 / 30) * 30, 1410), [day]);
  }
  function addWindow(startMin, days) {
    var d = readDraft();
    if (!d || d.windows.length >= MAX_WINDOWS) return;
    var start = Math.max(0, Math.min(startMin, 1410));
    var end = Math.min(start + 60, 1439);
    sel = d.windows.length;
    applyEdit(function (ws) {
      ws.push({ kind: 'study', days: days.slice(), start: hhmm(start), end: hhmm(end), service: 'all', rule: 'block' });
    });
  }
  function buildEditor(d) {
    ui.editor.textContent = '';
    edInputs = null;
    if (sel < 0 || sel >= d.windows.length) { ui.editor.hidden = true; return; }
    ui.editor.hidden = false;
    var w = d.windows[sel];
    var active = document.activeElement;
    var afField = active && active.getAttribute ? active.getAttribute('data-field') : null;
    var fs = h('fieldset', 'planner-edit-set');
    fs.setAttribute('data-testid', 'planner-editor');
    fs.appendChild(h('legend', null, txt('editWindow') + ' ' + (sel + 1)));
    var grid = h('div', 'planner-edit-grid');
    grid.appendChild(makeField('fKind', makeSelect(
      KINDS.map(function (k) { return { value: k, label: kindName(k) }; }), w.kind, 'kind',
      function (v) {
        applyEdit(function (ws) {
          var x = ws[sel];
          if (!x) return;
          x.kind = v;
          if (v === 'weekend') x.days = x.days.filter(function (dd) { return dd === 6 || dd === 7; });
          if (v === 'holiday' && x.days.length === 0) x.days = [1, 2, 3, 4, 5, 6, 7];
        });
      })));
    grid.appendChild(makeField('fService', makeSelect(
      SERVICES.map(function (s) { return { value: s, label: svcName(s) }; }), w.service, 'service',
      function (v) { applyEdit(function (ws) { if (ws[sel]) ws[sel].service = v; }); })));
    grid.appendChild(makeField('fRule', makeSelect(
      RULES.map(function (r) { return { value: r, label: ruleName(r) }; }), w.rule, 'rule',
      function (v) { applyEdit(function (ws) { if (ws[sel]) ws[sel].rule = v; }); })));
    edInputs = { start: null, end: null, summary: null };
    edInputs.start = makeTime('start', w.start);
    edInputs.end = makeTime('end', w.end);
    grid.appendChild(makeField('fStart', edInputs.start));
    grid.appendChild(makeField('fEnd', edInputs.end));
    fs.appendChild(grid);
    var daySet = h('fieldset', 'planner-days');
    daySet.appendChild(h('legend', null, txt('daysLabel')));
    for (var day = 1; day <= 7; day++) {
      var lb = h('label', 'check planner-day');
      var box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = (w.days || []).indexOf(day) >= 0;
      box.disabled = w.kind === 'weekend' && day < 6;
      box.setAttribute('data-day', String(day));
      box.setAttribute('data-field', 'day-' + day);
      box.addEventListener('change', function () {
        applyEdit(function (ws) {
          var x = ws[sel];
          if (!x) return;
          var days = [];
          var boxes = daySet.querySelectorAll('input[data-day]');
          for (var i = 0; i < boxes.length; i++) {
            if (boxes[i].checked) days.push(parseInt(boxes[i].getAttribute('data-day'), 10));
          }
          days.sort(function (a, b) { return a - b; });
          x.days = days;
        });
      });
      lb.appendChild(box);
      lb.appendChild(h('span', null, dayShort(day)));
      daySet.appendChild(lb);
    }
    fs.appendChild(daySet);
    edInputs.summary = h('p', 'fine planner-summary');
    fs.appendChild(edInputs.summary);
    updateSummary(d);
    var actions = h('div', 'planner-edit-actions');
    var del = h('button', 'danger small', txt('delWindow'));
    del.type = 'button';
    del.setAttribute('data-role', 'planner-remove-window');
    del.addEventListener('click', function () { var gone = sel; sel = -1; applyEdit(function (ws) { ws.splice(gone, 1); }); });
    var close = h('button', 'secondary small', txt('close'));
    close.type = 'button';
    close.addEventListener('click', function () { sel = -1; render(); });
    actions.appendChild(del); actions.appendChild(close);
    fs.appendChild(actions);
    ui.editor.appendChild(fs);
    if (afField) {
      var again = ui.editor.querySelector('[data-field="' + afField + '"]');
      if (again && typeof again.focus === 'function') again.focus();
    }
  }
  function makeField(key, control) {
    var lab = h('label', 'planner-field');
    lab.appendChild(h('span', null, txt(key)));
    lab.appendChild(control);
    return lab;
  }
  function makeSelect(opts, value, field, onCommit) {
    var s = document.createElement('select');
    s.setAttribute('data-field', field);
    opts.forEach(function (o) {
      var opt = document.createElement('option');
      opt.value = o.value; opt.textContent = o.label;
      if (o.value === value) opt.selected = true;
      s.appendChild(opt);
    });
    s.addEventListener('change', function () { onCommit(s.value); });
    return s;
  }
  function makeTime(field, value) {
    var inp = document.createElement('input');
    inp.type = 'time'; inp.step = '60'; inp.value = value || '';
    inp.setAttribute('data-field', field);
    inp.addEventListener('input', previewTimes);
    inp.addEventListener('change', function () { applyEdit(function (ws) { if (ws[sel]) ws[sel][field] = inp.value; }); });
    return inp;
  }
  /* Live preview while typing: move grid blocks + summary without touching the
   * draft; the draft updates only on the committed change event. */
  function previewTimes() {
    if (!edInputs || !edInputs.start || !edInputs.end) return;
    var s = toMin(edInputs.start.value), e = toMin(edInputs.end.value);
    if (s == null || e == null || s === e) return;
    var d = readDraft();
    if (!d || sel < 0 || sel >= d.windows.length) return;
    var blocks = ui.grid.querySelectorAll('.win-block[data-index="' + sel + '"]');
    for (var i = 0; i < blocks.length; i++) {
      var cont = blocks[i].classList.contains('cont');
      blocks[i].style.setProperty('--t0', ((cont ? 0 : s) / DAY_MIN).toFixed(4));
      blocks[i].style.setProperty('--t1', ((cont ? e : (e > s ? e : DAY_MIN)) / DAY_MIN).toFixed(4));
    }
    edInputs.summary.textContent = summaryText(d.windows[sel], s, e);
  }
  function summaryText(w, sMin, eMin) {
    var start = sMin != null ? hhmm(sMin) : (w.start || '?');
    var end = eMin != null ? hhmm(eMin) : (w.end || '?');
    var sm = sMin != null ? sMin : toMin(w.start);
    var em = eMin != null ? eMin : toMin(w.end);
    var overnight = sm != null && em != null && em <= sm;
    return kindName(w.kind) + ' · ' + dayList(w.days) + ' · ' + start + ' → ' + end +
      (overnight ? ' · ' + txt('overnight') : '') + ' · ' + svcName(w.service) + ' · ' + ruleName(w.rule);
  }
  function updateSummary(d) {
    if (edInputs && edInputs.summary && d.windows[sel]) edInputs.summary.textContent = summaryText(d.windows[sel], null, null);
  }
  function onTemplate(key) {
    if (!kfReady()) return;
    var d = readDraft();
    if (!d) return;
    var btn = ui.tplButtons[key];
    if (d.windows.length > 0 && armedKey !== key) {
      disarm();
      armedKey = key;
      btn.textContent = txt('confirmReplace');
      btn.setAttribute('aria-pressed', 'true');
      btn.classList.add('armed');
      armTimer = setTimeout(function () { disarm(); render(); }, ARM_MS);
      return;
    }
    disarm();
    var tpl = null;
    for (var i = 0; i < TEMPLATES.length; i++) if (TEMPLATES[i].key === key) tpl = TEMPLATES[i];
    if (!tpl) return;
    sel = -1;
    applyEdit(function (ws) {
      ws.length = 0;
      tpl.windows.forEach(function (w) { ws.push(cloneW(w)); });
    });
  }
  function disarm() {
    if (armTimer) { clearTimeout(armTimer); armTimer = null; }
    armedKey = null;
  }
  function scheduleCheck(d) {
    if (conflictTimer) { clearTimeout(conflictTimer); conflictTimer = null; }
    if (!d.windows.length) { setConflict('empty'); return; }
    setConflict('checking');
    conflictTimer = setTimeout(function () { runCheck(d); }, DEBOUNCE_MS);
  }
  function runCheck(d) {
    var seq = ++conflictSeq;
    var sig = JSON.stringify([d.profileId, d.windows, d.holidays]);
    var payload = { windows: cloneList(d.windows), holidays: d.holidays.slice() };
    var p;
    try { p = KF9.post('/api/conflicts', payload); } catch (e) { setConflict('error'); return; }
    if (!p || typeof p.then !== 'function') { setConflict('error'); return; }
    p.then(function (data) {
      if (seq !== conflictSeq) return;
      var now = readDraft();
      if (!now || JSON.stringify([now.profileId, now.windows, now.holidays]) !== sig) return;
      var raw = data && Array.isArray(data.conflicts) ? data.conflicts : null;
      if (!raw) { setConflict('error'); return; }
      var wins = d.windows;
      var list = [];
      raw.forEach(function (c) {
        if (!c || typeof c.first !== 'number' || typeof c.second !== 'number' ||
          typeof c.winner !== 'number' || !Array.isArray(c.days)) return;
        var wa = wins[c.first], wb = wins[c.second], ww = wins[c.winner];
        if (!wa || !wb || !ww) return;
        list.push({ a: c.first + 1, b: c.second + 1, w: c.winner + 1, days: c.days,
          kw: ww.kind, kl: c.winner === c.first ? wb.kind : wa.kind });
      });
      if (raw.length && !list.length) { setConflict('error'); return; }
      if (!list.length) { setConflict('ok'); return; }
      setConflict('found', list);
    }, function () { if (seq === conflictSeq) setConflict('error'); });
  }
  function setConflict(state, list) {
    ui.conflictTitle.textContent = txt('checkTitle');
    ui.conflictList.textContent = '';
    if (state === 'checking') { ui.conflictStatus.textContent = txt('checking'); return; }
    if (state === 'empty') { ui.conflictStatus.textContent = txt('noWindows'); return; }
    if (state === 'error') { ui.conflictStatus.textContent = txt('checkFailed'); return; }
    if (state === 'ok') { ui.conflictStatus.textContent = txt('noOverlaps'); return; }
    ui.conflictStatus.textContent = txt('someOverlaps', { n: list.length });
    list.forEach(function (c) {
      var li = h('li', 'planner-overlap');
      li.setAttribute('data-testid', 'planner-overlap');
      var reason = c.kw === c.kl ? txt('reasonLater', { w: c.w })
        : txt('reasonKind', { w: c.w, kw: kindName(c.kw), kl: kindName(c.kl) });
      li.textContent = txt('conflictLine', {
        a: c.a, b: c.b, days: c.days.map(dayShort).join(', '), reason: reason
      });
      ui.conflictList.appendChild(li);
    });
  }
  function syncSelection() {
    var blocks = ui.grid.querySelectorAll('.win-block');
    for (var i = 0; i < blocks.length; i++) {
      var on = parseInt(blocks[i].getAttribute('data-index'), 10) === sel;
      if (on) blocks[i].classList.add('selected'); else blocks[i].classList.remove('selected');
      blocks[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }
  function render() {
    if (!document.body) return;
    root = document.getElementById('weekly-planner');
    if (!root) return;
    if (!built || !ui || ui.rootEl !== root) built = false;
    if (!built) buildSkeleton();
    var ready = kfReady();
    var d = readDraft();
    ui.title.textContent = txt('title');
    ui.hint.textContent = txt('hint');
    ui.tplLegend.textContent = txt('templates');
    ui.tplHint.textContent = txt('tplHint');
    ui.addBtn.textContent = txt('addWindow');
    TEMPLATES.forEach(function (tpl) {
      var b = ui.tplButtons[tpl.key];
      b.disabled = !ready;
      if (armedKey !== tpl.key) {
        b.textContent = txt(tpl.label);
        b.setAttribute('aria-pressed', 'false');
        b.classList.remove('armed');
      }
    });
    var full = !!d && d.windows.length >= MAX_WINDOWS;
    ui.addBtn.disabled = !ready || full;
    ui.barNote.textContent = full ? txt('maxWindows') : '';
    if (!d) {
      sel = -1; gridSig = null; editorSig = null; draftSig = null;
      disarm();
      ui.note.hidden = false; ui.note.textContent = txt('notReady');
      ui.grid.textContent = '';
      ui.editor.hidden = true;
      ui.meta.textContent = '';
      ui.conflictTitle.textContent = txt('checkTitle');
      ui.conflictStatus.textContent = txt('notReady');
      ui.conflictList.textContent = '';
      return;
    }
    ui.note.hidden = true;
    var dsig = JSON.stringify([d.profileId, d.windows, d.holidays, lang()]);
    if (dsig !== gridSig) { gridSig = dsig; buildGrid(d); }
    var esig = JSON.stringify([d.profileId, lang(), sel, sel >= 0 ? d.windows[sel] : null]);
    if (esig !== editorSig) { editorSig = esig; buildEditor(d); }
    syncSelection();
    var nonEmpty = d.holidays.filter(function (x) { return !!x; }).length;
    ui.meta.textContent = d.windows.length + ' ' + txt('wWord') + ' · ' + nonEmpty + ' ' + txt('hWord');
    if (dsig !== draftSig) { draftSig = dsig; scheduleCheck(d); }
  }
  window.renderPlanner = render;
  window.addEventListener('kidfw-language', render);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', render);
  else render();
})();
