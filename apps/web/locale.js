/* locale.js — VI/EN localization for the console UI.
 * Scope: translates static + dynamic labels/actions/options/help/
 * notices/errors via safe DOM text nodes. Panels (#language-switch,
 * #weekly-planner, #lab-simulator, #bulk-assignment, #configuration-tools)
 * live in data-localized containers owned by their own authors and are
 * skipped here. Never modifies values, inputs, profile names, device
 * labels, IDs, tokens or technical values (schema strings, times, slugs).
 *
 * API (used by #language-switch):
 *   window.KF9Lang()        -> 'en' | 'vi' (default 'en')
 *   window.KF9Lang.set(l)   -> 'en'|'vi'|'vi-VN'...; applies + dispatches
 *   window.KF9Lang.toggle() -> flips language
 *   window.KF9Lang.t(en)    -> translate a string if lang is vi, else en
 * Language change event: window 'kidfw-language' (dispatched by set()).
 *
 * Safety: MutationObserver-driven; each write is idempotent (echo records
 * never re-write), originals are kept in WeakMaps so switching back to EN
 * restores the exact previous English text. data-localized/pre/code/script
 * subtrees, options outside schedule window rows, profile-name nodes and
 * device-label nodes are never touched. No storage, no network.
 */
(function () {
  'use strict';

  var lang = 'en';
  var originals = new WeakMap();     // Text node -> last English source text
  var attrOriginals = new WeakMap(); // Element -> { attrName: English source }

  var SKIP_SELECTOR = 'script, style, title, template, pre, code, textarea, ' +
    'select, noscript, [data-localized], [data-no-localize], [contenteditable], ' +
    '.lab-badge, .brand, .wordmark';
  var ATTR_NAMES = ['aria-label', 'title', 'placeholder'];
  var BUILTIN_PROFILE_NAMES = { 'Home': true, 'Study': true, 'Weekend': true };

  /* ── Exact-match dictionary (normalized whitespace keys) ──── */

  var EXACT = {
    /* ── static: shell / nav / overview ── */
    'Skip to main content': 'Tới nội dung chính',
    'Ephemeral session': 'Phiên tạm',
    'Connecting…': 'Đang kết nối…',
    'Waiting for the server…': 'Đang chờ máy chủ…',
    'Lab scope.': 'Phạm vi lab.',
    'This is an isolated, synthetic demonstration lab. Every device label is fictional, every policy is sample data, and nothing here enforces, monitors, filters or measures real traffic or real devices. Schedule windows, exceptions and request decisions are synthetic decisions only — they never control vendor apps or real handsets. All communication stays on loopback within this lab session.':
      'Đây là phòng lab minh hoạ tổng hợp, cách ly hoàn toàn. Mọi nhãn thiết bị đều hư cấu, mọi chính sách là dữ liệu mẫu; không gì ở đây kiểm soát, theo dõi, lọc hay đo lường thiết bị hay lưu lượng thật. Khung lịch trình, ngoại lệ và quyết định yêu cầu chỉ là quyết định tổng hợp — chúng không điều khiển ứng dụng của nhà cung cấp hay điện thoại thật. Mọi liên lạc chỉ nằm trong phiên lab loopback này.',
    'Overview': 'Tổng quan',
    'Devices': 'Thiết bị',
    'Profiles': 'Hồ sơ',
    'Schedules': 'Lịch trình',
    'Exceptions': 'Ngoại lệ',
    'Requests': 'Yêu cầu',
    'Audit': 'Nhật ký',
    'Lab status': 'Trạng thái lab',
    'Server overview': 'Tổng quan máy chủ',
    'Global version': 'Phiên bản toàn cục',
    'Persistence': 'Lưu trữ',
    'Pending requests': 'Yêu cầu chờ',
    'Active exceptions': 'Ngoại lệ đang bật',
    'Schedule windows': 'Khung lịch trình',
    'Server timezone': 'Múi giờ máy chủ',
    'Server local time': 'Thời gian cục bộ máy chủ',
    'Every publish, restore, assignment, schedule change, exception and request decision allocates a new, increasing global version. Admin writes are optimistic: they carry the latest known version and are rejected as stale if the server moved on.':
      'Mỗi lần xuất bản, khôi phục, gán, đổi lịch, ngoại lệ và quyết định yêu cầu đều tạo phiên bản toàn cục mới, tăng dần. Các thao tác ghi của quản trị là lạc quan: chúng mang theo phiên bản đã biết mới nhất và bị từ chối nếu máy chủ đã tiến trước.',
    'Contact reflects the last successful acknowledgment only — a device whose last ACK is older than 30 seconds is shown as ':
      'Contact chỉ phản ánh lần xác nhận thành công gần nhất — thiết bị có ACK cuối cách đây quá 30 giây hiển thị là ',
    'no recent contact': 'không liên hệ gần đây',
    '; revoked devices never imply reachability. Devices with auto-sync off are never contacted between manual syncs.':
      '; thiết bị đã thu hồi không hàm ý liên lạc được. Thiết bị tắt tự động đồng bộ không bị liên hệ giữa các lần đồng bộ thủ công.',
    'This server exposes no ': 'Máy chủ này không có ',
    '. The console is running on the legacy ':
      '. Console đang chạy theo trạng thái kế thừa ',
    ' state: schedules, exceptions, requests, audit and effective-policy views are unavailable until the server exposes the manage API.':
      ' — các mục lịch trình, ngoại lệ, yêu cầu, nhật ký và chính sách hiệu dụng chưa dùng được cho tới khi máy chủ cung cấp API quản trị.',
    /* ── static: devices ── */
    'Step 1': 'Bước 1',
    'Step 2': 'Bước 2',
    'Step 3': 'Bước 3',
    'Pair a lab device': 'Ghép nối thiết bị lab',
    'Choose one of the seven approved synthetic devices. The platform is set automatically and cannot be changed. A freshly paired device always starts on the ':
      'Chọn một trong bảy thiết bị tổng hợp được duyệt. Nền tảng được đặt tự động, không thể thay đổi. Thiết bị mới ghép nối luôn bắt đầu ở hồ sơ ',
    ' profile.': '.',
    'Approved devices': 'Thiết bị được duyệt',
    'Platform: choose a device above.': 'Nền tảng: chọn thiết bị ở trên.',
    'Create invite code': 'Tạo mã mời',
    'Invite code — one use only, never shown in server state:':
      'Mã mời — chỉ dùng một lần, không hiển thị trong trạng thái máy chủ:',
    'Per device': 'Theo thiết bị',
    'Effective policy': 'Chính sách hiệu dụng',
    'Device': 'Thiết bị',
    'The exact policy snapshot the selected paired device receives on its next sync, after schedule windows and temporary exceptions are resolved at server local time (':
      'Ảnh chụp chính sách mà thiết bị đã ghép nối được chọn nhận ở lần đồng bộ kế tiếp, sau khi các khung lịch trình và ngoại lệ tạm thời được xét theo giờ cục bộ máy chủ (',
    '). Snapshots never contain tokens.': '). Ảnh chụp không chứa token.',
    'Target revision': 'Phiên bản đích',
    'Downtime window': 'Khung tạm dừng',
    'Service rules': 'Quy tắc dịch vụ',
    'Overrides': 'Ghi đè',
    'Policy snapshot': 'Ảnh chụp chính sách',
    'No paired devices to show. Pair a device first.':
      'Chưa có thiết bị ghép nối để hiển thị. Hãy ghép nối thiết bị trước.',
    'Effective policy requires the ': 'Chính sách hiệu dụng cần trạng thái ',
    ' state.': 'hiện tại.',
    'Paired devices': 'Thiết bị đã ghép nối',
    'A device is ': 'Thiết bị ở trạng thái ',
    ' until it acknowledges its target revision, ': ' đến khi xác nhận phiên bản đích, ',
    ' once acknowledged, and stays listed as ': ' sau khi xác nhận, và vẫn hiển thị là ',
    ' until paired anew with a fresh code. Use the profile selector to move a device between profiles; it receives the new profile on its next sync.':
      ' cho tới khi ghép nối lại bằng mã mới. Dùng bộ chọn hồ sơ để chuyển thiết bị giữa các hồ sơ; thiết bị nhận hồ sơ mới ở lần đồng bộ kế tiếp.',
    'Platform': 'Nền tảng',
    'Target': 'Đích',
    'Last ACK': 'ACK cuối',
    'Status': 'Trạng thái',
    'Action': 'Thao tác',
    'No paired devices yet. Create an invite code to pair a synthetic device.':
      'Chưa có thiết bị ghép nối. Hãy tạo mã mời để ghép nối một thiết bị tổng hợp.'
  };

  /* Extend EXACT — static: profiles / schedules / exceptions / requests / audit */
  Object.assign(EXACT, {
    /* ── static: profiles ── */
    'Custom profiles': 'Hồ sơ tùy chỉnh',
    'Create additional profiles by copying an existing profile’s policy settings; the new profile starts at local revision r1 with an empty schedule. Publishing, restoring and assigning work for custom profiles exactly like the built-ins. Names use 1–32 characters — ASCII letters, digits, spaces, underscores or dashes — and must be unique (case-insensitive). Custom profiles can be renamed; built-in profiles cannot. There are at most 12 profiles; deletion is not supported in this lab.':
      'Tạo thêm hồ sơ bằng cách sao chép cài đặt chính sách của một hồ sơ có sẵn; hồ sơ mới bắt đầu ở phiên bản r1 cục bộ với lịch trình trống. Xuất bản, khôi phục và gán hồ sơ tùy chỉnh hoạt động y như hồ sơ dựng sẵn. Tên dài 1–32 ký tự — chữ ASCII, chữ số, dấu cách, gạch dưới hoặc gạch ngang — và phải duy nhất (không phân biệt hoa thường). Hồ sơ tùy chỉnh có thể đổi tên; hồ sơ dựng sẵn thì không. Tối đa 12 hồ sơ; lab này không hỗ trợ xoá.',
    'New profile name': 'Tên hồ sơ mới',
    '1–32 characters: letters, digits, spaces, underscores or dashes.':
      '1–32 ký tự: chữ, chữ số, dấu cách, gạch dưới hoặc gạch ngang.',
    'Copy settings from': 'Sao chép cài đặt từ',
    'The copy starts at local r1 with an empty schedule.':
      'Bản sao bắt đầu ở r1 cục bộ với lịch trình trống.',
    'Create profile': 'Tạo hồ sơ',
    'Rename “': 'Đổi tên “',
    'New name for this profile': 'Tên mới cho hồ sơ này',
    'Custom profiles only. Same naming rules; the name must stay unique.':
      'Chỉ hồ sơ tùy chỉnh. Cùng quy tắc đặt tên; tên phải giữ duy nhất.',
    'Rename profile': 'Đổi tên hồ sơ',
    'Built-in profiles (Home, Study, Weekend) keep their names. Select a custom profile below to rename it.':
      'Hồ sơ dựng sẵn (Home, Study, Weekend) giữ nguyên tên. Chọn một hồ sơ tùy chỉnh bên dưới để đổi tên.',
    'Desired settings': 'Cài đặt mong muốn',
    'Built-in profiles ': 'Các hồ sơ dựng sẵn ',
    ' and ': ' và ',
    ' plus any custom profiles, all beginning from the bundled r1 policy. Edit the selected profile, preview the result, and publish it as a new revision. Publishing and restoring only affect devices assigned to that profile; assignments move a single device.':
      ' cùng mọi hồ sơ tùy chỉnh, tất cả bắt đầu từ chính sách r1 đi kèm. Hãy sửa hồ sơ đang chọn, xem trước kết quả và xuất bản thành phiên bản mới. Xuất bản và khôi phục chỉ ảnh hưởng tới thiết bị được gán hồ sơ đó; thao tác gán chỉ chuyển một thiết bị.',
    'built-in': 'dựng sẵn',
    'custom': 'tùy chỉnh',
    'Load server settings into the form': 'Tải cài đặt máy chủ vào biểu mẫu',
    'Downtime start hour': 'Giờ bắt đầu tạm dừng',
    'Hour of day (0–23) when the downtime window begins.':
      'Giờ trong ngày (0–23) khi khung tạm dừng bắt đầu.',
    'Downtime end hour': 'Giờ kết thúc tạm dừng',
    'Hour of day (0–23) when the window ends. May fall on the next day.':
      'Giờ trong ngày (0–23) khi khung kết thúc. Có thể sang ngày hôm sau.',
    'Enable the downtime window (all services pause during it)':
      'Bật khung tạm dừng (mọi dịch vụ tạm ngưng trong khung này)',
    'Per-service rules': 'Quy tắc theo dịch vụ',
    'Allow': 'Cho phép',
    'Limit': 'Giới hạn',
    'Block': 'Chặn',
    'Publish new revision': 'Xuất bản phiên bản mới',
    'Discard draft': 'Huỷ bản nháp',
    'Draft preview': 'Xem trước bản nháp',
    'Live preview of exactly what publishing would store (schema ':
      'Xem trước trực tiếp nội dung sẽ được lưu khi xuất bản (schema ',
    '). The payload revision equals the base revision the draft was built from, so stale drafts cannot silently overwrite newer server state.':
      '). Phiên bản trong payload bằng phiên bản gốc mà bản nháp dựa vào, nên bản nháp cũ không thể âm thầm ghi đè trạng thái máy chủ mới hơn.',
    'Version history': 'Lịch sử phiên bản',
    'Every revision of the selected profile, newest first. Restoring any historical revision stores its settings as a new revision — nothing is ever downgraded, and a restore only touches devices assigned to this profile.':
      'Mọi phiên bản của hồ sơ đang chọn, mới nhất trước. Khôi phục một phiên bản lịch sử sẽ lưu cài đặt của nó thành phiên bản mới — không có gì bị hạ cấp, và khôi phục chỉ chạm tới thiết bị được gán hồ sơ này.',
    'No history yet.': 'Chưa có lịch sử.',
    /* ── static: schedules ── */
    'Scheduling': 'Lập lịch',
    'Optional time windows per profile — scheduling is off until at least one window is saved. Precedence when a window matches: ':
      'Khung giờ tuỳ chọn cho từng hồ sơ — lập lịch tắt cho tới khi có ít nhất một khung được lưu. Thứ tự ưu tiên khi khung khớp: ',
    'unexpired exception → holiday → bedtime → study → weekend → base policy':
      'ngoại lệ chưa hết hạn → ngày lễ → giờ ngủ → học tập → cuối tuần → chính sách gốc',
    '; at equal precedence the later window wins per service, and services no window matches keep the base rule. A matched window or an active exception suppresses the generic bedtime for that device (the delivered policy shows downtime disabled while keeping the base hours). Windows are resolved at server local time (':
      '; cùng mức ưu tiên, khung sau thắng theo từng dịch vụ; dịch vụ không khớp khung nào giữ quy tắc gốc. Khung đã khớp hoặc ngoại lệ đang bật sẽ tắt giờ ngủ chung cho thiết bị đó (chính sách gửi đi hiển thị tạm dừng tắt nhưng giữ khung giờ gốc). Các khung được xét theo giờ cục bộ máy chủ (',
    '), start-inclusive and end-exclusive; an overnight window belongs to the previous local day after midnight.':
      '), bắt đầu gồm, kết thúc không gồm; khung qua đêm thuộc ngày cục bộ trước đó sau nửa đêm.',
    'Schedule for profile': 'Lịch trình cho hồ sơ',
    'Load server schedule into the form': 'Tải lịch trình máy chủ vào biểu mẫu',
    'No windows — this profile follows its base policy at all times.':
      'Không có khung nào — hồ sơ này chạy theo chính sách gốc mọi lúc.',
    'Add window': 'Thêm khung',
    'Holiday dates': 'Ngày lễ',
    'Unique calendar dates (YYYY-MM-DD, at most 60) on which ':
      'Ngày dương lịch duy nhất (YYYY-MM-DD, tối đa 60) mà khung ',
    'holiday': 'ngày lễ',
    ' windows may start. Holiday windows only apply on dates listed here.':
      ' có thể bắt đầu. Khung ngày lễ chỉ áp dụng vào các ngày liệt kê ở đây.',
    'No holiday dates listed.': 'Chưa có ngày lễ nào.',
    'Add holiday date': 'Thêm ngày lễ',
    'Save schedule': 'Lưu lịch trình',
    'Discard changes': 'Huỷ thay đổi',
    'Schedule editing requires the ': 'Sửa lịch trình cần trạng thái ',
    /* ── static: exceptions ── */
    'Temporary allow': 'Cho phép tạm thời',
    'Grant an exception': 'Cấp ngoại lệ',
    'Temporarily allows ': 'Tạm cho phép ',
    'one service': 'một dịch vụ',
    ' on ': ' trên ',
    'one paired device': 'một thiết bị đã ghép nối',
    ' until the chosen expiry, overriding schedule windows and the base policy. Granting again for the same device and service replaces the existing exception. Exceptions close automatically on expiry, revocation or unpairing and are never inherited on re-pairing.':
      ' đến hạn đã chọn, vượt qua khung lịch trình và chính sách gốc. Cấp lại cho cùng thiết bị và dịch vụ sẽ thay thế ngoại lệ hiện có. Ngoại lệ tự đóng khi hết hạn, thu hồi hoặc bỏ ghép nối và không kế thừa khi ghép nối lại.',
    'Service': 'Dịch vụ',
    'Duration (minutes)': 'Thời lượng (phút)',
    'Whole minutes, 1–120.': 'Số phút nguyên, 1–120.',
    'Grant temporary allow': 'Cấp cho phép tạm thời',
    'Exceptions require the ': 'Ngoại lệ cần trạng thái ',
    'Active now': 'Đang hoạt động',
    'Only active exceptions are listed; expired, revoked and unpaired ones drop off automatically.':
      'Chỉ liệt kê ngoại lệ đang bật; cái hết hạn, đã thu hồi hoặc bỏ ghép nối tự động biến mất.',
    'No active exceptions.': 'Không có ngoại lệ nào đang bật.',
    /* ── static: requests ── */
    'From devices': 'Từ thiết bị',
    'Access requests': 'Yêu cầu truy cập',
    'Paired devices send requests for a short single-service allowance. ':
      'Thiết bị đã ghép nối gửi yêu cầu cho phép ngắn một dịch vụ. ',
    'Approving': 'Duyệt',
    ' grants a temporary allow (it appears under Exceptions until it expires); ':
      ' sẽ cấp cho phép tạm thời (hiển thị trong mục Ngoại lệ đến khi hết hạn); ',
    'denying': 'từ chối',
    ' leaves policy unchanged. Only pending requests can be decided; pending requests are cancelled automatically if the device is unpaired or revoked.':
      ' giữ nguyên chính sách. Chỉ yêu cầu đang chờ mới quyết được; yêu cầu chờ tự huỷ nếu thiết bị bị bỏ ghép nối hoặc thu hồi.',
    'No requests yet.': 'Chưa có yêu cầu nào.',
    'Request decisions require the ': 'Quyết định yêu cầu cần trạng thái ',
    /* ── static: audit ── */
    'History': 'Lịch sử',
    'Audit history': 'Nhật ký kiểm toán',
    'Newest first. Records publish, restore, assign, create, rename, schedule changes, pairing, unpairing, revocation, exception add/cancel/expiry, requests, approvals and denials. No tokens, no raw codes, no ordinary sample selections and no per-sync telemetry.':
      'Mới nhất trước. Ghi lại xuất bản, khôi phục, gán, tạo, đổi tên, đổi lịch, ghép nối, bỏ ghép nối, thu hồi, thêm/huỷ/hết hạn ngoại lệ, yêu cầu, duyệt và từ chối. Không token, không mã thô, không các lựa chọn mẫu thường ngày, không telemetry theo lần đồng bộ.',
    'Filter entries': 'Lọc mục',
    'No audit entries yet.': 'Chưa có mục nhật ký.',
    'Audit history requires the ': 'Nhật ký kiểm toán cần trạng thái ',
    'No real devices, no real enforcement, no monitoring, no data collection.':
      'Không thiết bị thật, không thực thi thật, không theo dõi, không thu thập dữ liệu.',
    /* ── dynamic: fixed literals ── */
    'Private persistence on': 'Lưu trữ riêng đang bật',
    'Ephemeral — all synthetic state is lost when the server stops.':
      'Tạm thời — mọi trạng thái tổng hợp mất khi máy chủ dừng.',
    'Synthetic state is saved to a private SQLite database on this lab machine (no real data, no telemetry).':
      'Trạng thái tổng hợp được lưu vào cơ sở SQLite riêng trên máy lab này (không dữ liệu thật, không telemetry).',
    'No paired devices yet': 'Chưa có thiết bị ghép nối',
    'None': 'Không',
    'None — base policy only': 'Không — chỉ chính sách gốc',
    'Unavailable on this server': 'Không khả dụng trên máy chủ này',
    'Unavailable on this server.': 'Không khả dụng trên máy chủ này.',
    'Malformed state ignored — keeping last known values.':
      'Trạng thái không hợp lệ bị bỏ qua — giữ giá trị cuối đã biết.',
    'Malformed /api/manage fields ignored — keeping last known values.':
      'Trường /api/manage không hợp lệ bị bỏ qua — giữ giá trị cuối đã biết.',
    'Live · legacy fallback (/api/family)': 'Trực tuyến · kế thừa (/api/family)',
    'Cannot reach the lab server on this origin.': 'Không thể kết nối máy chủ lab tại origin này.',
    'Request timed out after 8 s.': 'Yêu cầu hết thời gian sau 8 s.',
    'Network error while contacting the lab server.': 'Lỗi mạng khi liên hệ máy chủ lab.',
    'synced': 'đã đồng bộ',
    'pending': 'đang chờ',
    'revoked': 'đã thu hồi',
    'approved': 'đã duyệt',
    'denied': 'đã từ chối',
    'cancelled': 'đã huỷ',
    'Revoke': 'Thu hồi',
    'Confirm revoke': 'Xác nhận thu hồi',
    'Pairing revoked': 'Ghép nối đã thu hồi',
    'Stays listed until paired anew.': 'Vẫn hiển thị cho tới khi ghép nối lại.',
    'recent contact (within 30 s)': 'liên hệ gần đây (trong 30 s)',
    'No recent contact': 'Không liên hệ gần đây',
    'never acknowledged': 'chưa từng xác nhận',
    'no ACK yet': 'chưa có ACK',
    'Restore': 'Khôi phục',
    'Confirm cancel': 'Xác nhận huỷ',
    'Cancel exception': 'Huỷ ngoại lệ',
    'Approve': 'Duyệt',
    'Deny': 'Từ chối',
    'Remove window': 'Xoá khung',
    'Remove': 'Xoá',
    'Kind': 'Loại',
    'Rule': 'Quy tắc',
    'Start': 'Bắt đầu',
    'End': 'Kết thúc',
    'Active days (server local time)': 'Ngày hoạt động (giờ cục bộ máy chủ)',
    'Every day': 'Hàng ngày',
    'All services': 'Tất cả dịch vụ',
    'Study': 'Học tập',
    'Bedtime': 'Giờ ngủ',
    'Weekend': 'Cuối tuần',
    'Holiday': 'Ngày lễ',
    'unknown expiry': 'không rõ thời điểm hết',
    'expiring…': 'sắp hết…',
    'from device request': 'từ yêu cầu thiết bị',
    'from admin': 'từ quản trị',
    'initial policy': 'chính sách ban đầu',
    'published': 'đã xuất bản',
    'Window preview: choose two different hours.': 'Xem trước khung: chọn hai giờ khác nhau.',
    'Waiting for the server state…': 'Đang chờ trạng thái máy chủ…',
    'A write is in flight…': 'Đang có thao tác ghi…',
    'Unsaved draft — publishing stores a new revision.':
      'Bản nháp chưa lưu — xuất bản sẽ lưu phiên bản mới.',
    'Unsaved schedule changes.': 'Lịch trình có thay đổi chưa lưu.',
    'No changes from the stored schedule — the server rejects no-op saves.':
      'Không thay đổi so với lịch trình đã lưu — máy chủ từ chối lưu trùng.',
    'The stored schedule changed on the server while this draft was open. Load the server schedule to rebase, then save again.':
      'Lịch trình đã lưu đã đổi trên máy chủ khi bản nháp này đang mở. Hãy tải lịch trình máy chủ để cập nhật nền, rồi lưu lại.',
    'The server rejected the save as a no-op — the stored schedule already matches your changes.':
      'Máy chủ từ chối lưu vì trùng lịch trình — lịch trình đã lưu đã khớp thay đổi của bạn.',
    'No unsaved changes — edit a window or holiday date, then save. Saving replaces the entire stored schedule for this profile.':
      'Không có thay đổi chưa lưu — hãy sửa một khung hoặc ngày lễ rồi lưu. Lưu sẽ thay thế toàn bộ lịch trình đã lưu của hồ sơ này.',
    'Cancelled the temporary allow. The device falls back to schedule windows and the base policy immediately.':
      'Đã huỷ cho phép tạm thời. Thiết bị quay lại khung lịch trình và chính sách gốc ngay lập tức.',
    'Choose an active paired device.': 'Hãy chọn một thiết bị đã ghép nối đang hoạt động.',
    'Exceptions require the /api/manage state.': 'Ngoại lệ cần trạng thái /api/manage.',
    'No snapshot yet for this device.': 'Chưa có ảnh chụp cho thiết bị này.',
    'No temporary exceptions — base policy (plus any matching schedule window) applies.':
      'Không có ngoại lệ tạm thời — chính sách gốc (cộng khung lịch trình khớp nếu có) được áp dụng.',
    'This code expired. Create a new invite code.': 'Mã này đã hết hạn. Hãy tạo mã mời mới.',
    '— expired —': '— đã hết hạn —',
    'Choose one approved device first.': 'Hãy chọn một thiết bị được duyệt trước.',
    'unexpected server reply': 'máy chủ trả lời bất thường',
    'Start hour must be 0–23.': 'Giờ bắt đầu phải từ 0–23.',
    'End hour must be 0–23.': 'Giờ kết thúc phải từ 0–23.',
    'Start and end hour must be different.': 'Giờ bắt đầu và kết thúc phải khác nhau.',
    'Built-in profiles cannot be renamed.': 'Không thể đổi tên hồ sơ dựng sẵn.',
    'That is already the name of this profile.': 'Đây đã là tên của hồ sơ này.',
    'Choose an existing profile to copy settings from.':
      'Hãy chọn một hồ sơ có sẵn để sao chép cài đặt.',
    'This revision is already the current one.': 'Phiên bản này đã là phiên bản hiện tại.',
    'This revision matches the current policy — restoring it would be a no-op.':
      'Phiên bản này trùng chính sách hiện tại — khôi phục sẽ không thay đổi gì.',
    'No server state yet — wait for the first poll.': 'Chưa có trạng thái máy chủ — hãy chờ lần truy vấn đầu tiên.',
    'No pending': 'Không có yêu cầu chờ',
    'No audit entries match the filter.': 'Không có mục nào khớp bộ lọc.',
    /* audit action codes + fixed details */
    'publish': 'xuất bản',
    'restore': 'khôi phục',
    'create': 'tạo',
    'rename': 'đổi tên',
    'schedule': 'lịch trình',
    'revoke': 'thu hồi',
    'pair': 'ghép nối',
    'unpair': 'bỏ ghép nối',
    'approve': 'duyệt',
    'deny': 'từ chối',
    'initial': 'ban đầu',
    'config.restore': 'khôi phục cấu hình',
    'exception.add': 'thêm ngoại lệ',
    'exception.cancel': 'huỷ ngoại lệ',
    'exception.expire': 'ngoại lệ hết hạn',
    'paired': 'đã ghép nối',
    'unpaired': 'đã bỏ ghép nối',
    'profile renamed': 'đã đổi tên hồ sơ'
  });

  /* Day chips + summaries + aria labels */
  var DAYS = { Mon: 'T2', Tue: 'T3', Wed: 'T4', Thu: 'T5', Fri: 'T6', Sat: 'T7', Sun: 'CN' };
  Object.keys(DAYS).forEach(function (d) { if (EXACT[d] === undefined) EXACT[d] = DAYS[d]; });

  /* ── Templated text patterns (anchored, most specific first) ── */

  var TEXT_PATTERNS = [
    /* connection / transport */
    { re: /^Poll failed: (.+?) — showing last known state\.$/, vi: function (m) { return 'Truy vấn thất bại: ' + m[1] + ' — đang hiển thị trạng thái cuối.'; } },
    { re: /^Poll failed: (.*)$/, vi: function (m) { return 'Truy vấn thất bại: ' + m[1]; } },
    { re: /^Request failed \((\d+)\)$/, vi: function (m) { return 'Yêu cầu thất bại (mã ' + m[1] + ')'; } },
    { re: /^Request failed: (.*)$/, vi: function (m) { return 'Yêu cầu thất bại: ' + m[1]; } },
    { re: /^Rejected: (.*)$/, vi: function (m) { return 'Bị từ chối: ' + m[1]; } },
    { re: /^Live · polling every (\d+) s$/, vi: function (m) { return 'Trực tuyến · truy vấn mỗi ' + m[1] + ' s'; } },

    /* overview counters */
    { re: /^(\d+) devices? paired · (\d+) revoked$/, vi: function (m) { return m[1] + ' thiết bị đã ghép nối · ' + m[2] + ' đã thu hồi'; } },
    { re: /^(\d+) devices? paired$/, vi: function (m) { return m[1] + ' thiết bị đã ghép nối'; } },
    { re: /^(\d+) windows across (\d+) profiles?$/, vi: function (m) { return m[1] + ' khung trên ' + m[2] + ' hồ sơ'; } },
    { re: /^(\d+) windows? · (\d+) holidays?$/, vi: function (m) { return m[1] + ' khung · ' + m[2] + ' ngày lễ'; } },
    { re: /^(\d+) pending$/, vi: function (m) { return m[1] + ' chờ'; } },
    { re: /^(\d+) active$/, vi: function (m) { return m[1] + ' đang bật'; } },
    { re: /^(\d+) paired$/, vi: function (m) { return m[1] + ' đã ghép nối'; } },
    { re: /^(\d+) devices?$/, vi: function (m) { return m[1] + ' thiết bị'; } },
    { re: /^(\d+) entries$/, vi: function (m) { return m[1] + ' mục'; } },
    { re: /^showing (\d+) of (\d+)$/, vi: function (m) { return 'hiện ' + m[1] + '/' + m[2]; } },
    { re: /^(\S+) \/ (\d+) profiles$/, vi: function (m) { return m[1] + ' / ' + m[2] + ' hồ sơ'; } },

    /* roster contact ticker */
    { re: /^Last ACK (.+)$/, vi: function (m) { return 'ACK cuối ' + m[1]; } },
    { re: /^last ACK (.+)$/, vi: function (m) { return 'ACK cuối ' + m[1]; } },
    { re: /^ACKed r(\d+)$/, vi: function (m) { return 'Đã ACK r' + m[1]; } },

    /* invite */
    { re: /^Expires in (\d+:\d+) · one use, then invalid\.$/, vi: function (m) { return 'Hết hạn sau ' + m[1] + ' · chỉ dùng một lần, sau đó vô hiệu.'; } },
    { re: /^Platform: (iOS|Android) \(fixed for this device\)$/, vi: function (m) { return 'Nền tảng: ' + m[1] + ' (cố định cho thiết bị này)'; } },
    { re: /^Invite failed: (.*)$/, vi: function (m) { var t = translateText(m[1]); return 'Tạo mã mời thất bại: ' + (t || m[1]); } },

    /* assignment / revoke */
    { re: /^Moved (.+) to (.+) at global version v(\d+)\. Its target is now r(\d+); it stays pending until it acknowledges\.$/,
      vi: function (m) { return 'Đã chuyển ' + m[1] + ' sang ' + m[2] + ' ở phiên bản toàn cục v' + m[3] + '. Đích hiện tại là r' + m[4] + '; thiết bị sẽ ở trạng thái đang chờ đến khi xác nhận.'; } },
    { re: /^Revoked “(.+)”\. Its pairing is invalid; it stays listed until paired anew\.$/,
      vi: function (m) { return 'Đã thu hồi “' + m[1] + '”. Ghép nối không còn hiệu lực; thiết bị vẫn hiển thị cho tới khi ghép nối lại.'; } },
    { re: /^Assignment rejected: (.*)$/, vi: function (m) { return 'Gán thiết bị bị từ chối: ' + m[1]; } },
    { re: /^Assignment failed: (.*)$/, vi: function (m) { return 'Gán thiết bị thất bại: ' + m[1]; } },
    { re: /^Revoke rejected: (.*)$/, vi: function (m) { return 'Thu hồi bị từ chối: ' + m[1]; } },
    { re: /^Revoke failed: (.*)$/, vi: function (m) { return 'Thu hồi thất bại: ' + m[1]; } },

    /* effective policy */
    { re: /^(\d+):00 → (\d+):00( \(ends next day\))? · (enabled|disabled)( \(a schedule window or exception is active for (.+)\))?$/,
      vi: function (m) {
        var s = m[1] + ':00 → ' + m[2] + ':00' + (m[3] ? ' (kết thúc sang ngày hôm sau)' : '');
        s += ' · ' + (m[4] === 'enabled' ? 'đang bật' : 'đã tắt');
        if (m[6]) s += ' (có khung lịch trình hoặc ngoại lệ đang bật cho ' + m[6] + ')';
        return s;
      } },
    { re: /^Temporary allow: (.+) until (.+)$/, vi: function (m) { return 'Cho phép tạm thời: ' + m[1] + ' đến ' + m[2]; } },
    { re: /^(?:[^:·]+: (?:allow|limit|block|—))(?: · [^:·]+: (?:allow|limit|block|—))*$/,
      vi: function (m) {
        var rules = { allow: 'cho phép', limit: 'giới hạn', block: 'chặn' };
        return m.input.split(' · ').map(function (part) {
          var i = part.indexOf(': ');
          if (i < 0) return part;
          var rule = part.slice(i + 2);
          var t = rules[rule];
          return t ? part.slice(0, i + 2) + t : part;
        }).join(' · ');
      } },

    /* profile panel */
    { re: /^No paired devices are assigned to (.+) yet\.$/, vi: function (m) { return 'Chưa có thiết bị nào được gán ' + m[1] + '.'; } },
    { re: /^(\d+) devices? assigned — receives this profile on their next sync\.$/,
      vi: function (m) { return m[1] + ' thiết bị được gán — sẽ nhận hồ sơ này ở lần đồng bộ kế tiếp.'; } },
    { re: /^Choose a rule for (\w+)\.$/, vi: function (m) { return 'Chọn quy tắc cho ' + m[1] + '.'; } },
    { re: /^(?:Downtime window: )?(\d+):00 → (\d+):00( \(ends next day\))? · (enabled|currently disabled)$/,
      vi: function (m) {
        return m[1] + ':00 → ' + m[2] + ':00' + (m[3] ? ' (kết thúc sang ngày hôm sau)' : '') +
          ' · ' + (m[4] === 'enabled' ? 'đang bật' : 'hiện đang tắt');
      } },
    { re: /^The server moved (.+) to r(\d+) while this draft was open\. Publishing from a stale base is blocked — load the server settings and re-apply your changes\.$/,
      vi: function (m) { return 'Máy chủ đã chuyển ' + m[1] + ' sang r' + m[2] + ' khi bản nháp đang mở. Không thể xuất bản từ nền cũ — hãy tải cài đặt máy chủ rồi thực hiện lại thay đổi.'; } },
    { re: /^The (.+) policy moved to r(\d+) on the server while you had unsaved edits\. Your draft is untouched\. Load the server settings to rebase, then re-apply your changes\.$/,
      vi: function (m) { return 'Chính sách ' + m[1] + ' đã chuyển sang r' + m[2] + ' trên máy chủ khi bạn còn thay đổi chưa lưu. Bản nháp không bị ảnh hưởng. Hãy tải cài đặt máy chủ để cập nhật nền, rồi thực hiện lại.'; } },
    { re: /^Fix before publishing: (.*)$/, vi: function (m) { return 'Sửa trước khi xuất bản: ' + m[1]; } },
    { re: /^No changes from the current (.+) policy — nothing to publish\.$/,
      vi: function (m) { return 'Không có thay đổi so với chính sách ' + m[1] + ' hiện tại — không có gì để xuất bản.'; } },
    { re: /^No changes from the current (.+) policy — the server rejects no-op publications\.$/,
      vi: function (m) { return 'Không có thay đổi so với chính sách ' + m[1] + ' hiện tại — máy chủ từ chối xuất bản trùng.'; } },
    { re: /^Publishing stores a new (.+) revision \(base r(\d+)\) at global version v(\d+)\. Devices assigned to (.+) receive the new target revision on their next sync\.$/,
      vi: function (m) { return 'Xuất bản sẽ lưu phiên bản ' + m[1] + ' mới (nền r' + m[2] + ') ở phiên bản toàn cục v' + m[3] + '. Thiết bị được gán ' + m[4] + ' nhận đích mới ở lần đồng bộ kế tiếp.'; } },
    { re: /^Draft based on (.+) revision r(\d+) — this is exactly what publishing would store\.$/,
      vi: function (m) { return 'Bản nháp dựa trên ' + m[1] + ' phiên bản r' + m[2] + ' — đúng nội dung sẽ được lưu khi xuất bản.'; } },

    /* profile create / rename */
    { re: /^Name must be 1–32 characters: ASCII letters, digits, spaces, underscores or dashes\.$/,
      vi: function () { return 'Tên phải dài 1–32 ký tự: chữ ASCII, chữ số, dấu cách, gạch dưới hoặc gạch ngang.'; } },
    { re: /^A profile named “(.+)” already exists \(names are case-insensitive\)\.$/,
      vi: function (m) { return 'Đã có hồ sơ tên “' + m[1] + '” (tên không phân biệt hoa thường).'; } },
    { re: /^At most (\d+) profiles are supported — creation is full\.$/,
      vi: function (m) { return 'Hỗ trợ tối đa ' + m[1] + ' hồ sơ — đã đầy, không tạo thêm được.'; } },
    { re: /^The lab allows at most (\d+) profiles — creation is full\.$/,
      vi: function (m) { return 'Lab cho phép tối đa ' + m[1] + ' hồ sơ — đã đầy.'; } },
    { re: /^Names: 1–32 characters \(letters, digits, spaces, underscore, dash\), unique case-insensitively\.$/,
      vi: function () { return 'Tên: 1–32 ký tự (chữ, chữ số, dấu cách, gạch dưới, gạch ngang), duy nhất không phân biệt hoa thường.'; } },
    { re: /^Created “(.+)” \((.+)\) by copying (.+) at global version v(\d+)\. It starts at local r1 with an empty schedule\.$/,
      vi: function (m) { return 'Đã tạo “' + m[1] + '” (' + m[2] + ') bằng cách sao chép ' + m[3] + ' ở phiên bản toàn cục v' + m[4] + '. Bắt đầu ở r1 cục bộ với lịch trình trống.'; } },
    { re: /^Profile created at global version v(\d+)\.$/, vi: function (m) { return 'Đã tạo hồ sơ ở phiên bản toàn cục v' + m[1] + '.'; } },
    { re: /^Create rejected: (.*)$/, vi: function (m) { return 'Tạo hồ sơ bị từ chối: ' + m[1]; } },
    { re: /^Create failed: (.*)$/, vi: function (m) { return 'Tạo hồ sơ thất bại: ' + m[1]; } },
    { re: /^Renamed (.+) at global version v(\d+)\. Devices assigned to this profile keep it on their next sync\.$/,
      vi: function (m) { return 'Đã đổi tên ' + m[1] + ' ở phiên bản toàn cục v' + m[2] + '. Thiết bị được gán hồ sơ này giữ nguyên ở lần đồng bộ kế tiếp.'; } },
    { re: /^Rename rejected: (.*)$/, vi: function (m) { return 'Đổi tên bị từ chối: ' + m[1]; } },
    { re: /^Rename failed: (.*)$/, vi: function (m) { return 'Đổi tên thất bại: ' + m[1]; } },

    /* history / restore */
    { re: /^Click again within (\d+) s to restore r(\d+) of (.+) as a new revision\. Devices on this profile receive it on their next sync\.$/,
      vi: function (m) { return 'Nhấp lại trong ' + m[1] + ' s để khôi phục r' + m[2] + ' của ' + m[3] + ' thành phiên bản mới. Thiết bị trong hồ sơ này nhận ở lần đồng bộ kế tiếp.'; } },
    { re: /^Confirm restore r(\d+)$/, vi: function (m) { return 'Xác nhận khôi phục r' + m[1]; } },
    { re: /^Restored r(\d+) of (.+) as new revision r(\d+) \(global version v(\d+)\)\. (.*)$/,
      vi: function (m) {
        var tail = translateText(m[5]);
        return 'Đã khôi phục r' + m[1] + ' của ' + m[2] + ' thành phiên bản r' + m[3] +
          ' (phiên bản toàn cục v' + m[4] + '). ' + (tail || m[5]);
      } },
    { re: /^Restore rejected: (.*)$/, vi: function (m) { return 'Khôi phục bị từ chối: ' + m[1]; } },
    { re: /^Restore failed: (.*)$/, vi: function (m) { return 'Khôi phục thất bại: ' + m[1]; } },
    { re: /^restored from r(\d+)$/, vi: function (m) { return 'khôi phục từ r' + m[1]; } },
    { re: /^Policy at r(\d+)$/, vi: function (m) { return 'Chính sách tại r' + m[1]; } },

    /* publish */
    { re: /^Published (.+) revision r(\d+) \(global version v(\d+)\)\. (.*)$/,
      vi: function (m) {
        var tail = translateText(m[4]);
        return 'Đã xuất bản ' + m[1] + ' phiên bản r' + m[2] + ' (phiên bản toàn cục v' + m[3] + '). ' + (tail || m[4]);
      } },
    { re: /^Publish rejected \(stale\): (.*) Your draft is kept\. Load the server settings to rebase, then publish again\.$/,
      vi: function (m) { return 'Xuất bản bị từ chối (cũ): ' + m[1] + ' Bản nháp được giữ. Hãy tải cài đặt máy chủ để cập nhật nền rồi xuất bản lại.'; } },
    { re: /^Publish rejected: (.*)$/, vi: function (m) { return 'Xuất bản bị từ chối: ' + m[1]; } },
    { re: /^No devices are assigned to (.+) yet\.$/, vi: function (m) { return 'Chưa có thiết bị nào được gán ' + m[1] + '.'; } },
    { re: /^(\d+) devices? on this profile will receive the new target on their next sync\.$/,
      vi: function (m) { return m[1] + ' thiết bị trong hồ sơ này sẽ nhận đích mới ở lần đồng bộ kế tiếp.'; } },
    { re: /^(\d+) devices? on this profile will receive target r(\d+) on their next sync and stay pending until acknowledged\.$/,
      vi: function (m) { return m[1] + ' thiết bị trong hồ sơ này sẽ nhận đích r' + m[2] + ' ở lần đồng bộ kế tiếp và ở trạng thái đang chờ đến khi được xác nhận.'; } }
  ];

  /* Append schedule / exception / request / audit patterns */
  TEXT_PATTERNS = TEXT_PATTERNS.concat([
    /* schedule validation + chrome */
    { re: /^At most (\d+) windows per profile\.$/, vi: function (m) { return 'Tối đa ' + m[1] + ' khung mỗi hồ sơ.'; } },
    { re: /^At most (\d+) holiday dates per profile\.$/, vi: function (m) { return 'Tối đa ' + m[1] + ' ngày lễ mỗi hồ sơ.'; } },
    { re: /^At most (\d+) dates per profile\.$/, vi: function (m) { return 'Tối đa ' + m[1] + ' ngày mỗi hồ sơ.'; } },
    { re: /^Window (\d+): (.*)$/,
      vi: function (m) { var t = translateText(m[2]); return 'Khung ' + m[1] + ': ' + (t || m[2]); } },
    { re: /^Holiday date (\d+): not a valid calendar date \(YYYY-MM-DD\)\.$/,
      vi: function (m) { return 'Ngày lễ ' + m[1] + ': ngày không hợp lệ (YYYY-MM-DD).'; } },
    { re: /^Holiday date (.+) is listed twice — dates must be unique\.$/,
      vi: function (m) { return 'Ngày lễ ' + m[1] + ' bị lặp — các ngày phải duy nhất.'; } },
    { re: /^The stored schedule for (.+) changed on the server while you had unsaved window edits\. Your edits are untouched and saving is blocked — load the server schedule to rebase, then re-apply your changes\.$/,
      vi: function (m) { return 'Lịch trình đã lưu của ' + m[1] + ' đã đổi trên máy chủ khi bạn còn chỉnh sửa chưa lưu. Chỉnh sửa không bị ảnh hưởng và việc lưu bị chặn — hãy tải lịch trình máy chủ để cập nhật nền, rồi thực hiện lại.'; } },
    { re: /^Saved the schedule for (.+): (\d+) windows? · (\d+) holiday dates? at global version v(\d+)\. Devices on this profile receive the new schedule on their next sync\.$/,
      vi: function (m) { return 'Đã lưu lịch trình cho ' + m[1] + ': ' + m[2] + ' khung · ' + m[3] + ' ngày lễ ở phiên bản toàn cục v' + m[4] + '. Thiết bị trong hồ sơ này nhận lịch trình mới ở lần đồng bộ kế tiếp.'; } },
    { re: /^Schedule save rejected: (.*)$/, vi: function (m) { return 'Lưu lịch trình bị từ chối: ' + m[1]; } },
    { re: /^Schedule save failed: (.*)$/, vi: function (m) { return 'Lưu lịch trình thất bại: ' + m[1]; } },
    { re: /^Saving replaces the whole stored schedule for (.+) at global version v(\d+)\. Devices on this profile receive it on their next sync\.$/,
      vi: function (m) { return 'Lưu sẽ thay thế toàn bộ lịch trình đã lưu của ' + m[1] + ' ở phiên bản toàn cục v' + m[2] + '. Thiết bị trong hồ sơ này nhận ở lần đồng bộ kế tiếp.'; } },
    { re: /^Fix before saving: (.*)$/, vi: function (m) { return 'Sửa trước khi lưu: ' + m[1]; } },

    /* window summary: "Mon, Tue · 08:00 → 17:00[ · overnight] · Service · rule" */
    { re: /^([^·]+?) · (\d{2}:\d{2}) → (\d{2}:\d{2})( · ends after midnight \(belongs to the previous local day\))? · ([^·]+?) · ([a-z]+)$/,
      vi: function (m) {
        var days = m[1] === 'Every day' ? 'Hàng ngày' : m[1].split(', ').map(function (d) { return DAYS[d] || d; }).join(', ');
        var svc = translateText(m[5]) || m[5];
        return days + ' · ' + m[2] + ' → ' + m[3] +
          (m[4] ? ' · kết thúc sau nửa đêm (thuộc ngày cục bộ trước đó)' : '') +
          ' · ' + svc + ' · ' + ({allow:'cho phép', block:'chặn', limit:'giới hạn'}[m[6]] || m[6]);
      } },
    { re: /^Window (\d+)$/, vi: function (m) { return 'Khung giờ ' + m[1]; } },

    /* exceptions */
    { re: /^An active exception for (.+) on (.+) already exists \(until (.+)\)\. Granting again replaces it\.$/,
      vi: function (m) { return 'Đã có ngoại lệ đang bật cho ' + m[1] + ' trên ' + m[2] + ' (đến ' + m[3] + '). Cấp lại sẽ thay thế.'; } },
    { re: /^·\s*(.+)\s+allowed$/, vi: function (m) { return ' · cho phép ' + m[1]; } },
    { re: /^Expires (.+) ·$/, vi: function (m) { return 'Hết hạn ' + m[1] + ' ·'; } },
    { re: /^in (\d+)h (\d+)m$/, vi: function (m) { return 'còn ' + m[1] + 'g ' + m[2] + 'p'; } },
    { re: /^in (\d+)m (\d+)s$/, vi: function (m) { return 'còn ' + m[1] + 'p ' + m[2] + 's'; } },
    { re: /^in (\d+)s$/, vi: function (m) { return 'còn ' + m[1] + 's'; } },
    { re: /^Duration must be a whole number of minutes from (\d+) to (\d+)\.$/,
      vi: function (m) { return 'Thời lượng phải là số phút nguyên từ ' + m[1] + ' đến ' + m[2] + '.'; } },
    { re: /^Granted a temporary allow: (.+) on (.+) for (\d+) minutes?( — active until (.+)\.)? It overrides schedule windows and the base policy until then, then closes automatically\.$/,
      vi: function (m) {
        var s = 'Đã cấp cho phép tạm thời: ' + m[1] + ' trên ' + m[2] + ' trong ' + m[3] + ' phút';
        if (m[5]) s += ' — đang bật đến ' + m[5] + '.';
        return s + ' Cho phép này vượt qua các khung lịch trình và chính sách gốc đến khi hết, sau đó tự động đóng.';
      } },
    { re: /^Exception rejected: (.*)$/, vi: function (m) { return 'Cấp ngoại lệ bị từ chối: ' + m[1]; } },
    { re: /^Exception failed: (.*)$/, vi: function (m) { return 'Cấp ngoại lệ thất bại: ' + m[1]; } },
    { re: /^Cancel rejected: (.*)$/, vi: function (m) { return 'Huỷ ngoại lệ bị từ chối: ' + m[1]; } },
    { re: /^Cancel failed: (.*)$/, vi: function (m) { return 'Huỷ ngoại lệ thất bại: ' + m[1]; } },

    /* requests */
    { re: /^·\s*(.+?)\s*·\s*(\d+)\s*minutes?$/, vi: function (m) { return ' · ' + m[1] + ' · ' + m[2] + ' phút'; } },
    { re: /^requested (.+?) · decided (.+)$/, vi: function (m) { return 'Yêu cầu ' + m[1] + ' · quyết định ' + m[2]; } },
    { re: /^requested (.+)$/, vi: function (m) { return 'Yêu cầu ' + m[1]; } },
    { re: /^Approved the request(.*) — a temporary allow is now active and appears under Exceptions until it expires\.$/,
      vi: function (m) { return 'Đã duyệt yêu cầu' + m[1] + ' — cho phép tạm thời đang bật, hiển thị trong mục Ngoại lệ đến khi hết hạn.'; } },
    { re: /^Denied the request(.*) — policy is unchanged\.$/,
      vi: function (m) { return 'Đã từ chối yêu cầu' + m[1] + ' — chính sách không đổi.'; } },
    { re: /^Decision rejected: (.*)$/, vi: function (m) { return 'Quyết định bị từ chối: ' + m[1]; } },
    { re: /^Decision failed: (.*)$/, vi: function (m) { return 'Quyết định thất bại: ' + m[1]; } },

    /* audit details (fixed phrases only; labels/IDs stay verbatim) */
    { re: /^copied from (.+)$/, vi: function (m) { return 'sao chép từ ' + m[1]; } },
    { re: /^from revision (\d+)$/, vi: function (m) { return 'từ phiên bản ' + m[1]; } },
    { re: /^revision (\d+)$/, vi: function (m) { return 'phiên bản ' + m[1]; } },
    { re: /^(\d+) windows, (\d+) holidays$/, vi: function (m) { return m[1] + ' khung, ' + m[2] + ' ngày lễ'; } },
    { re: /^([a-z][a-z0-9-]*) for (\d+) min$/, vi: function (m) { return m[1] + ' trong ' + m[2] + ' phút'; } },
    { re: /^([a-z][a-z0-9-]*) expired$/, vi: function (m) { return m[1] + ' đã hết hạn'; } },
    { re: /^(\d+) updated, (\d+) added$/, vi: function (m) { return m[1] + ' cập nhật, ' + m[2] + ' thêm'; } },
    { re: /^([a-z][a-z0-9-]*) to ([a-z][a-z0-9-]*)$/, vi: function (m) { return m[1] + ' → ' + m[2]; } }
  ]);

  /* ── Attribute translation (aria-label / title / placeholder) ── */

  var ATTR_EXACT = {
    'Console sections': 'Các mục console',
    'Family profiles': 'Hồ sơ gia đình',
    'Action': 'Thao tác',
    'Waiting for the server…': 'Đang chờ máy chủ…',
    'Type to filter by device, profile, action or detail':
      'Nhập để lọc theo thiết bị, hồ sơ, thao tác hoặc chi tiết',
    'Synthetic state is saved to a private SQLite database on this lab machine. No real data, no telemetry.':
      'Trạng thái tổng hợp được lưu vào cơ sở SQLite riêng trên máy lab này. Không dữ liệu thật, không telemetry.',
    'Nothing is saved — all synthetic state is lost when the server stops.':
      'Không gì được lưu — mọi trạng thái tổng hợp mất khi máy chủ dừng.',
    'Revoked devices are not assigned. Re-pairing resets the device to Home.':
      'Thiết bị đã thu hồi không được gán. Ghép nối lại sẽ đưa thiết bị về Home.'
  };
  Object.keys(DAYS).forEach(function (d) { ATTR_EXACT[d] = DAYS[d]; });

  var ATTR_PATTERNS = [
    { re: /^Profile assignment for (.+)$/, vi: function (m) { return 'Gán hồ sơ cho ' + m[1]; } },
    { re: /^Window (\d+) kind$/, vi: function (m) { return 'Loại khung ' + m[1]; } },
    { re: /^Window (\d+) service$/, vi: function (m) { return 'Dịch vụ khung ' + m[1]; } },
    { re: /^Window (\d+) rule$/, vi: function (m) { return 'Quy tắc khung ' + m[1]; } },
    { re: /^Window (\d+) start time$/, vi: function (m) { return 'Thời gian bắt đầu khung ' + m[1]; } },
    { re: /^Window (\d+) end time$/, vi: function (m) { return 'Thời gian kết thúc khung ' + m[1]; } },
    { re: /^Remove window (\d+)$/, vi: function (m) { return 'Xoá khung ' + m[1]; } },
    { re: /^Remove holiday date (\d+)$/, vi: function (m) { return 'Xoá ngày lễ ' + m[1]; } },
    { re: /^Holiday date (\d+)$/, vi: function (m) { return 'Ngày lễ ' + m[1]; } },
    { re: /^Cancel the temporary allow for (.+) on (.+)$/,
      vi: function (m) { return 'Huỷ cho phép tạm thời ' + m[1] + ' trên ' + m[2]; } },
    { re: /^Approve the (.+) request on (.+)$/, vi: function (m) { return 'Duyệt yêu cầu ' + m[1] + ' trên ' + m[2]; } },
    { re: /^Deny the (.+) request on (.+)$/, vi: function (m) { return 'Từ chối yêu cầu ' + m[1] + ' trên ' + m[2]; } }
  ];

  /* ── Translation core ─────────────────────────────────────── */

  function norm(s) { return s.replace(/\s+/g, ' ').trim(); }

  // The same labels may span whitespace around <strong> and <code>.
  Object.keys(EXACT).forEach(function (k) { EXACT[norm(k)] = EXACT[k]; });
  Object.assign(EXACT, {
  "A device is": "Thiết bị ở trạng thái",
  "until it acknowledges its target revision,": "cho tới khi xác nhận đúng phiên bản,",
  "once acknowledged, and stays listed as": "sau khi xác nhận và được đánh dấu",
  "until paired anew with a fresh code. Use the profile selector to move a device between profiles; it receives the new profile on its next sync.": "cho đến khi ghép nối lại bằng mã mới. Khi đổi hồ sơ, thiết bị nhận cấu hình vào lần đồng bộ kế tiếp.",
  "profile.": ".",
  "state.": "hiện tại.",
  "plus any custom profiles, all beginning from the bundled r1 policy. Edit the selected profile, preview the result, and publish it as a new revision. Publishing and restoring only affect devices assigned to that profile; assignments move a single device.": "và các hồ sơ tùy chỉnh. Hãy chỉnh sửa, xem trước và lưu thành phiên bản mới. Thay đổi chỉ áp dụng cho thiết bị thuộc hồ sơ này.",
  "Built-in profiles": "Các hồ sơ mặc định",
  "windows may start. Holiday windows only apply on dates listed here.": "có thể bắt đầu. Lịch ngày nghỉ chỉ có hiệu lực vào ngày đã liệt kê.",
  "until the chosen expiry, overriding schedule windows and the base policy. Granting again for the same device and service replaces the existing exception. Exceptions close automatically on expiry, revocation or unpairing and are never inherited on re-pairing.": "đến thời hạn đã chọn, ưu tiên hơn lịch và chính sách gốc. Cấp lại sẽ thay thế ngoại lệ cũ. Ngoại lệ chấm dứt khi hết hạn, bị thu hồi hoặc hủy ghép nối.",
  "grants a temporary allow (it appears under Exceptions until it expires);": "cho phép tạm thời và tạo một ngoại lệ có thời hạn;",
  "leaves policy unchanged. Only pending requests can be decided; pending requests are cancelled automatically if the device is unpaired or revoked.": "giữ nguyên chính sách. Chỉ có thể xử lý yêu cầu đang chờ. Hủy ghép nối hoặc thu hồi thiết bị sẽ hủy các yêu cầu đang chờ.",
  "Temporarily allows": "Tạm cho phép",
  "on": "trên",
  "and": "và",
  "All services": "Tất cả dịch vụ",
  "Allow": "Cho phép",
  "Limit": "Giới hạn",
  "Block": "Chặn",
  "assign": "Gán hồ sơ",
  "request": "Yêu cầu",
  "config.restore": "Khôi phục cấu hình",
  "Contact reflects the last successful acknowledgment only — a device whose last ACK is older than 30 seconds is shown as": "Tình trạng liên hệ dựa trên lần đồng bộ thành công gần nhất. Nếu quá 30 giây, thiết bị được hiển thị là",
  "Choose one of the seven approved synthetic devices. The platform is set automatically and cannot be changed. A freshly paired device always starts on the": "Chọn một trong bảy thiết bị ảo. Hệ điều hành được chọn tự động. Hồ sơ ban đầu của thiết bị mới ghép nối là",
  "Optional time windows per profile — scheduling is off until at least one window is saved. Precedence when a window matches:": "Mỗi hồ sơ có lịch riêng. Hãy lưu ít nhất một khung giờ để bật lịch. Thứ tự ưu tiên:",
  "Unique calendar dates (YYYY-MM-DD, at most 60) on which": "Chọn tối đa 60 ngày khác nhau (YYYY-MM-DD) để khung giờ",
  "Paired devices send requests for a short single-service allowance.": "Thiết bị đã ghép nối có thể xin thêm thời gian cho một dịch vụ.",
  "Every publish, restore, assignment, schedule change, exception and request decision allocates a new, increasing global version. Admin writes are optimistic: they carry the latest known version and are rejected as stale if the server moved on.": "Khi bạn lưu chính sách, đổi lịch hoặc xử lý yêu cầu, máy chủ tăng số phiên bản. Nếu người khác đã thay đổi dữ liệu, hãy tải lại trước khi lưu."
});

  function translateExact(core) {
    var vi = Object.prototype.hasOwnProperty.call(EXACT, norm(core)) ? EXACT[norm(core)] : undefined;
    return vi === undefined ? null : vi;
  }

  function translateText(raw) {
    if (typeof raw !== 'string' || !raw.trim()) return null;
    var m = raw.match(/^(\s*)([\s\S]*?)(\s*)$/);
    var core = m[2];
    var vi = translateExact(core);
    if (vi !== null) return m[1] + vi + m[3];
    for (var i = 0; i < TEXT_PATTERNS.length; i++) {
      var p = TEXT_PATTERNS[i];
      var mm = core.match(p.re);
      if (mm) {
        try { return p.vi(mm); } catch (e) { return null; }
      }
    }
    return null;
  }

  function translateAttrValue(val) {
    if (typeof val !== 'string' || !val.trim()) return null;
    if (ATTR_EXACT[val] !== undefined) return ATTR_EXACT[val];
    for (var i = 0; i < ATTR_PATTERNS.length; i++) {
      var p = ATTR_PATTERNS[i];
      var mm = val.match(p.re);
      if (mm) {
        try { return p.vi(mm); } catch (e) { return null; }
      }
    }
    return null;
  }

  /* ── Data guards: never touch user input, IDs, profile names, labels ── */

  function inSkipZone(node) {
    var parentEl = node.parentElement;
    if (!parentEl || !parentEl.closest) return false;
    return !!parentEl.closest(SKIP_SELECTOR);
  }

  function isDataText(node) {
    var p = node.parentElement;
    if (!p) return false;
    if (p.classList && (p.classList.contains('tab-name') ||
        p.id === 'profile-name' || p.id === 'rename-profile-name')) return true;
    if (p.tagName === 'STRONG' || p.tagName === 'SPAN') {
      var gp = p.parentElement;
      if (gp && gp.classList && gp.classList.contains('record-main')) return true;
      if (gp && gp.tagName === 'TR' && gp.hasAttribute('data-label')) return true;
      if (BUILTIN_PROFILE_NAMES[(node.data || '').trim()]) return true;
    }
    return false;
  }

  /* ── Node synchronization (idempotent; echo-safe) ─────────── */

  function syncTextNode(node) {
    if (!node || node.parentNode == null) return;
    var parent = node.parentElement;
    if (parent && parent.tagName === 'OPTION') {
      // options are data except inside schedule window rows
      if (!parent.closest('.window-row') || parent.closest('[data-localized]')) return;
    } else {
      if (inSkipZone(node)) return;
      if (isDataText(node)) return;
    }
    var cur = node.data;
    if (lang === 'vi' && originals.has(node) && translateText(originals.get(node)) === cur) return;
    if (!cur || !cur.trim()) return;
    if (lang === 'vi') {
      var vi = translateText(cur);
      var ent = originals.get(node);
      if (vi !== null) {
        if (ent !== cur) originals.set(node, cur);
        if (vi !== cur) node.data = vi;
      } else if (ent !== undefined && cur !== translateText(ent)) {
        // app replaced this node's text with something untranslatable
        originals.delete(node);
      }
    } else if (originals.has(node)) {
      var en = originals.get(node);
      originals.delete(node);
      if (en !== cur) node.data = en;
    }
  }

  function syncAttr(el, name) {
    if (!el || !el.getAttribute) return;
    var cur = el.getAttribute(name);
    if (cur == null || !cur.trim()) return;
    var bag = attrOriginals.get(el);
    if (lang === 'vi') {
      var vi = translateAttrValue(cur);
      if (vi !== null) {
        if (!bag) { bag = {}; attrOriginals.set(el, bag); }
        if (bag[name] !== cur) bag[name] = cur;
        if (vi !== cur) el.setAttribute(name, vi);
      } else if (bag && bag[name] !== undefined && cur !== translateAttrValue(bag[name])) {
        delete bag[name];
        if (!Object.keys(bag).length) attrOriginals.delete(el);
      }
    } else if (bag && bag[name] !== undefined) {
      var en = bag[name];
      delete bag[name];
      if (!Object.keys(bag).length) attrOriginals.delete(el);
      if (en !== cur) el.setAttribute(name, en);
    }
  }

  function collectFromRoot(root) {
    if (!root) return;
    if (root.nodeType === 3) { syncTextNode(root); return; }
    if (root.nodeType !== 1) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var nodes = [], n;
    while ((n = walker.nextNode())) nodes.push(n);
    for (var i = 0; i < nodes.length; i++) syncTextNode(nodes[i]);
    if (root.nodeType === 1 && root.getAttribute) {
      for (var a = 0; a < ATTR_NAMES.length; a++) syncAttr(root, ATTR_NAMES[a]);
    }
    var els = root.querySelectorAll ? root.querySelectorAll('[aria-label], [title], [placeholder]') : [];
    for (var j = 0; j < els.length; j++) {
      for (var k = 0; k < ATTR_NAMES.length; k++) syncAttr(els[j], ATTR_NAMES[k]);
    }
  }

  function applyAll() {
    if (!document.body) return;
    collectFromRoot(document.body);
    try { document.documentElement.lang = lang; } catch (e) { /* non-fatal */ }
  }

  /* ── MutationObserver (no loops: writes are idempotent) ───── */

  var observer = null;

  function startObserver() {
    if (observer || !window.MutationObserver || !document.body) return;
    observer = new MutationObserver(function (records) {
      try { observer.takeRecords(); } catch (e) { /* non-fatal */ }
      for (var i = 0; i < records.length; i++) {
        var r = records[i];
        if (r.type === 'childList') {
          for (var j = 0; j < r.addedNodes.length; j++) collectFromRoot(r.addedNodes[j]);
        } else if (r.type === 'characterData') {
          if (r.target && r.target.nodeType === 3) syncTextNode(r.target);
        } else if (r.type === 'attributes') {
          var name = r.attributeName;
          if (name === 'aria-label' || name === 'title' || name === 'placeholder') {
            syncAttr(r.target, name);
          }
        }
      }
    });
    observer.observe(document.body, {
      subtree: true,
      childList: true,
      characterData: true,
      attributeFilter: ATTR_NAMES.slice()
    });
  }

  /* ── Language switch API ──────────────────────────────────── */

  function normalizeLang(value) {
    if (typeof value !== 'string') return null;
    var v = value.trim().toLowerCase();
    if (v === 'vi' || v.indexOf('vi-') === 0 || v === 'vi-vn') return 'vi';
    if (v === 'en' || v.indexOf('en-') === 0) return 'en';
    return null;
  }

  function syncKF9() {
    try {
      if (window.KF9 && typeof window.KF9.setLang === 'function') window.KF9.setLang(lang);
    } catch (e) { /* KF9 may not expose setLang */ }
  }

  function setLang(next, silent) {
    var l = normalizeLang(next);
    if (!l) return lang;
    var changed = l !== lang;
    lang = l;
    if (changed) {
      applyAll();
      syncKF9();
      if (!silent) {
        try { window.dispatchEvent(new Event('kidfw-language')); } catch (e) { /* non-fatal */ }
      }
    }
    return lang;
  }

  function KF9Lang() { return lang; }
  KF9Lang.lang = function () { return lang; };
  KF9Lang.set = function (l) { return setLang(l, false); };
  KF9Lang.toggle = function () { return setLang(lang === 'en' ? 'vi' : 'en', false); };
  KF9Lang.t = function (en) {
    if (lang !== 'vi' || typeof en !== 'string') return en;
    var vi = translateText(en);
    return vi === null ? en : vi;
  };
  window.KF9Lang = KF9Lang;

  /* Re-apply on any external language-change signal (idempotent). */
  window.addEventListener('kidfw-language', function () { applyAll(); });

  /* ── Boot ─────────────────────────────────────────────────── */

  function boot() {
    applyAll();   // no-op in default 'en'; safe if a language was set early
    startObserver();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
