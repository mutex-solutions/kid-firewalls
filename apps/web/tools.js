(function () {
  'use strict';

  var CONFIG_SCHEMA = 'kidfw.config/1';
  var MAX_CONFIG_BYTES = 262144;
  var MAX_JSON_DEPTH = 32;
  var SERVICES = ['facebook', 'instagram', 'youtube', 'zalo', 'tiktok'];
  var KINDS = ['short', 'ordinary', 'chat', 'call'];
  var WINDOW_KINDS = ['study', 'bedtime', 'weekend', 'holiday'];
  var SCHED_SERVICES = ['facebook', 'youtube', 'instagram', 'zalo', 'tiktok', 'all'];
  var RULES = ['allow', 'limit', 'block'];
  var OUTCOMES = ['allowed', 'limited', 'unavailable', 'blocked', 'paused'];
  var SOURCES = ['exception', 'holiday', 'bedtime', 'study', 'weekend', 'downtime', 'base'];
  var NAME_RE = /^[A-Za-z0-9 _-]{1,32}$/;
  var TIME_RE = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;
  var DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  var SEP = '\u001f';

  var TEXT = {
    en: {
      eyebrow_sim: 'Policy simulator',
      title_sim: 'Preview a rule decision',
      desc_sim: 'Try a synthetic service sample at a chosen date and time. The simulator only reads the current server state and never changes a profile, schedule or device.',
      lbl_device: 'Device',
      lbl_date: 'Date (YYYY-MM-DD)',
      lbl_time: 'Time (HH:MM)',
      lbl_service: 'Service',
      lbl_kind: 'Sample kind',
      lbl_signal: 'Signal available',
      hint_signal: 'Used for short samples under a limit rule.',
      hint_sim: 'Date and time are interpreted in the server timezone Asia/Ho_Chi_Minh. Past minutes are never simulated with current exceptions.',
      btn_simulate: 'Simulate',
      btn_simulating: 'Simulating…',
      svc_facebook: 'Facebook',
      svc_instagram: 'Instagram',
      svc_youtube: 'YouTube',
      svc_zalo: 'Zalo',
      svc_tiktok: 'TikTok',
      kind_short: 'Short clip / short use',
      kind_ordinary: 'Ordinary use',
      kind_chat: 'Chat',
      kind_call: 'Call',
      sim_loading: 'Checking the current rules…',
      sim_err_date: 'Enter a real date in YYYY-MM-DD format.',
      sim_err_time: 'Enter a time in HH:MM format (00:00–23:59).',
      sim_err_label: 'Choose an active device.',
      sim_err_service: 'Choose a valid service.',
      sim_err_kind: 'Choose a valid sample kind.',
      sim_err_response: 'The simulator returned an unexpected response.',
      sim_err_generic: 'Simulation failed.',
      sim_no_devices: 'No active device to simulate. Pair a device first.',
      result_title: 'Simulation result',
      res_outcome: 'Outcome',
      res_rule: 'Effective rule',
      res_source: 'Source / winner',
      res_window: 'Winning window',
      res_profile: 'Profile',
      res_device: 'Device',
      res_when: 'Evaluated date & time',
      res_timezone: 'Timezone',
      res_explanation: 'Explanation',
      service_all: 'all services',
      res_context_pattern: '{service} on {device} at {date} {time} ({tz})',
      res_win_sentence: '{outcome} — {kind} #{number} ({time}, {service}; rule: {rule}) applies first.',
      res_win_fallback_sentence: '{outcome} — {kind} #{number} applies first for {service} (rule: {rule}).',
      res_base_sentence: '{outcome} — base policy applies to {service} (rule: {rule}).',
      res_exception_sentence: '{outcome} — active exception applies to {service} (rule: {rule}).',
      res_exception_until_sentence: '{outcome} — active exception applies to {service} until {until} (rule: {rule}).',
      res_downtime_sentence: '{outcome} — downtime window {time} applies (rule: {rule}).',
      res_fallback_sentence: '{outcome} — {source} applies (rule: {rule}).',
      res_summary_pattern: '{service} on {device} at {date} {time} ({tz}): {outcome} — source: {source}, rule: {rule}, {winner}.',
      outcome_allowed: 'Allowed',
      outcome_limited: 'Limited',
      outcome_unavailable: 'Unavailable',
      outcome_blocked: 'Blocked',
      outcome_paused: 'Paused',
      source_exception: 'Exception',
      source_holiday: 'Holiday window',
      source_bedtime: 'Bedtime window',
      source_study: 'Study window',
      source_weekend: 'Weekend window',
      source_downtime: 'Downtime',
      source_base: 'Base policy',
      rule_allow: 'Allow',
      rule_limit: 'Limit',
      rule_block: 'Block',
      rule_all: 'All services',
      winner_none: 'No window — base policy',
      winner_window: 'Window #{index}',
      state_wait: 'Waiting for server state…',

      eyebrow_bulk: 'Bulk action',
      title_bulk: 'Bulk device assignment',
      desc_bulk: 'Move several active devices to one profile in a single all-or-nothing update. This checklist is separate from the per-row selector in the roster.',
      legend_bulk_devices: 'Devices to assign',
      lbl_bulk_profile: 'Target profile',
      bulk_currently: 'Currently: {profile}',
      bulk_hint_none: 'Select one or more active devices.',
      bulk_hint_count: '{n} selected.',
      bulk_hint_count_noop: '{n} selected; all are already on this profile.',
      bulk_hint_some_noop: '{n} selected; {k} already on this profile and will stay unchanged.',
      bulk_no_devices: 'No active devices to assign. Pair a device first.',
      bulk_btn_assign: 'Assign selected devices',
      bulk_btn_assigning: 'Assigning…',
      bulk_btn_clear: 'Clear selection',
      bulk_note: 'All-or-nothing: if any selected device is invalid, missing or revoked, nothing is assigned. Devices already on the target profile stay unchanged, and a selection with no changes is rejected. The whole batch uses one global version bump.',
      bulk_loading: 'Assigning selected devices…',
      bulk_err_none: 'Select at least one active device.',
      bulk_err_profile: 'Choose a target profile that still exists.',
      bulk_err_state: 'Waiting for the server state. Try again when it is ready.',
      bulk_err_generic: 'Bulk assignment failed.',
      bulk_err_stale: 'Server state changed since you selected devices (v{expected} → v{current}). Nothing was overwritten; clear the selection and choose devices again against the latest state.',
      bulk_success: 'Assigned {n} device(s) to {profile}.',
      bulk_pruned: 'Some selected devices are no longer active and were removed from the selection: {labels}.',

      eyebrow_cfg: 'Backup & restore',
      title_cfg: 'Configuration export & restore',
      desc_cfg: 'Download a portable copy of profiles, or merge profiles back from a JSON file. Files never contain device labels, assignments, grants, requests, audit history, timestamps or credentials.',
      h_export: 'Export configuration',
      desc_export: 'The download is generated from the server export API as {schema}; it contains only profiles with their policy and schedule.',
      btn_export: 'Download configuration JSON',
      btn_exporting: 'Preparing download…',
      export_file_name: 'kidfw-config.json',
      export_status: 'Downloaded {n} profile(s) as {file}.',
      export_err_shape: 'The server returned an invalid configuration export: {detail}',
      export_err_generic: 'Export failed.',
      h_restore: 'Restore from file',
      restore_rules_title: 'Merge rules (read before confirming)',
      rule_merge: 'Restore merges atomically by stable profile ID: an existing ID receives the file’s name, policy and schedule.',
      rule_history: 'A profile whose settings change receives a new policy history entry; unchanged profiles are untouched.',
      rule_missing: 'Profiles present in the file but missing on the server are added; extra profiles already on the server are kept so device bindings stay intact.',
      rule_keep: 'Pairing, devices, assignments, exceptions, requests and audit records stay as they are; only affected devices are touched.',
      rule_reject: 'The entire restore is rejected for a malformed file, duplicate final names, a stale global version, or when nothing would change.',
      rule_confirm: 'Nothing is applied until you tick the confirmation box and press Restore configuration.',
      lbl_cfg_file: 'Configuration file (.json, max 256 KiB)',
      cfg_file_hint: 'Choose an exported kidfw.config/1 JSON file. It is read locally in this page until you confirm or clear it.',
      cfg_preview_meta: '{file} · {size} bytes · {n} profile(s)',
      cfg_preview_title: 'Profiles in this file',
      cfg_preview_updates: 'updates existing profile',
      cfg_preview_new: 'new profile (will be added)',
      cfg_confirm_label: 'I understand the merge rules and confirm restoring this file into the current server state.',
      cfg_restore_btn: 'Restore configuration',
      cfg_restoring: 'Restoring configuration…',
      cfg_clear_btn: 'Clear file',
      cfg_pending_ready: 'Ready to restore after confirmation.',
      cfg_err_file_size: 'File is larger than 262144 bytes and was not read.',
      cfg_err_json: 'The file is not valid strict JSON: {detail}',
      cfg_err_shape: 'This is not a valid kidfw.config/1 configuration file: {detail}',
      cfg_err_dupe_name: 'The merged configuration would contain duplicate profile name “{name}”.',
      cfg_err_max_profiles: 'The merged configuration would exceed the maximum of {max} profiles.',
      cfg_err_state: 'Waiting for the server state. Try again when it is ready.',
      cfg_err_confirm: 'Tick the confirmation box before restoring.',
      cfg_err_no_file: 'Choose a valid configuration file first.',
      cfg_err_read: 'Could not read the selected file.',
      cfg_err_generic: 'Restore failed.',
      cfg_err_stale: 'Server state changed since this file was previewed (v{expected} → v{current}). Restore was not applied; nothing was overwritten. Clear the file and choose it again to preview against the latest state.',
      cfg_restored: 'Restored configuration from {file}: {n} profile(s) processed. Pairing, requests and other state were preserved.'
    },
    vi: {
      eyebrow_sim: 'Trình mô phỏng chính sách',
      title_sim: 'Xem trước quyết định quy tắc',
      desc_sim: 'Thử một mẫu dịch vụ tổng hợp tại ngày và giờ đã chọn. Trình mô phỏng chỉ đọc trạng thái máy chủ hiện tại, không thay đổi hồ sơ, lịch hay thiết bị.',
      lbl_device: 'Thiết bị',
      lbl_date: 'Ngày (YYYY-MM-DD)',
      lbl_time: 'Giờ (HH:MM)',
      lbl_service: 'Dịch vụ',
      lbl_kind: 'Loại mẫu',
      lbl_signal: 'Có tín hiệu',
      hint_signal: 'Dùng cho mẫu ngắn khi quy tắc là giới hạn.',
      hint_sim: 'Ngày và giờ được hiểu theo múi giờ máy chủ Asia/Ho_Chi_Minh. Không mô phỏng phút đã qua bằng ngoại lệ hiện tại.',
      btn_simulate: 'Mô phỏng',
      btn_simulating: 'Đang mô phỏng…',
      svc_facebook: 'Facebook',
      svc_instagram: 'Instagram',
      svc_youtube: 'YouTube',
      svc_zalo: 'Zalo',
      svc_tiktok: 'TikTok',
      kind_short: 'Clip ngắn / dùng ngắn',
      kind_ordinary: 'Sử dụng thông thường',
      kind_chat: 'Trò chuyện',
      kind_call: 'Cuộc gọi',
      sim_loading: 'Đang kiểm tra quy tắc hiện tại…',
      sim_err_date: 'Nhập ngày hợp lệ theo định dạng YYYY-MM-DD.',
      sim_err_time: 'Nhập giờ theo định dạng HH:MM (00:00–23:59).',
      sim_err_label: 'Chọn một thiết bị đang hoạt động.',
      sim_err_service: 'Chọn dịch vụ hợp lệ.',
      sim_err_kind: 'Chọn loại mẫu hợp lệ.',
      sim_err_response: 'Trình mô phỏng trả về phản hồi không như mong đợi.',
      sim_err_generic: 'Mô phỏng thất bại.',
      sim_no_devices: 'Không có thiết bị đang hoạt động để mô phỏng. Hãy ghép nối thiết bị trước.',
      result_title: 'Kết quả mô phỏng',
      res_outcome: 'Kết quả',
      res_rule: 'Quy tắc hiệu lực',
      res_source: 'Nguồn / quy tắc thắng',
      res_window: 'Khung thắng',
      res_profile: 'Hồ sơ',
      res_device: 'Thiết bị',
      res_when: 'Ngày & giờ đánh giá',
      res_timezone: 'Múi giờ',
      res_explanation: 'Giải thích',
      service_all: 'tất cả dịch vụ',
      res_context_pattern: '{service} trên {device} lúc {date} {time} ({tz})',
      res_win_sentence: '{outcome} — {kind} #{number} ({time}, {service}; quy tắc: {rule}) được ưu tiên.',
      res_win_fallback_sentence: '{outcome} — {kind} #{number} được ưu tiên cho {service} (quy tắc: {rule}).',
      res_base_sentence: '{outcome} — chính sách gốc áp dụng cho {service} (quy tắc: {rule}).',
      res_exception_sentence: '{outcome} — ngoại lệ đang hiệu lực áp dụng cho {service} (quy tắc: {rule}).',
      res_exception_until_sentence: '{outcome} — ngoại lệ đang hiệu lực áp dụng cho {service} đến {until} (quy tắc: {rule}).',
      res_downtime_sentence: '{outcome} — khung tạm dừng {time} đang áp dụng (quy tắc: {rule}).',
      res_fallback_sentence: '{outcome} — {source} đang áp dụng (quy tắc: {rule}).',
      res_summary_pattern: '{service} trên {device} lúc {date} {time} ({tz}): {outcome} — nguồn: {source}, quy tắc: {rule}, {winner}.',
      outcome_allowed: 'Được phép',
      outcome_limited: 'Giới hạn',
      outcome_unavailable: 'Không khả dụng',
      outcome_blocked: 'Bị chặn',
      outcome_paused: 'Tạm dừng',
      source_exception: 'Ngoại lệ',
      source_holiday: 'Khung ngày lễ',
      source_bedtime: 'Khung giờ ngủ',
      source_study: 'Khung học tập',
      source_weekend: 'Khung cuối tuần',
      source_downtime: 'Khung tạm dừng',
      source_base: 'Chính sách gốc',
      rule_allow: 'Cho phép',
      rule_limit: 'Giới hạn',
      rule_block: 'Chặn',
      rule_all: 'Tất cả dịch vụ',
      winner_none: 'Không có khung — chính sách gốc',
      winner_window: 'Khung #{index}',
      state_wait: 'Đang chờ trạng thái máy chủ…',

      eyebrow_bulk: 'Thao tác hàng loạt',
      title_bulk: 'Gán thiết bị hàng loạt',
      desc_bulk: 'Chuyển nhiều thiết bị đang hoạt động sang một hồ sơ trong một lần cập nhật được tất cả hoặc không gì cả. Danh sách này tách biệt với bộ chọn từng hàng trong bảng thiết bị.',
      legend_bulk_devices: 'Thiết bị cần gán',
      lbl_bulk_profile: 'Hồ sơ đích',
      bulk_currently: 'Hiện tại: {profile}',
      bulk_hint_none: 'Chọn một hoặc nhiều thiết bị đang hoạt động.',
      bulk_hint_count: 'Đã chọn {n}.',
      bulk_hint_count_noop: 'Đã chọn {n}; tất cả đều đã ở hồ sơ này.',
      bulk_hint_some_noop: 'Đã chọn {n}; {k} thiết bị đã ở hồ sơ này và sẽ giữ nguyên.',
      bulk_no_devices: 'Không có thiết bị đang hoạt động để gán. Hãy ghép nối thiết bị trước.',
      bulk_btn_assign: 'Gán các thiết bị đã chọn',
      bulk_btn_assigning: 'Đang gán…',
      bulk_btn_clear: 'Bỏ chọn',
      bulk_note: 'Tất cả hoặc không gì cả: nếu bất kỳ thiết bị nào không hợp lệ, không tồn tại hoặc đã bị thu hồi, sẽ không thiết bị nào được gán. Thiết bị đã ở hồ sơ đích được giữ nguyên, và lựa chọn không có thay đổi sẽ bị từ chối. Cả lô dùng chung một lần tăng phiên bản toàn cục.',
      bulk_loading: 'Đang gán các thiết bị đã chọn…',
      bulk_err_none: 'Chọn ít nhất một thiết bị đang hoạt động.',
      bulk_err_profile: 'Chọn hồ sơ đích còn tồn tại.',
      bulk_err_state: 'Đang chờ trạng thái máy chủ. Hãy thử lại khi sẵn sàng.',
      bulk_err_generic: 'Gán hàng loạt thất bại.',
      bulk_err_stale: 'Trạng thái máy chủ đã thay đổi kể từ khi bạn chọn thiết bị (v{expected} → v{current}). Không có gì bị ghi đè; hãy bỏ chọn rồi chọn lại thiết bị theo trạng thái mới nhất.',
      bulk_success: 'Đã gán {n} thiết bị vào {profile}.',
      bulk_pruned: 'Một số thiết bị đã chọn không còn hoạt động và đã bị bỏ khỏi lựa chọn: {labels}.',

      eyebrow_cfg: 'Sao lưu & khôi phục',
      title_cfg: 'Xuất & khôi phục cấu hình',
      desc_cfg: 'Tải bản sao hồ sơ hoặc hợp nhất hồ sơ trở lại từ tệp JSON. Tệp không bao giờ chứa nhãn thiết bị, phân công, quyền tạm thời, yêu cầu, lịch sử kiểm toán, dấu thời gian hay thông tin xác thực.',
      h_export: 'Xuất cấu hình',
      desc_export: 'Tệp tải xuống được tạo từ API xuất cấu hình của máy chủ theo lược đồ {schema}; chỉ gồm hồ sơ cùng chính sách và lịch của chúng.',
      btn_export: 'Tải tệp JSON cấu hình',
      btn_exporting: 'Đang chuẩn bị tệp…',
      export_file_name: 'kidfw-config.json',
      export_status: 'Đã tải {n} hồ sơ thành {file}.',
      export_err_shape: 'Máy chủ trả về tệp cấu hình không hợp lệ: {detail}',
      export_err_generic: 'Xuất cấu hình thất bại.',
      h_restore: 'Khôi phục từ tệp',
      restore_rules_title: 'Quy tắc hợp nhất (đọc trước khi xác nhận)',
      rule_merge: 'Khôi phục hợp nhất nguyên tử theo ID hồ sơ ổn định: ID đã tồn tại nhận tên, chính sách và lịch từ tệp.',
      rule_history: 'Hồ sơ có cài đặt thay đổi sẽ có thêm một mục lịch sử chính sách; hồ sơ không đổi được giữ nguyên.',
      rule_missing: 'Hồ sơ có trong tệp nhưng chưa có trên máy chủ sẽ được thêm; hồ sơ thừa trên máy chủ được giữ lại để bảo toàn liên kết thiết bị.',
      rule_keep: 'Ghép nối, thiết bị, phân công, ngoại lệ, yêu cầu và lịch sử kiểm toán được giữ nguyên; chỉ thiết bị bị ảnh hưởng mới được chạm tới.',
      rule_reject: 'Toàn bộ thao tác khôi phục bị từ chối nếu tệp sai, tên cuối bị trùng, phiên bản toàn cục đã cũ, hoặc không có gì thay đổi.',
      rule_confirm: 'Không có gì được áp dụng cho đến khi bạn tích ô xác nhận và nhấn Khôi phục cấu hình.',
      lbl_cfg_file: 'Tệp cấu hình (.json, tối đa 256 KiB)',
      cfg_file_hint: 'Chọn tệp JSON kidfw.config/1 đã xuất. Tệp chỉ được đọc cục bộ trong trang này cho đến khi bạn xác nhận hoặc xóa.',
      cfg_preview_meta: '{file} · {size} byte · {n} hồ sơ',
      cfg_preview_title: 'Các hồ sơ trong tệp này',
      cfg_preview_updates: 'cập nhật hồ sơ hiện có',
      cfg_preview_new: 'hồ sơ mới (sẽ được thêm)',
      cfg_confirm_label: 'Tôi đã hiểu quy tắc hợp nhất và xác nhận khôi phục tệp này vào trạng thái máy chủ hiện tại.',
      cfg_restore_btn: 'Khôi phục cấu hình',
      cfg_restoring: 'Đang khôi phục cấu hình…',
      cfg_clear_btn: 'Xóa tệp đã chọn',
      cfg_pending_ready: 'Sẵn sàng khôi phục sau khi xác nhận.',
      cfg_err_file_size: 'Tệp lớn hơn 262144 byte nên không được đọc.',
      cfg_err_json: 'Tệp không phải JSON nghiêm ngặt hợp lệ: {detail}',
      cfg_err_shape: 'Đây không phải tệp cấu hình kidfw.config/1 hợp lệ: {detail}',
      cfg_err_dupe_name: 'Cấu hình sau khi hợp nhất sẽ có tên hồ sơ trùng lặp “{name}”.',
      cfg_err_max_profiles: 'Cấu hình sau khi hợp nhất sẽ vượt quá giới hạn {max} hồ sơ.',
      cfg_err_state: 'Đang chờ trạng thái máy chủ. Hãy thử lại khi sẵn sàng.',
      cfg_err_confirm: 'Hãy tích ô xác nhận trước khi khôi phục.',
      cfg_err_no_file: 'Hãy chọn một tệp cấu hình hợp lệ trước.',
      cfg_err_read: 'Không thể đọc tệp đã chọn.',
      cfg_err_generic: 'Khôi phục thất bại.',
      cfg_err_stale: 'Trạng thái máy chủ đã thay đổi kể từ khi tệp này được xem trước (v{expected} → v{current}). Cấu hình chưa được khôi phục và không có gì bị ghi đè. Hãy xóa tệp và chọn lại để xem trước theo trạng thái mới nhất.',
      cfg_restored: 'Đã khôi phục cấu hình từ {file}: xử lý {n} hồ sơ. Ghép nối, yêu cầu và trạng thái khác được giữ nguyên.'
    }
  };

  var sim = {
    root: null, wrap: null, els: null, bindings: [],
    values: { label: '', date: '', time: '', service: 'facebook', kind: 'ordinary', signal: false },
    defaultsApplied: false, deviceSig: null, result: null, error: null, status: 'idle', seq: 0, pending: false
  };
  var bulk = {
    root: null, wrap: null, els: null, bindings: [],
    selected: {}, profileId: '', profileSig: null, deviceEls: {}, orderSig: null,
    baseVersion: null, busy: false, error: null, success: null
  };
  var config = {
    root: null, wrap: null, els: null, bindings: [],
    exportBusy: false, exportStatus: null, exportError: null,
    restoreBusy: false, pending: null, confirmChecked: false, restoreStatus: null, restoreError: null,
    fileSeq: 0, pendingSeq: 0, previewSig: null, hasFileSelection: false
  };

  function readLang() {
    var kf = window.KF9;
    var value = 'en';
    try {
      if (kf && typeof kf.lang === 'function') value = kf.lang();
      else if (typeof window.KF9Lang === 'function') value = window.KF9Lang();
    } catch (err) {
      value = 'en';
    }
    return value === 'vi' ? 'vi' : 'en';
  }

  function dict() { return TEXT[readLang()]; }

  function msg(key, vars) { return { key: key, vars: vars || null }; }
  function rawMsg(text) { return { raw: String(text) }; }

  function formatMsg(m) {
    if (!m) return '';
    if (m.raw !== undefined) return m.raw;
    var T = dict();
    var s = T[m.key];
    if (s === undefined) return String(m.key || '');
    if (m.vars) {
      s = s.replace(/\{(\w+)\}/g, function (_, k) {
        return m.vars[k] !== undefined && m.vars[k] !== null ? String(m.vars[k]) : '{' + k + '}';
      });
    }
    return s;
  }

  function tr(key, vars) { return formatMsg(msg(key, vars)); }

  function errorMsg(err, fallbackKey) {
    if (err && typeof err.message === 'string' && err.message.replace(/\s+/g, '')) {
      return rawMsg(err.message);
    }
    return msg(fallbackKey);
  }

  function make(tag, opts) {
    var node = document.createElement(tag);
    if (!opts) return node;
    if (opts.id) node.id = opts.id;
    if (opts.className) node.className = opts.className;
    if (opts.type) {
      try { node.type = opts.type; } catch (err) { node.setAttribute('type', opts.type); }
    }
    if (opts.text !== undefined) node.textContent = String(opts.text);
    if (opts.testid) node.setAttribute('data-testid', opts.testid);
    if (opts.attrs) {
      Object.keys(opts.attrs).forEach(function (key) {
        var value = opts.attrs[key];
        if (value === true) node.setAttribute(key, '');
        else if (value !== false && value !== null && value !== undefined) node.setAttribute(key, String(value));
      });
    }
    return node;
  }

  function bind(list, node, key) {
    list.push({ node: node, key: key });
    node.textContent = dict()[key] !== undefined ? dict()[key] : key;
    return node;
  }

  function applyBindings(list) {
    var T = dict();
    for (var i = 0; i < list.length; i++) {
      var b = list[i];
      if (b.node && b.node.textContent !== T[b.key]) b.node.textContent = T[b.key] !== undefined ? T[b.key] : b.key;
    }
  }

  function fieldLabel(list, forId, key) {
    return bind(list, make('label', { attrs: { 'for': forId } }), key);
  }

  function makeOption(value, key, bindings) {
    var opt = document.createElement('option');
    opt.value = value;
    opt.textContent = dict()[key] !== undefined ? dict()[key] : key;
    if (bindings) bindings.push({ node: opt, key: key });
    return opt;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function setSelect(select, value) {
    var target = value === undefined || value === null ? '' : String(value);
    if (select.value !== target) select.value = target;
  }

  function setValue(input, value) {
    var target = value === undefined || value === null ? '' : String(value);
    if (input.value !== target) input.value = target;
  }

  function setChecked(input, value) {
    var target = !!value;
    if (input.checked !== target) input.checked = target;
  }

  function setHidden(node, hidden) {
    if (node.hidden !== !!hidden) node.hidden = !!hidden;
  }

  function slug(value) {
    var out = String(value).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    return out || 'device';
  }

  function isObject(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
  }

  function isInt(value) {
    return typeof value === 'number' && isFinite(value) && Math.floor(value) === value;
  }

  function keysExactly(obj, keys) {
    var got = Object.keys(obj).sort();
    var want = keys.slice().sort();
    if (got.length !== want.length) return false;
    for (var i = 0; i < want.length; i++) if (got[i] !== want[i]) return false;
    return true;
  }

  function validDate(value) {
    if (typeof value !== 'string' || !DATE_RE.test(value)) return false;
    var parts = value.split('-');
    var y = +parts[0], m = +parts[1], d = +parts[2];
    var dt = new Date(Date.UTC(y, m - 1, d));
    return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
  }

  function getKF9() { return window.KF9; }

  function stateReady(s) {
    return !!s && typeof s === 'object' &&
      typeof s.version === 'number' && isFinite(s.version) &&
      Array.isArray(s.profiles) && Array.isArray(s.devices);
  }

  function getState() {
    var kf = getKF9();
    if (!kf || typeof kf.state !== 'function') return null;
    try {
      var s = kf.state();
      return stateReady(s) ? s : null;
    } catch (err) {
      return null;
    }
  }

  function kfCall(method, args) {
    var kf = getKF9();
    if (!kf || typeof kf[method] !== 'function') {
      return Promise.reject(new Error('Tools API is not available.'));
    }
    try {
      return Promise.resolve(kf[method].apply(kf, args));
    } catch (err) {
      return Promise.reject(err);
    }
  }

  function activeDevices(s) {
    if (!s || !Array.isArray(s.devices)) return [];
    return s.devices.filter(function (d) {
      return d && typeof d.label === 'string' && d.label.length > 0 && d.status !== 'revoked';
    });
  }

  function profilesOf(s) {
    if (!s || !Array.isArray(s.profiles)) return [];
    return s.profiles.filter(function (p) {
      return p && typeof p.id === 'string' && p.id.length > 0 && typeof p.name === 'string';
    });
  }

  function profileNameOf(s, id) {
    var list = profilesOf(s);
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i].name;
    return '';
  }

  function serverLocalParts(iso, tz) {
    if (typeof iso !== 'string' || !iso) return null;
    var d = new Date(iso);
    if (isNaN(d.getTime())) return null;
    var zone = typeof tz === 'string' && tz ? tz : 'Asia/Ho_Chi_Minh';
    try {
      if (typeof Intl !== 'undefined' && Intl.DateTimeFormat) {
        var fmt = new Intl.DateTimeFormat('en-CA', {
          timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
          hour: '2-digit', minute: '2-digit', hour12: false
        });
        var parts = {};
        fmt.formatToParts(d).forEach(function (p) { parts[p.type] = p.value; });
        var hour = parts.hour === '24' ? '00' : parts.hour;
        if (parts.year && parts.month && parts.day && hour && parts.minute) {
          return { date: parts.year + '-' + parts.month + '-' + parts.day, time: hour + ':' + parts.minute };
        }
      }
    } catch (err) { /* fall back to the fixed UTC+7 lab zone */ }
    var local = new Date(d.getTime() + 7 * 3600000);
    function pad(n) { return (n < 10 ? '0' : '') + n; }
    return {
      date: local.getUTCFullYear() + '-' + pad(local.getUTCMonth() + 1) + '-' + pad(local.getUTCDate()),
      time: pad(local.getUTCHours()) + ':' + pad(local.getUTCMinutes())
    };
  }

  /* ── Strict JSON parsing and config validation (mirrors server rules) ── */

  function strictJsonParse(text) {
    var i = 0;
    var n = text.length;

    function fail(message) { throw new Error(message); }

    function ws() {
      while (i < n) {
        var c = text.charCodeAt(i);
        if (c === 32 || c === 9 || c === 10 || c === 13) i++;
        else break;
      }
    }

    function parseString() {
      if (text.charAt(i) !== '"') fail('expected string');
      var start = i;
      i++;
      while (i < n) {
        var ch = text.charAt(i);
        if (ch === '"') {
          i++;
          var token = text.slice(start, i);
          try { return JSON.parse(token); } catch (err) { fail('invalid string'); }
        }
        if (ch === '\\') {
          i++;
          if (i >= n) fail('unterminated escape');
          var esc = text.charAt(i);
          if ('"\\/bfnrt'.indexOf(esc) >= 0) i++;
          else if (esc === 'u') {
            var hex = text.slice(i + 1, i + 5);
            if (!/^[0-9a-fA-F]{4}$/.test(hex)) fail('invalid unicode escape');
            i += 5;
          } else fail('invalid escape');
        } else if (ch.charCodeAt(0) < 32) {
          fail('control character in string');
        } else {
          i++;
        }
      }
      fail('unterminated string');
    }

    function parseNumber() {
      var match = /^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/.exec(text.slice(i));
      if (!match) fail('invalid number');
      i += match[0].length;
      return Number(match[0]);
    }

    function parseObject(depth) {
      i++;
      var obj = Object.create(null);
      ws();
      if (text.charAt(i) === '}') { i++; return obj; }
      while (true) {
        ws();
        if (text.charAt(i) !== '"') fail('expected object key');
        var key = parseString();
        if (Object.prototype.hasOwnProperty.call(obj, key)) fail('duplicate key: ' + key);
        ws();
        if (text.charAt(i) !== ':') fail('expected colon');
        i++;
        obj[key] = parseValue(depth);
        ws();
        var ch = text.charAt(i);
        if (ch === ',') { i++; continue; }
        if (ch === '}') { i++; return obj; }
        fail('expected comma or closing brace');
      }
    }

    function parseArray(depth) {
      i++;
      var arr = [];
      ws();
      if (text.charAt(i) === ']') { i++; return arr; }
      while (true) {
        arr.push(parseValue(depth));
        ws();
        var ch = text.charAt(i);
        if (ch === ',') { i++; continue; }
        if (ch === ']') { i++; return arr; }
        fail('expected comma or closing bracket');
      }
    }

    function parseValue(depth) {
      if (depth > MAX_JSON_DEPTH) fail('nesting too deep');
      ws();
      if (i >= n) fail('unexpected end of JSON');
      var c = text.charAt(i);
      if (c === '{') return parseObject(depth + 1);
      if (c === '[') return parseArray(depth + 1);
      if (c === '"') return parseString();
      if (text.slice(i, i + 4) === 'true') { i += 4; return true; }
      if (text.slice(i, i + 5) === 'false') { i += 5; return false; }
      if (text.slice(i, i + 4) === 'null') { i += 4; return null; }
      if (c === '-' || (c >= '0' && c <= '9')) return parseNumber();
      fail('unexpected token');
    }

    var result = parseValue(0);
    ws();
    if (i !== n) fail('trailing data after JSON value');
    return result;
  }

  function validatePolicyShape(p) {
    if (!isObject(p)) return 'policy must be an object';
    if (!keysExactly(p, ['schema', 'revision', 'startHour', 'endHour', 'downtimeEnabled', 'services'])) {
      return 'policy keys must be exactly schema, revision, startHour, endHour, downtimeEnabled, services';
    }
    if (p.schema !== 'kidfw.lab/1') return 'policy schema must be "kidfw.lab/1"';
    if (!isInt(p.revision) || p.revision < 1 || p.revision > 2147483647) return 'policy revision must be an integer in 1..2147483647';
    if (!isInt(p.startHour) || p.startHour < 0 || p.startHour > 23) return 'policy startHour must be an integer in 0..23';
    if (!isInt(p.endHour) || p.endHour < 0 || p.endHour > 23) return 'policy endHour must be an integer in 0..23';
    if (p.startHour === p.endHour) return 'policy startHour and endHour must differ';
    if (typeof p.downtimeEnabled !== 'boolean') return 'policy downtimeEnabled must be a boolean';
    if (!isObject(p.services)) return 'policy services must be an object';
    if (!keysExactly(p.services, SERVICES)) return 'policy services must contain exactly the five services';
    for (var i = 0; i < SERVICES.length; i++) {
      var rule = p.services[SERVICES[i]];
      if (typeof rule !== 'string' || RULES.indexOf(rule) < 0) return 'policy service rule is invalid';
    }
    return null;
  }

  function validateScheduleShape(s) {
    if (!isObject(s)) return 'schedule must be an object';
    if (!keysExactly(s, ['windows', 'holidays'])) return 'schedule keys must be exactly windows and holidays';
    if (!Array.isArray(s.windows)) return 'schedule windows must be an array';
    if (!Array.isArray(s.holidays)) return 'schedule holidays must be an array';
    if (s.windows.length > 32) return 'schedule has more than 32 windows';
    if (s.holidays.length > 60) return 'schedule has more than 60 holidays';
    var seenH = {};
    for (var h = 0; h < s.holidays.length; h++) {
      var holiday = s.holidays[h];
      if (typeof holiday !== 'string' || !validDate(holiday)) return 'schedule holiday date is invalid';
      if (seenH[holiday]) return 'schedule holiday dates must be unique';
      seenH[holiday] = true;
    }
    for (var w = 0; w < s.windows.length; w++) {
      var win = s.windows[w];
      if (!isObject(win)) return 'schedule window must be an object';
      if (!keysExactly(win, ['kind', 'days', 'start', 'end', 'service', 'rule'])) {
        return 'window keys must be exactly kind, days, start, end, service, rule';
      }
      if (WINDOW_KINDS.indexOf(win.kind) < 0) return 'window kind is invalid';
      if (!Array.isArray(win.days) || !win.days.length) return 'window days must be a nonempty array';
      var seenD = {};
      for (var d = 0; d < win.days.length; d++) {
        var day = win.days[d];
        if (!isInt(day) || day < 1 || day > 7) return 'window days must be integers in 1..7';
        if (seenD[day]) return 'window days must be unique';
        seenD[day] = true;
      }
      if (win.kind === 'weekend') {
        for (var k = 0; k < win.days.length; k++) {
          if (win.days[k] !== 6 && win.days[k] !== 7) return 'weekend windows may start only on Saturday or Sunday';
        }
      }
      if (typeof win.start !== 'string' || !TIME_RE.test(win.start)) return 'window start must be strict HH:MM';
      if (typeof win.end !== 'string' || !TIME_RE.test(win.end)) return 'window end must be strict HH:MM';
      if (win.start === win.end) return 'window start and end must not be equal';
      if (SCHED_SERVICES.indexOf(win.service) < 0) return 'window service is invalid';
      if (RULES.indexOf(win.rule) < 0) return 'window rule is invalid';
    }
    return null;
  }

  function validateConfigShape(cfg) {
    if (!isObject(cfg)) return 'configuration must be a JSON object';
    if (!keysExactly(cfg, ['schema', 'profiles'])) return 'configuration keys must be exactly schema and profiles';
    if (cfg.schema !== CONFIG_SCHEMA) return 'schema must be "kidfw.config/1"';
    if (!Array.isArray(cfg.profiles)) return 'profiles must be an array';
    if (!cfg.profiles.length) return 'profiles must not be empty';
    if (cfg.profiles.length > 12) return 'at most 12 profiles are allowed';
    var seenIds = {};
    var seenNames = {};
    for (var i = 0; i < cfg.profiles.length; i++) {
      var p = cfg.profiles[i];
      if (!isObject(p)) return 'profile must be an object';
      if (!keysExactly(p, ['id', 'name', 'policy', 'schedule'])) return 'profile keys must be exactly id, name, policy, schedule';
      if (typeof p.id !== 'string' || !p.id.length) return 'profile id must be a nonempty string';
      if (seenIds[p.id]) return 'profile ids must be unique';
      seenIds[p.id] = true;
      if (typeof p.name !== 'string' || !NAME_RE.test(p.name)) return 'profile name is invalid';
      var lower = p.name.toLowerCase();
      if (seenNames[lower]) return 'profile names must be unique (case-insensitive)';
      seenNames[lower] = true;
      var policyError = validatePolicyShape(p.policy);
      if (policyError) return policyError;
      var scheduleError = validateScheduleShape(p.schedule);
      if (scheduleError) return scheduleError;
    }
    return null;
  }

  function readFileText(file) {
    if (typeof file.text === 'function') return file.text();
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result || '')); };
      reader.onerror = function () { reject(new Error('read failed')); };
      reader.readAsText(file);
    });
  }

  function downloadJson(value, fileName) {
    var text = JSON.stringify(value, null, 2) + '\n';
    var blob = new Blob([text], { type: 'application/json' });
    var url = URL.createObjectURL(blob);
    var anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = fileName;
    anchor.rel = 'noopener';
    anchor.style.display = 'none';
    document.body.appendChild(anchor);
    try {
      anchor.click();
    } finally {
      if (anchor.parentNode) anchor.parentNode.removeChild(anchor);
      setTimeout(function () {
        try { URL.revokeObjectURL(url); } catch (err) { /* ignore */ }
      }, 1000);
    }
  }

  /* ── Policy simulator ─────────────────────────────────────── */

  function ensureSim(root) {
    sim.root = root;
    root.setAttribute('data-localized', 'true');
    if (sim.els && sim.wrap && root.contains(sim.wrap)) return;
    var wrap = make('div', { className: 'tools-sim', attrs: { 'data-tools-panel': 'simulator' } });
    var b = [];
    sim.bindings = b;

    var heading = make('div', { className: 'section-heading tools-heading' });
    var headText = make('div');
    headText.appendChild(bind(b, make('p', { className: 'eyebrow' }), 'eyebrow_sim'));
    headText.appendChild(bind(b, make('h2', { id: 'tools-sim-heading' }), 'title_sim'));
    heading.appendChild(headText);
    wrap.appendChild(heading);
    wrap.appendChild(bind(b, make('p', { className: 'muted' }), 'desc_sim'));

    var form = make('form', {
      id: 'lab-sim-form', className: 'stack tools-form', testid: 'sim-form',
      attrs: { novalidate: true, 'aria-labelledby': 'tools-sim-heading' }
    });
    var grid = make('div', { className: 'tools-grid' });

    var labelField = make('div', { className: 'tools-field' });
    labelField.appendChild(fieldLabel(b, 'lab-sim-label', 'lbl_device'));
    var labelSelect = make('select', {
      id: 'lab-sim-label', testid: 'sim-label', attrs: { name: 'label', autocomplete: 'off' }
    });
    labelField.appendChild(labelSelect);
    grid.appendChild(labelField);

    var dateField = make('div', { className: 'tools-field' });
    dateField.appendChild(fieldLabel(b, 'lab-sim-date', 'lbl_date'));
    var dateInput = make('input', {
      id: 'lab-sim-date', testid: 'sim-date', type: 'date',
      attrs: { name: 'date', autocomplete: 'off', placeholder: 'YYYY-MM-DD' }
    });
    dateField.appendChild(dateInput);
    grid.appendChild(dateField);

    var timeField = make('div', { className: 'tools-field' });
    timeField.appendChild(fieldLabel(b, 'lab-sim-time', 'lbl_time'));
    var timeInput = make('input', {
      id: 'lab-sim-time', testid: 'sim-time', type: 'time',
      attrs: { name: 'time', autocomplete: 'off', placeholder: 'HH:MM' }
    });
    timeField.appendChild(timeInput);
    grid.appendChild(timeField);

    var serviceField = make('div', { className: 'tools-field' });
    serviceField.appendChild(fieldLabel(b, 'lab-sim-service', 'lbl_service'));
    var serviceSelect = make('select', {
      id: 'lab-sim-service', testid: 'sim-service', attrs: { name: 'service' }
    });
    SERVICES.forEach(function (service) {
      serviceSelect.appendChild(makeOption(service, 'svc_' + service, b));
    });
    serviceField.appendChild(serviceSelect);
    grid.appendChild(serviceField);

    var kindField = make('div', { className: 'tools-field' });
    kindField.appendChild(fieldLabel(b, 'lab-sim-kind', 'lbl_kind'));
    var kindSelect = make('select', {
      id: 'lab-sim-kind', testid: 'sim-kind', attrs: { name: 'kind' }
    });
    KINDS.forEach(function (kind) {
      kindSelect.appendChild(makeOption(kind, 'kind_' + kind, b));
    });
    kindField.appendChild(kindSelect);
    grid.appendChild(kindField);

    form.appendChild(grid);

    var signalField = make('div', { className: 'tools-field tools-signal-field' });
    var signalWrap = make('label', { className: 'check tools-check', attrs: { 'for': 'lab-sim-signal' } });
    var signalInput = make('input', {
      id: 'lab-sim-signal', testid: 'sim-signal', type: 'checkbox', attrs: { name: 'signal' }
    });
    signalWrap.appendChild(signalInput);
    signalWrap.appendChild(bind(b, make('span'), 'lbl_signal'));
    signalField.appendChild(signalWrap);
    signalField.appendChild(bind(b, make('small'), 'hint_signal'));
    form.appendChild(signalField);

    form.appendChild(bind(b, make('p', { className: 'fine tools-hint' }), 'hint_sim'));

    var actions = make('div', { className: 'form-actions tools-actions' });
    var submit = make('button', {
      id: 'lab-sim-submit', testid: 'sim-submit', type: 'submit', className: 'primary', text: dict().btn_simulate
    });
    actions.appendChild(submit);
    form.appendChild(actions);

    var status = make('p', {
      id: 'lab-sim-status', testid: 'sim-status', className: 'fine tools-status',
      attrs: { role: 'status', 'aria-live': 'polite' }
    });
    status.hidden = true;
    form.appendChild(status);
    var error = make('p', {
      id: 'lab-sim-error', testid: 'sim-error', className: 'notice error tools-notice', attrs: { role: 'alert' }
    });
    error.hidden = true;
    form.appendChild(error);

    var result = make('div', {
      id: 'lab-sim-result', testid: 'sim-result', className: 'tools-result',
      attrs: { role: 'region', 'aria-live': 'polite', 'aria-atomic': 'true', 'aria-labelledby': 'sim-result-title' }
    });
    result.hidden = true;
    var resultTitle = bind(b, make('h3', { id: 'sim-result-title' }), 'result_title');
    result.appendChild(resultTitle);
    var summary = make('p', { id: 'sim-result-summary', testid: 'sim-result-summary', className: 'tools-summary' });
    result.appendChild(summary);
    var dl = make('dl', { className: 'status-list tools-dl' });

    function addRow(dtKey, ddId) {
      var row = make('div', { className: 'status-row' });
      row.appendChild(bind(b, make('dt'), dtKey));
      var dd = make('dd', { id: ddId, testid: ddId });
      row.appendChild(dd);
      dl.appendChild(row);
      return dd;
    }

    var resultOutcome = addRow('res_outcome', 'sim-result-outcome');
    var resultRule = addRow('res_rule', 'sim-result-rule');
    var resultSource = addRow('res_source', 'sim-result-source');
    var resultWindow = addRow('res_window', 'sim-result-window');
    var resultProfile = addRow('res_profile', 'sim-result-profile');
    var resultDevice = addRow('res_device', 'sim-result-device');
    var resultWhen = addRow('res_when', 'sim-result-when');
    var resultTimezone = addRow('res_timezone', 'sim-result-timezone');
    result.appendChild(dl);

    var explanationWrap = make('div', { className: 'tools-explanation' });
    explanationWrap.appendChild(bind(b, make('h4'), 'res_explanation'));
    var explanation = make('p', { id: 'sim-result-explanation', testid: 'sim-result-explanation', className: 'tools-explanation-text' });
    explanationWrap.appendChild(explanation);
    result.appendChild(explanationWrap);

    wrap.appendChild(form);
    wrap.appendChild(result);
    root.appendChild(wrap);

    sim.wrap = wrap;
    sim.els = {
      form: form, labelSelect: labelSelect, dateInput: dateInput, timeInput: timeInput,
      serviceSelect: serviceSelect, kindSelect: kindSelect, signalInput: signalInput, submit: submit,
      status: status, error: error, result: result, resultOutcome: resultOutcome, resultRule: resultRule,
      resultSource: resultSource, resultWindow: resultWindow, resultProfile: resultProfile,
      resultDevice: resultDevice, resultWhen: resultWhen, resultTimezone: resultTimezone,
      resultExplanation: explanation, resultSummary: summary
    };

    labelSelect.addEventListener('change', function () { sim.values.label = labelSelect.value; });
    dateInput.addEventListener('input', function () { sim.values.date = dateInput.value; });
    dateInput.addEventListener('change', function () { sim.values.date = dateInput.value; });
    timeInput.addEventListener('input', function () { sim.values.time = timeInput.value; });
    timeInput.addEventListener('change', function () { sim.values.time = timeInput.value; });
    serviceSelect.addEventListener('change', function () { sim.values.service = serviceSelect.value; });
    kindSelect.addEventListener('change', function () { sim.values.kind = kindSelect.value; });
    signalInput.addEventListener('change', function () { sim.values.signal = !!signalInput.checked; });
    form.addEventListener('submit', onSimSubmit);
  }

  function syncSimFromDom() {
    if (!sim.els) return;
    sim.values.label = sim.els.labelSelect.value || '';
    sim.values.date = sim.els.dateInput.value || '';
    sim.values.time = sim.els.timeInput.value || '';
    sim.values.service = sim.els.serviceSelect.value || 'facebook';
    sim.values.kind = sim.els.kindSelect.value || 'ordinary';
    sim.values.signal = !!sim.els.signalInput.checked;
  }

  function validSimResponse(d) {
    return !!d && typeof d === 'object' && !Array.isArray(d) &&
      typeof d.outcome === 'string' &&
      (typeof d.rule === 'string' || d.rule === null) &&
      typeof d.source === 'string' &&
      (d.windowIndex === null || (isInt(d.windowIndex) && d.windowIndex >= 0)) &&
      typeof d.explanation === 'string' &&
      typeof d.profileId === 'string' &&
      typeof d.timezone === 'string';
  }

  function pad2(value) {
    var n = typeof value === 'number' ? value : parseInt(value, 10);
    return (n < 10 ? '0' : '') + n;
  }

  function localizeOutcome(code) {
    var T = dict();
    return T['outcome_' + code] || String(code);
  }

  function localizeRule(code) {
    if (code === null || code === undefined || code === '') return '—';
    var T = dict();
    return T['rule_' + code] || String(code);
  }

  function localizeSource(code) {
    var T = dict();
    return T['source_' + code] || String(code);
  }

  function buildSimExplanation(state, data, input, outcomeText, ruleText, sourceText) {
    var T = dict();
    var serviceName = T['svc_' + input.service] || input.service;
    var hasIndex = isInt(data.windowIndex) && data.windowIndex >= 0;
    var windows = [];
    if (state && state.schedules && state.schedules[data.profileId] &&
        Array.isArray(state.schedules[data.profileId].windows)) {
      windows = state.schedules[data.profileId].windows;
    }
    if (WINDOW_KINDS.indexOf(data.source) >= 0) {
      var win = hasIndex ? windows[data.windowIndex] : null;
      var number = hasIndex ? data.windowIndex + 1 : null;
      if (win && number !== null) {
        var kind = WINDOW_KINDS.indexOf(win.kind) >= 0 ? (T['source_' + win.kind] || win.kind) : sourceText;
        var winRule = (typeof win.rule === 'string' && RULES.indexOf(win.rule) >= 0) ? win.rule : data.rule;
        var winService = win.service === 'all' ? T.service_all : (T['svc_' + win.service] || serviceName);
        var winTime = String(win.start) + '–' + String(win.end);
        return tr('res_win_sentence', {
          outcome: outcomeText, kind: kind, number: number, time: winTime,
          service: winService, rule: localizeRule(winRule)
        });
      }
      if (number !== null) {
        return tr('res_win_fallback_sentence', {
          outcome: outcomeText, kind: sourceText, number: number,
          service: serviceName, rule: ruleText
        });
      }
      return tr('res_fallback_sentence', { outcome: outcomeText, source: sourceText, rule: ruleText });
    }
    if (data.source === 'downtime') {
      var policy = null;
      if (state && Array.isArray(state.profiles)) {
        for (var i = 0; i < state.profiles.length; i++) {
          if (state.profiles[i] && state.profiles[i].id === data.profileId) policy = state.profiles[i].policy;
        }
      }
      if (policy && isInt(policy.startHour) && isInt(policy.endHour)) {
        return tr('res_downtime_sentence', {
          outcome: outcomeText,
          time: pad2(policy.startHour) + ':00–' + pad2(policy.endHour) + ':00',
          rule: ruleText
        });
      }
      return tr('res_fallback_sentence', { outcome: outcomeText, source: sourceText, rule: ruleText });
    }
    if (data.source === 'exception') {
      var until = '';
      if (state && Array.isArray(state.exceptions)) {
        for (var j = 0; j < state.exceptions.length; j++) {
          var ex = state.exceptions[j];
          if (ex && ex.label === input.label && ex.service === input.service && typeof ex.expiresAt === 'string') {
            var parts = serverLocalParts(ex.expiresAt, data.timezone);
            if (parts && parts.time) { until = parts.time; break; }
          }
        }
      }
      if (until) {
        return tr('res_exception_until_sentence', {
          outcome: outcomeText, service: serviceName, until: until, rule: ruleText
        });
      }
      return tr('res_exception_sentence', { outcome: outcomeText, service: serviceName, rule: ruleText });
    }
    return tr('res_base_sentence', { outcome: outcomeText, service: serviceName, rule: ruleText });
  }

  function renderSimResult(state) {
    var els = sim.els;
    if (!els) return;
    if (!sim.result) {
      setHidden(els.result, true);
      return;
    }
    setHidden(els.result, false);
    var T = dict();
    var data = sim.result.data;
    var input = sim.result.input;
    var outcomeText = localizeOutcome(data.outcome);
    var ruleText = localizeRule(data.rule);
    var sourceText = localizeSource(data.source);
    var hasWindow = isInt(data.windowIndex) && data.windowIndex >= 0;
    var windowNumber = hasWindow ? data.windowIndex + 1 : null;
    var winnerText = windowNumber === null
      ? T.winner_none
      : T.winner_window.replace('{index}', String(windowNumber));
    var profileName = profileNameOf(state, data.profileId);
    var profileText = profileName || data.profileId;
    var serviceName = T['svc_' + input.service] || input.service;

    els.result.setAttribute('data-outcome', data.outcome);
    els.result.setAttribute('data-rule', data.rule === null ? 'none' : data.rule);
    els.result.setAttribute('data-source', data.source);
    els.result.removeAttribute('data-window-index');
    els.result.setAttribute('data-window-number', windowNumber === null ? 'none' : String(windowNumber));

    els.resultOutcome.textContent = outcomeText;
    els.resultRule.textContent = ruleText;
    els.resultSource.textContent = sourceText;
    els.resultWindow.textContent = winnerText;
    els.resultProfile.textContent = profileText;
    els.resultDevice.textContent = input.label;
    els.resultWhen.textContent = input.date + ' ' + input.time;
    els.resultTimezone.textContent = data.timezone;
    els.resultExplanation.textContent = buildSimExplanation(state, data, input, outcomeText, ruleText, sourceText);
    els.resultSummary.textContent = tr('res_context_pattern', {
      service: serviceName, device: input.label, date: input.date,
      time: input.time, tz: data.timezone
    });
  }

  function renderSim() {
    var root = document.getElementById('lab-simulator');
    if (!root) return;
    ensureSim(root);
    applyBindings(sim.bindings);
    var T = dict();
    var state = getState();
    var active = state ? activeDevices(state) : [];
    var labels = active.map(function (d) { return d.label; });

    if (state && !sim.defaultsApplied) {
      if (!sim.values.date && !sim.values.time) {
        var serverNow = serverLocalParts(state.now, state.timezone);
        if (serverNow) {
          sim.values.date = serverNow.date;
          sim.values.time = serverNow.time;
        }
      }
      sim.defaultsApplied = true;
    }

    var labelSig = labels.join(SEP);
    if (labelSig !== sim.deviceSig) {
      sim.deviceSig = labelSig;
      clearNode(sim.els.labelSelect);
      labels.forEach(function (label) {
        var opt = document.createElement('option');
        opt.value = label;
        opt.textContent = label;
        sim.els.labelSelect.appendChild(opt);
      });
    }
    if (!labels.length) sim.values.label = '';
    else if (labels.indexOf(sim.values.label) < 0) sim.values.label = labels[0];
    setSelect(sim.els.labelSelect, sim.values.label);
    sim.els.labelSelect.disabled = labels.length === 0;

    if (SERVICES.indexOf(sim.values.service) < 0) sim.values.service = 'facebook';
    if (KINDS.indexOf(sim.values.kind) < 0) sim.values.kind = 'ordinary';
    setSelect(sim.els.serviceSelect, sim.values.service);
    setSelect(sim.els.kindSelect, sim.values.kind);
    setValue(sim.els.dateInput, sim.values.date);
    setValue(sim.els.timeInput, sim.values.time);
    setChecked(sim.els.signalInput, sim.values.signal);

    var hasDevice = labels.length > 0;
    sim.els.submit.disabled = !state || !hasDevice;
    sim.els.submit.textContent = sim.pending ? T.btn_simulating : T.btn_simulate;
    sim.els.labelSelect.setAttribute('aria-busy', labels.length ? 'false' : 'true');

    if (sim.pending) {
      sim.els.status.textContent = T.sim_loading;
      setHidden(sim.els.status, false);
    } else if (!state) {
      sim.els.status.textContent = T.state_wait;
      setHidden(sim.els.status, false);
    } else if (!hasDevice) {
      sim.els.status.textContent = T.sim_no_devices;
      setHidden(sim.els.status, false);
    } else {
      sim.els.status.textContent = '';
      setHidden(sim.els.status, true);
    }

    if (sim.error) {
      sim.els.error.textContent = formatMsg(sim.error);
      setHidden(sim.els.error, false);
    } else {
      sim.els.error.textContent = '';
      setHidden(sim.els.error, true);
    }
    renderSimResult(state);
  }

  function onSimSubmit(ev) {
    if (ev && typeof ev.preventDefault === 'function') ev.preventDefault();
    var state = getState();
    if (!state) {
      sim.error = msg('sim_err_generic');
      sim.status = 'error';
      renderSim();
      return;
    }
    syncSimFromDom();
    var activeLabels = activeDevices(state).map(function (d) { return d.label; });
    var v = sim.values;
    if (!v.label || activeLabels.indexOf(v.label) < 0) {
      sim.error = msg('sim_err_label'); sim.status = 'error'; renderSim(); return;
    }
    if (!validDate(v.date)) {
      sim.error = msg('sim_err_date'); sim.status = 'error'; renderSim(); return;
    }
    if (typeof v.time !== 'string' || !TIME_RE.test(v.time)) {
      sim.error = msg('sim_err_time'); sim.status = 'error'; renderSim(); return;
    }
    if (SERVICES.indexOf(v.service) < 0) {
      sim.error = msg('sim_err_service'); sim.status = 'error'; renderSim(); return;
    }
    if (KINDS.indexOf(v.kind) < 0) {
      sim.error = msg('sim_err_kind'); sim.status = 'error'; renderSim(); return;
    }
    var payload = {
      label: v.label, date: v.date, time: v.time, service: v.service,
      kind: v.kind, signal: !!v.signal
    };
    var seq = ++sim.seq;
    sim.pending = true;
    sim.error = null;
    sim.result = null;
    sim.status = 'loading';
    renderSim();
    kfCall('post', ['/api/simulate', payload]).then(function (data) {
      if (seq !== sim.seq) return;
      sim.pending = false;
      if (!validSimResponse(data)) {
        sim.error = msg('sim_err_response');
        sim.status = 'error';
        renderSim();
        return;
      }
      sim.result = {
        data: {
          outcome: data.outcome, rule: data.rule, source: data.source,
          windowIndex: data.windowIndex, explanation: data.explanation,
          profileId: data.profileId, timezone: data.timezone
        },
        input: payload
      };
      sim.error = null;
      sim.status = 'done';
      renderSim();
    }, function (err) {
      if (seq !== sim.seq) return;
      sim.pending = false;
      sim.error = errorMsg(err, 'sim_err_generic');
      sim.status = 'error';
      renderSim();
    });
  }

  /* ── Bulk device assignment ───────────────────────────────── */

  function ensureBulk(root) {
    bulk.root = root;
    root.setAttribute('data-localized', 'true');
    if (bulk.els && bulk.wrap && root.contains(bulk.wrap)) return;
    var wrap = make('div', { className: 'tools-bulk', attrs: { 'data-tools-panel': 'bulk' } });
    var b = [];
    bulk.bindings = b;

    var heading = make('div', { className: 'section-heading tools-heading' });
    var headText = make('div');
    headText.appendChild(bind(b, make('p', { className: 'eyebrow' }), 'eyebrow_bulk'));
    headText.appendChild(bind(b, make('h2', { id: 'tools-bulk-heading' }), 'title_bulk'));
    heading.appendChild(headText);
    wrap.appendChild(heading);
    wrap.appendChild(bind(b, make('p', { className: 'muted' }), 'desc_bulk'));

    var form = make('form', {
      id: 'bulk-assignment-form', className: 'stack tools-form', testid: 'bulk-form',
      attrs: { novalidate: true, 'aria-labelledby': 'tools-bulk-heading' }
    });
    var fieldset = make('fieldset', {
      id: 'bulk-devices-fieldset', className: 'tools-fieldset', testid: 'bulk-devices'
    });
    fieldset.appendChild(bind(b, make('legend'), 'legend_bulk_devices'));
    var deviceList = make('div', { id: 'bulk-device-list', className: 'tools-device-list', testid: 'bulk-device-list' });
    fieldset.appendChild(deviceList);
    var empty = make('p', {
      id: 'bulk-empty', testid: 'bulk-empty', className: 'empty tools-empty', text: ''
    });
    empty.hidden = true;
    fieldset.appendChild(empty);
    form.appendChild(fieldset);

    var profileField = make('div', { className: 'tools-field tools-bulk-profile' });
    profileField.appendChild(fieldLabel(b, 'bulk-profile', 'lbl_bulk_profile'));
    var profileSelect = make('select', {
      id: 'bulk-profile', testid: 'bulk-profile', attrs: { name: 'profileId' }
    });
    profileField.appendChild(profileSelect);
    form.appendChild(profileField);

    form.appendChild(bind(b, make('p', { className: 'fine tools-hint' }), 'bulk_note'));

    var actions = make('div', { className: 'form-actions tools-actions' });
    var submit = make('button', {
      id: 'bulk-submit', testid: 'bulk-submit', type: 'submit', className: 'primary', text: dict().bulk_btn_assign
    });
    var clear = make('button', {
      id: 'bulk-clear', testid: 'bulk-clear', type: 'button', className: 'secondary', text: dict().bulk_btn_clear
    });
    actions.appendChild(submit);
    actions.appendChild(clear);
    form.appendChild(actions);
    var hint = make('p', { id: 'bulk-hint', testid: 'bulk-hint', className: 'fine tools-status', attrs: { role: 'status', 'aria-live': 'polite' } });
    form.appendChild(hint);
    var status = make('p', {
      id: 'bulk-status', testid: 'bulk-status', className: 'fine tools-status', attrs: { role: 'status', 'aria-live': 'polite' }
    });
    status.hidden = true;
    form.appendChild(status);
    var error = make('p', {
      id: 'bulk-error', testid: 'bulk-error', className: 'notice error tools-notice', attrs: { role: 'alert' }
    });
    error.hidden = true;
    form.appendChild(error);
    var success = make('p', {
      id: 'bulk-success', testid: 'bulk-success', className: 'notice success tools-notice', attrs: { role: 'status', 'aria-live': 'polite' }
    });
    success.hidden = true;
    form.appendChild(success);

    wrap.appendChild(form);
    root.appendChild(wrap);
    bulk.wrap = wrap;
    bulk.els = {
      form: form, fieldset: fieldset, deviceList: deviceList, empty: empty,
      profileSelect: profileSelect, submit: submit, clear: clear, hint: hint,
      status: status, error: error, success: success
    };

    form.addEventListener('submit', onBulkSubmit);
    clear.addEventListener('click', function () {
      if (bulk.busy) return;
      bulk.selected = {};
      bulk.baseVersion = null;
      bulk.error = null;
      bulk.success = null;
      renderBulk();
    });
    profileSelect.addEventListener('change', function () {
      bulk.profileId = profileSelect.value;
      bulk.error = null;
      bulk.success = null;
      renderBulk();
    });
  }

  function renderBulk() {
    var root = document.getElementById('bulk-assignment');
    if (!root) return;
    ensureBulk(root);
    applyBindings(bulk.bindings);
    var T = dict();
    var state = getState();
    var active = state ? activeDevices(state) : [];
    var profiles = state ? profilesOf(state) : [];
    var activeSet = {};
    var activeProfileByLabel = {};
    active.forEach(function (d) {
      activeSet[d.label] = true;
      activeProfileByLabel[d.label] = d.profileId || '';
    });

    var pruned = [];
    Object.keys(bulk.selected).forEach(function (label) {
      if (!activeSet[label]) {
        delete bulk.selected[label];
        pruned.push(label);
      }
    });
    if (pruned.length) {
      bulk.error = msg('bulk_pruned', { labels: pruned.join(', ') });
      bulk.success = null;
    }
    if (Object.keys(bulk.selected).length === 0) bulk.baseVersion = null;

    var profileSig = profiles.map(function (p) { return p.id + '\u001e' + p.name; }).join(SEP);
    if (profileSig !== bulk.profileSig) {
      bulk.profileSig = profileSig;
      clearNode(bulk.els.profileSelect);
      profiles.forEach(function (p) {
        var opt = document.createElement('option');
        opt.value = p.id;
        opt.textContent = p.name;
        bulk.els.profileSelect.appendChild(opt);
      });
      var exists = false;
      for (var i = 0; i < profiles.length; i++) if (profiles[i].id === bulk.profileId) exists = true;
      if (!exists) bulk.profileId = profiles.length ? profiles[0].id : '';
    }
    setSelect(bulk.els.profileSelect, bulk.profileId);
    bulk.els.profileSelect.disabled = bulk.busy || profiles.length === 0;

    var profileNames = {};
    profiles.forEach(function (p) { profileNames[p.id] = p.name; });
    var list = bulk.els.deviceList;
    var map = bulk.deviceEls;
    Object.keys(map).forEach(function (label) {
      if (!activeSet[label]) {
        if (map[label].wrap.parentNode === list) list.removeChild(map[label].wrap);
        delete map[label];
      }
    });
    active.forEach(function (d) {
      var label = d.label;
      var rec = map[label];
      if (!rec) {
        var wrap = make('label', {
          className: 'check tools-device-item', attrs: { 'data-device-label': label, 'for': 'bulk-device-' + slug(label) }
        });
        var input = make('input', {
          id: 'bulk-device-' + slug(label), testid: 'bulk-device-' + slug(label), type: 'checkbox',
          attrs: { name: 'bulk-device', value: label }
        });
        var text = make('span', { className: 'tools-device-text' });
        var nameEl = make('span', { className: 'tools-device-name', text: label });
        var metaEl = make('small', { className: 'tools-device-meta' });
        text.appendChild(nameEl);
        text.appendChild(metaEl);
        wrap.appendChild(input);
        wrap.appendChild(text);
        input.addEventListener('change', function () {
          var hadSelection = Object.keys(bulk.selected).length > 0;
          if (input.checked) bulk.selected[label] = true;
          else delete bulk.selected[label];
          var hasSelection = Object.keys(bulk.selected).length > 0;
          if (!hasSelection) bulk.baseVersion = null;
          else if (!hadSelection) {
            var current = getState();
            bulk.baseVersion = current ? current.version : null;
          }
          bulk.error = null;
          bulk.success = null;
          renderBulk();
        });
        rec = { wrap: wrap, input: input, nameEl: nameEl, metaEl: metaEl };
        map[label] = rec;
      }
      setChecked(rec.input, !!bulk.selected[label]);
      rec.input.disabled = bulk.busy;
      rec.metaEl.textContent = tr('bulk_currently', { profile: profileNames[d.profileId] || d.profileId || '' });
    });
    var orderSig = active.map(function (d) { return d.label; }).join(SEP);
    if (orderSig !== bulk.orderSig) {
      bulk.orderSig = orderSig;
      var fragment = document.createDocumentFragment();
      active.forEach(function (d) { fragment.appendChild(map[d.label].wrap); });
      list.appendChild(fragment);
    }

    var selectedLabels = active.map(function (d) { return d.label; }).filter(function (l) { return !!bulk.selected[l]; });
    var target = null;
    for (var p = 0; p < profiles.length; p++) if (profiles[p].id === bulk.profileId) target = profiles[p];
    var onTarget = selectedLabels.filter(function (l) { return activeProfileByLabel[l] === bulk.profileId; }).length;

    if (!state) {
      bulk.els.hint.textContent = T.state_wait;
    } else if (!active.length) {
      bulk.els.hint.textContent = '';
    } else if (!selectedLabels.length) {
      bulk.els.hint.textContent = T.bulk_hint_none;
    } else if (onTarget === selectedLabels.length) {
      bulk.els.hint.textContent = formatMsg(msg('bulk_hint_count_noop', { n: selectedLabels.length }));
    } else if (onTarget > 0) {
      bulk.els.hint.textContent = formatMsg(msg('bulk_hint_some_noop', { n: selectedLabels.length, k: onTarget }));
    } else {
      bulk.els.hint.textContent = formatMsg(msg('bulk_hint_count', { n: selectedLabels.length }));
    }

    bulk.els.empty.hidden = !state || active.length > 0;
    bulk.els.empty.textContent = state && !active.length ? T.bulk_no_devices : '';
    bulk.els.fieldset.disabled = bulk.busy;
    bulk.els.submit.disabled = bulk.busy || !state || !target || selectedLabels.length === 0;
    bulk.els.submit.textContent = bulk.busy ? T.bulk_btn_assigning : T.bulk_btn_assign;
    bulk.els.clear.disabled = bulk.busy || Object.keys(bulk.selected).length === 0;
    bulk.els.clear.textContent = T.bulk_btn_clear;

    if (bulk.busy) {
      bulk.els.status.textContent = T.bulk_loading;
      setHidden(bulk.els.status, false);
    } else {
      bulk.els.status.textContent = '';
      setHidden(bulk.els.status, true);
    }
    var staleMsg = null;
    if (!bulk.busy && bulk.baseVersion !== null && state && state.version !== bulk.baseVersion) {
      bulk.els.submit.disabled = true;
      staleMsg = msg('bulk_err_stale', { expected: bulk.baseVersion, current: state.version });
    }
    var shownError = staleMsg || bulk.error;
    if (shownError) {
      bulk.els.error.textContent = formatMsg(shownError);
      setHidden(bulk.els.error, false);
    } else {
      bulk.els.error.textContent = '';
      setHidden(bulk.els.error, true);
    }
    if (bulk.success) {
      bulk.els.success.textContent = formatMsg(bulk.success);
      setHidden(bulk.els.success, false);
    } else {
      bulk.els.success.textContent = '';
      setHidden(bulk.els.success, true);
    }
  }

  function onBulkSubmit(ev) {
    if (ev && typeof ev.preventDefault === 'function') ev.preventDefault();
    if (bulk.busy) return;
    var state = getState();
    if (!state) {
      bulk.error = msg('bulk_err_state');
      bulk.success = null;
      renderBulk();
      return;
    }
    var active = activeDevices(state);
    var profiles = profilesOf(state);
    var target = null;
    for (var i = 0; i < profiles.length; i++) if (profiles[i].id === bulk.profileId) target = profiles[i];
    if (!target) {
      bulk.error = msg('bulk_err_profile');
      bulk.success = null;
      renderBulk();
      return;
    }
    var labels = active.map(function (d) { return d.label; }).filter(function (l) { return !!bulk.selected[l]; });
    if (!labels.length) {
      bulk.error = msg('bulk_err_none');
      bulk.success = null;
      renderBulk();
      return;
    }
    if (bulk.baseVersion === null) bulk.baseVersion = state.version;
    if (state.version !== bulk.baseVersion) {
      bulk.error = msg('bulk_err_stale', { expected: bulk.baseVersion, current: state.version });
      bulk.success = null;
      renderBulk();
      return;
    }
    var profileId = target.id;
    var profileNameSnap = target.name;
    var body = { labels: labels, profileId: profileId, expectedVersion: bulk.baseVersion };
    bulk.busy = true;
    bulk.error = null;
    bulk.success = null;
    renderBulk();
    kfCall('write', ['/api/assign/bulk', body]).then(function () {
      if (!bulk.busy) return;
      bulk.busy = false;
      labels.forEach(function (l) { delete bulk.selected[l]; });
      bulk.baseVersion = null;
      var fresh = getState();
      bulk.success = msg('bulk_success', {
        n: labels.length,
        profile: profileNameOf(fresh, profileId) || profileNameSnap
      });
      bulk.error = null;
      renderBulk();
    }, function (err) {
      if (!bulk.busy) return;
      bulk.busy = false;
      bulk.error = errorMsg(err, 'bulk_err_generic');
      bulk.success = null;
      renderBulk();
    });
  }

  /* ── Configuration export & restore ───────────────────────── */

  function ensureConfig(root) {
    config.root = root;
    root.setAttribute('data-localized', 'true');
    if (config.els && config.wrap && root.contains(config.wrap)) return;
    var wrap = make('div', { className: 'tools-config', attrs: { 'data-tools-panel': 'config' } });
    var b = [];
    config.bindings = b;

    var heading = make('div', { className: 'section-heading tools-heading' });
    var headText = make('div');
    headText.appendChild(bind(b, make('p', { className: 'eyebrow' }), 'eyebrow_cfg'));
    headText.appendChild(bind(b, make('h2', { id: 'tools-config-heading' }), 'title_cfg'));
    heading.appendChild(headText);
    wrap.appendChild(heading);
    wrap.appendChild(bind(b, make('p', { className: 'muted' }), 'desc_cfg'));

    var grid = make('div', { className: 'tools-config-grid' });

    var exportCard = make('section', { className: 'tools-config-card', attrs: { 'aria-labelledby': 'tools-config-export-heading' } });
    exportCard.appendChild(bind(b, make('h3', { id: 'tools-config-export-heading' }), 'h_export'));
    exportCard.appendChild(bind(b, make('p', { className: 'fine' }), 'desc_export'));
    var exportActions = make('div', { className: 'form-actions tools-actions' });
    var exportBtn = make('button', {
      id: 'config-export', testid: 'config-export', type: 'button', className: 'secondary', text: dict().btn_export
    });
    exportActions.appendChild(exportBtn);
    exportCard.appendChild(exportActions);
    var exportStatus = make('p', {
      id: 'config-export-status', testid: 'config-export-status', className: 'notice success tools-notice',
      attrs: { role: 'status', 'aria-live': 'polite' }
    });
    exportStatus.hidden = true;
    exportCard.appendChild(exportStatus);
    var exportError = make('p', {
      id: 'config-export-error', testid: 'config-export-error', className: 'notice error tools-notice', attrs: { role: 'alert' }
    });
    exportError.hidden = true;
    exportCard.appendChild(exportError);
    grid.appendChild(exportCard);

    var restoreCard = make('section', { className: 'tools-config-card', attrs: { 'aria-labelledby': 'tools-config-restore-heading' } });
    restoreCard.appendChild(bind(b, make('h3', { id: 'tools-config-restore-heading' }), 'h_restore'));

    var rulesBox = make('div', { className: 'tools-rules-box' });
    rulesBox.appendChild(bind(b, make('h4'), 'restore_rules_title'));
    var rulesList = make('ul', {
      id: 'config-merge-rules', className: 'tools-rules', testid: 'config-merge-rules'
    });
    ['rule_merge', 'rule_history', 'rule_missing', 'rule_keep', 'rule_reject', 'rule_confirm'].forEach(function (key) {
      rulesList.appendChild(bind(b, make('li'), key));
    });
    rulesBox.appendChild(rulesList);
    restoreCard.appendChild(rulesBox);

    var fileField = make('div', { className: 'tools-field tools-file-field' });
    fileField.appendChild(fieldLabel(b, 'config-file-input', 'lbl_cfg_file'));
    var fileInput = make('input', {
      id: 'config-file-input', testid: 'config-file-input', type: 'file',
      attrs: { accept: 'application/json,.json', 'aria-describedby': 'config-file-hint' }
    });
    fileField.appendChild(fileInput);
    var fileHint = bind(b, make('small', { id: 'config-file-hint' }), 'cfg_file_hint');
    fileField.appendChild(fileHint);
    restoreCard.appendChild(fileField);

    var preview = make('div', {
      id: 'config-restore-preview', testid: 'config-restore-preview', className: 'tools-preview',
      attrs: { 'aria-live': 'polite' }
    });
    preview.hidden = true;
    var previewMeta = make('p', {
      id: 'config-preview-meta', testid: 'config-preview-meta', className: 'fine tools-preview-meta'
    });
    preview.appendChild(previewMeta);
    preview.appendChild(bind(b, make('h4'), 'cfg_preview_title'));
    var previewNames = make('ul', {
      id: 'config-preview-names', className: 'tools-preview-names', testid: 'config-preview-names'
    });
    preview.appendChild(previewNames);
    var previewState = make('p', {
      id: 'config-preview-state', testid: 'config-preview-state', className: 'tools-preview-state'
    });
    preview.appendChild(previewState);
    restoreCard.appendChild(preview);

    var confirmWrap = make('label', { className: 'check tools-confirm', attrs: { 'for': 'config-restore-confirm' } });
    var confirmInput = make('input', {
      id: 'config-restore-confirm', testid: 'config-restore-confirm', type: 'checkbox'
    });
    confirmWrap.appendChild(confirmInput);
    confirmWrap.appendChild(bind(b, make('span'), 'cfg_confirm_label'));
    restoreCard.appendChild(confirmWrap);

    var restoreActions = make('div', { className: 'form-actions tools-actions' });
    var restoreBtn = make('button', {
      id: 'config-restore-submit', testid: 'config-restore-submit', type: 'button', className: 'danger', text: dict().cfg_restore_btn
    });
    restoreBtn.disabled = true;
    var clearBtn = make('button', {
      id: 'config-restore-clear', testid: 'config-restore-clear', type: 'button', className: 'secondary', text: dict().cfg_clear_btn
    });
    clearBtn.disabled = true;
    restoreActions.appendChild(restoreBtn);
    restoreActions.appendChild(clearBtn);
    restoreCard.appendChild(restoreActions);

    var restoreStatus = make('p', {
      id: 'config-restore-status', testid: 'config-restore-status', className: 'notice success tools-notice',
      attrs: { role: 'status', 'aria-live': 'polite' }
    });
    restoreStatus.hidden = true;
    restoreCard.appendChild(restoreStatus);
    var restoreError = make('p', {
      id: 'config-restore-error', testid: 'config-restore-error', className: 'notice error tools-notice', attrs: { role: 'alert' }
    });
    restoreError.hidden = true;
    restoreCard.appendChild(restoreError);
    grid.appendChild(restoreCard);
    wrap.appendChild(grid);
    root.appendChild(wrap);

    config.wrap = wrap;
    config.els = {
      exportBtn: exportBtn, exportStatus: exportStatus, exportError: exportError,
      fileInput: fileInput, preview: preview, previewMeta: previewMeta, previewNames: previewNames,
      previewState: previewState, confirm: confirmInput, restoreBtn: restoreBtn, clearBtn: clearBtn,
      restoreStatus: restoreStatus, restoreError: restoreError
    };

    exportBtn.addEventListener('click', onExport);
    fileInput.addEventListener('change', onConfigFileChange);
    confirmInput.addEventListener('change', function () {
      config.confirmChecked = !!confirmInput.checked;
      if (config.restoreError) config.restoreError = null;
      renderConfig();
    });
    restoreBtn.addEventListener('click', onRestore);
    clearBtn.addEventListener('click', onConfigClear);
  }

  function mergedConfigError(cfg, state) {
    if (!state) return msg('cfg_err_state');
    var finalNames = {};
    profilesOf(state).forEach(function (p) { finalNames[p.id] = p.name; });
    cfg.profiles.forEach(function (p) { finalNames[p.id] = p.name; });
    var ids = Object.keys(finalNames);
    var seen = {};
    for (var i = 0; i < ids.length; i++) {
      var name = finalNames[ids[i]];
      var lower = String(name).toLowerCase();
      if (seen[lower] !== undefined) return msg('cfg_err_dupe_name', { name: name });
      seen[lower] = ids[i];
    }
    if (ids.length > 12) return msg('cfg_err_max_profiles', { max: 12 });
    return null;
  }

  function validatePendingForState(pending, state) {
    if (!pending) return { ok: false, message: null };
    if (!state) return { ok: false, message: msg('cfg_err_state') };
    var err = mergedConfigError(pending.config, state);
    if (err) return { ok: false, message: err };
    return { ok: true, message: null };
  }

  function renderConfig() {
    var root = document.getElementById('configuration-tools');
    if (!root) return;
    ensureConfig(root);
    applyBindings(config.bindings);
    var T = dict();
    var state = getState();
    var els = config.els;

    els.exportBtn.disabled = config.exportBusy || !state;
    els.exportBtn.textContent = config.exportBusy ? T.btn_exporting : T.btn_export;
    if (config.exportStatus) {
      els.exportStatus.textContent = formatMsg(config.exportStatus);
      setHidden(els.exportStatus, false);
    } else {
      els.exportStatus.textContent = '';
      setHidden(els.exportStatus, true);
    }
    if (config.exportError) {
      els.exportError.textContent = formatMsg(config.exportError);
      setHidden(els.exportError, false);
    } else {
      els.exportError.textContent = '';
      setHidden(els.exportError, true);
    }

    els.fileInput.disabled = config.restoreBusy;
    var pending = config.pending;
    if (pending && !pending.previewVersionSet && state) {
      pending.baseVersion = state.version;
      pending.previewVersionSet = true;
    }
    var check = validatePendingForState(pending, state);
    var previewOk = !!(pending && check.ok);
    var staleMsg = null;
    if (pending && !config.restoreBusy && pending.previewVersionSet &&
        pending.baseVersion !== null && state && state.version !== pending.baseVersion) {
      staleMsg = msg('cfg_err_stale', { expected: pending.baseVersion, current: state.version });
    }
    setHidden(els.preview, !pending);
    if (pending) {
      els.previewMeta.textContent = tr('cfg_preview_meta', {
        file: pending.fileName, size: pending.size, n: pending.config.profiles.length
      });
      var stateIds = state ? profilesOf(state).map(function (p) { return p.id; }).join('\u001e') : '';
      var previewSig = pending.sig + '|' + stateIds + '|' + readLang();
      if (previewSig !== config.previewSig) {
        config.previewSig = previewSig;
        clearNode(els.previewNames);
        var existing = {};
        profilesOf(state).forEach(function (p) { existing[p.id] = true; });
        pending.config.profiles.forEach(function (p) {
          var isExisting = !!existing[p.id];
          var li = make('li', {
            attrs: { 'data-profile-id': p.id, 'data-profile-status': isExisting ? 'existing' : 'new' }
          });
          li.appendChild(make('strong', { text: p.name }));
          li.appendChild(make('small', {
            text: 'id: ' + p.id + ' · ' + (isExisting ? T.cfg_preview_updates : T.cfg_preview_new)
          }));
          els.previewNames.appendChild(li);
        });
      }
      if (!check.ok) {
        els.previewState.textContent = check.message ? formatMsg(check.message) : '';
        els.previewState.className = 'tools-preview-state error';
      } else if (staleMsg) {
        els.previewState.textContent = formatMsg(staleMsg);
        els.previewState.className = 'tools-preview-state error';
      } else {
        els.previewState.textContent = T.cfg_pending_ready;
        els.previewState.className = 'tools-preview-state';
      }
    } else {
      els.previewMeta.textContent = '';
      clearNode(els.previewNames);
      els.previewState.textContent = '';
      els.previewState.className = 'tools-preview-state';
    }

    els.confirm.disabled = config.restoreBusy || !!staleMsg || !previewOk;
    setChecked(els.confirm, !!config.confirmChecked);
    els.restoreBtn.disabled = config.restoreBusy || !!staleMsg || !previewOk || !config.confirmChecked;
    els.restoreBtn.textContent = config.restoreBusy ? T.cfg_restoring : T.cfg_restore_btn;
    els.clearBtn.disabled = config.restoreBusy || (!pending && !config.hasFileSelection);
    els.clearBtn.textContent = T.cfg_clear_btn;

    if (config.restoreBusy) {
      els.restoreStatus.textContent = T.cfg_restoring;
      setHidden(els.restoreStatus, false);
    } else if (config.restoreStatus) {
      els.restoreStatus.textContent = formatMsg(config.restoreStatus);
      setHidden(els.restoreStatus, false);
    } else {
      els.restoreStatus.textContent = '';
      setHidden(els.restoreStatus, true);
    }
    var shownRestoreError = config.restoreBusy ? null : (config.restoreError || staleMsg);
    if (shownRestoreError) {
      els.restoreError.textContent = formatMsg(shownRestoreError);
      setHidden(els.restoreError, false);
    } else {
      els.restoreError.textContent = '';
      setHidden(els.restoreError, true);
    }
  }

  function onExport() {
    if (config.exportBusy) return;
    config.exportBusy = true;
    config.exportError = null;
    config.exportStatus = null;
    renderConfig();
    kfCall('get', ['/api/config/export']).then(function (data) {
      config.exportBusy = false;
      var detail = validateConfigShape(data);
      if (detail) {
        config.exportError = msg('export_err_shape', { detail: detail });
        renderConfig();
        return;
      }
      try {
        downloadJson(data, dict().export_file_name || 'kidfw-config.json');
      } catch (err) {
        config.exportError = msg('export_err_generic');
        renderConfig();
        return;
      }
      config.exportStatus = msg('export_status', {
        n: data.profiles.length,
        file: dict().export_file_name || 'kidfw-config.json'
      });
      renderConfig();
    }, function (err) {
      config.exportBusy = false;
      config.exportError = errorMsg(err, 'export_err_generic');
      renderConfig();
    });
  }

  function onConfigFileChange() {
    var input = config.els ? config.els.fileInput : null;
    if (!input) return;
    var file = input.files && input.files[0] ? input.files[0] : null;
    var seq = ++config.fileSeq;
    config.pending = null;
    config.previewSig = null;
    config.restoreError = null;
    config.restoreStatus = null;
    config.confirmChecked = false;
    if (config.els) setChecked(config.els.confirm, false);
    config.hasFileSelection = !!file;
    if (!file) {
      renderConfig();
      return;
    }
    if (file.size > MAX_CONFIG_BYTES) {
      config.restoreError = msg('cfg_err_file_size');
      renderConfig();
      return;
    }
    renderConfig();
    readFileText(file).then(function (text) {
      if (seq !== config.fileSeq) return;
      var parsed;
      try {
        parsed = strictJsonParse(String(text));
      } catch (err) {
        config.restoreError = msg('cfg_err_json', { detail: err && err.message ? err.message : 'parse error' });
        renderConfig();
        return;
      }
      var detail = validateConfigShape(parsed);
      if (detail) {
        config.restoreError = msg('cfg_err_shape', { detail: detail });
        renderConfig();
        return;
      }
      var frozen = getState();
      config.pending = {
        fileName: file.name || 'config.json',
        size: file.size,
        config: parsed,
        sig: ++config.pendingSeq,
        baseVersion: frozen ? frozen.version : null,
        previewVersionSet: !!frozen
      };
      config.previewSig = null;
      config.restoreError = null;
      renderConfig();
    }, function () {
      if (seq !== config.fileSeq) return;
      config.restoreError = msg('cfg_err_read');
      renderConfig();
    });
  }

  function onConfigClear() {
    if (config.restoreBusy) return;
    config.fileSeq++;
    config.pending = null;
    config.hasFileSelection = false;
    config.confirmChecked = false;
    config.restoreStatus = null;
    config.restoreError = null;
    config.previewSig = null;
    if (config.els) {
      config.els.fileInput.value = '';
      setChecked(config.els.confirm, false);
    }
    renderConfig();
  }

  function onRestore() {
    if (config.restoreBusy) return;
    var state = getState();
    var pending = config.pending;
    if (!state) {
      config.restoreError = msg('cfg_err_state');
      renderConfig();
      return;
    }
    if (!pending) {
      config.restoreError = msg('cfg_err_no_file');
      renderConfig();
      return;
    }
    var check = validatePendingForState(pending, state);
    if (!check.ok) {
      config.restoreError = check.message || msg('cfg_err_generic');
      renderConfig();
      return;
    }
    if (!pending.previewVersionSet) {
      pending.baseVersion = state.version;
      pending.previewVersionSet = true;
    }
    if (state.version !== pending.baseVersion) {
      config.restoreError = msg('cfg_err_stale', { expected: pending.baseVersion, current: state.version });
      renderConfig();
      return;
    }
    if (!config.confirmChecked) {
      config.restoreError = msg('cfg_err_confirm');
      renderConfig();
      return;
    }
    var body = { config: pending.config, expectedVersion: pending.baseVersion };
    var fileName = pending.fileName;
    var count = pending.config.profiles.length;
    config.restoreBusy = true;
    config.restoreError = null;
    config.restoreStatus = null;
    renderConfig();
    kfCall('write', ['/api/config/restore', body]).then(function () {
      if (!config.restoreBusy) return;
      config.restoreBusy = false;
      config.fileSeq++;
      config.pending = null;
      config.hasFileSelection = false;
      config.confirmChecked = false;
      config.previewSig = null;
      if (config.els) {
        config.els.fileInput.value = '';
        setChecked(config.els.confirm, false);
      }
      config.restoreError = null;
      config.restoreStatus = msg('cfg_restored', { file: fileName, n: count });
      renderConfig();
    }, function (err) {
      if (!config.restoreBusy) return;
      config.restoreBusy = false;
      config.restoreError = errorMsg(err, 'cfg_err_generic');
      renderConfig();
    });
  }

  function renderTools() {
    if (typeof window === 'undefined' || typeof document === 'undefined') return;
    renderSim();
    renderBulk();
    renderConfig();
  }

  window.renderTools = renderTools;
})();
