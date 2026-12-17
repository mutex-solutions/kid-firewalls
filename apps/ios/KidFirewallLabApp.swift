// ---------------------------------------------------------------------------
// KidFirewallLabApp.swift
// KidFirewall offline lab app
//
// SwiftUI entry point + lab views. iOS 16+, Swift 5, SwiftUI + Foundation.
//
// The lab has no internet use: the only network path is the optional Family
// Console, which talks exclusively to the synthetic lab device API at this
// device's loopback address (http://127.0.0.1:18744) via an ephemeral
// URLSession. Requests happen only when the user deliberately presses Pair,
// Sync now or Unpair, or on a fixed 5-second schedule while the
// paired user has explicitly switched on Auto-sync while open (family.auto)
// AND the app is open and active in the foreground; leaving the foreground,
// switching the opt-in off and every pairing withdrawal cancel the schedule.
// The same deliberate-press rule covers one more control: `Request
// 15 minutes` (family.request) sends exactly one /v1/request for the service
// selected in the sample inputs, fixed at 15 minutes and only while paired.
// It never fires from the auto-sync loop or any other automatic path; an
// approval arrives later with a normal policy sync, and the request status
// explains that visibly.
// The same deliberate sync cycle also carries one compact console
// status fetch (POST /v1/status) for the selected service: Pending after a
// deliberate request, then Approved with a Remaining mm:ss countdown,
// Denied, or Ended once a grant was cancelled or expired. The countdown is
// a local foreground timer anchored on a monotonic clock; it never adds a
// network loop, and stale answers are discarded by the generation counter.
// Every UI string is bilingual: the first preferred language
// (Locale.preferredLanguages.first) selects the natural Vietnamese literals
// in FamilyR9Vietnamese, otherwise the English
// en.lproj defaults apply. The child outcome card adds a plain next-step
// block, semantic icons, wrapped text and stacked layouts at accessibility
// text sizes; no network, permission, screen or test identifier changes.
// No background jobs, no automatic sync without that opt-in, no
// retries, no redirects, 8-second timeouts, no caches, no cookies, bounded
// payloads, and no persistence of any kind: pairing data lives in memory
// only and dies with the app.
//
// The policy comes from the bundled family-policy.json (provided at
// integration time) via FamilyPolicy.parse. If it is missing or invalid the
// app shows a clear, non-destructive error and offers Retry. A policy
// received from the lab server is validated on its original raw bytes with
// the same strict FamilyPolicy pipeline (FamilyPolicy.validatedEnvelopePolicy)
// before it can replace the current state; a malformed envelope or policy
// can never mark the device synced, and a malformed policy never replaces a
// valid one. Unpair and Reset restore the bundled policy instantly and
// drop all volatile credentials without ever waiting for the network; an
// explicit Reset while paired also fires one best-effort server unpair,
// whose outcome only refines the status note.
//
// The app reads the bundled family-policy.json from the main bundle.
// ---------------------------------------------------------------------------

import CoreFoundation
import SwiftUI

// MARK: - Entry point

@main
struct KidFirewallLabApp: App {
    var body: some Scene {
        WindowGroup {
            LabRootView()
        }
    }
}

// MARK: - Localization helper

/// English defaults live in en.lproj/Localizable.strings (ASCII-only, key
/// parity checked against this file). Every UI string is bilingual:
/// the device's first preferred language (Locale.preferredLanguages.first)
/// selects the natural Vietnamese literal from FamilyR9Vietnamese when it
/// starts with "vi"; all other devices - including English test runs -
/// fall through to the en.lproj bundle via NSLocalizedString.
enum L10n {
    static var isVietnamese: Bool {
        guard let first = Locale.preferredLanguages.first else { return false }
        return first.lowercased().hasPrefix("vi")
    }

    static func text(_ key: String) -> String {
        if isVietnamese, let vietnamese = FamilyR9Vietnamese.texts[key] {
            return vietnamese
        }
        return NSLocalizedString(key, comment: "")
    }
}

/// Convenience wrapper for call sites; same language rule as L10n.
enum L9 {
    static var isVietnamese: Bool { L10n.isVietnamese }

    static func text(_ key: String) -> String { L10n.text(key) }
}

/// Full UI Vietnamese literals keyed by the exact en.lproj/Localizable.strings
/// keys (the enum name is retained for compatibility).
enum FamilyR9Vietnamese {
    static let texts: [String: String] = [
        "app.name": "KidFirewall Lab",
        "app.tagline": "Thử các quy tắc sử dụng thiết bị trong gia đình",
        "badge.lab": "MÔ PHỎNG",
        "badge.synthetic": "chỉ dữ liệu tổng hợp",
        "consent.what.title": "Bản xem trước này là gì",
        "consent.point.offline": "Các mẫu được đánh giá ngay trên thiết bị. Nếu bạn ghép nối, Bảng điều khiển gia đình tùy chọn chỉ nói chuyện với máy chủ lab tổng hợp tại địa chỉ loopback của thiết bị này.",
        "consent.point.bundled": "Ứng dụng có sẵn một bộ quy tắc mẫu để bạn dùng thử.",
        "consent.point.noNetwork": "Ngoài Bảng điều khiển gia đình tùy chọn, ứng dụng không bao giờ kết nối mạng, tài khoản hay máy chủ nào. Tại địa chỉ loopback của thiết bị này, Bảng điều khiển gia đình chỉ gửi mã ghép nối, nền tảng, đồng bộ/xác nhận chính sách và — khi bạn nhấn — dịch vụ đã chọn cùng yêu cầu cố định 15 phút. Không theo dõi hay giám sát hoạt động.",
        "consent.point.noBlocking": "Ứng dụng không chặn, lọc, giám sát hay quản lý bất cứ thứ gì trên thiết bị này.",
        "consent.point.noData": "Ứng dụng không yêu cầu dữ liệu cá nhân: chỉ có bộ chọn lab, thanh trượt, các công tắc lab rõ ràng và mã lab sáu chữ số tùy chọn.",
        "consent.child.title": "Sự đồng ý của trẻ (minh họa trong lab)",
        "consent.child.body": "Trước khi bắt đầu, hãy nhờ cha mẹ hoặc người giám hộ xem và xác nhận. Đây là dữ liệu mẫu. Bạn có thể đặt lại bất cứ lúc nào.",
        "consent.checkbox": "Tôi hiểu đây là bản mô phỏng với dữ liệu mẫu. Ứng dụng không lưu thông tin ghép nối trên thiết bị và chỉ kết nối tới máy chủ thử nghiệm khi được cho phép.",
        "consent.checkbox.hint": "Ô xác nhận bắt đầu ở trạng thái chưa tick. Hãy tick rõ ràng để tiếp tục.",
        "consent.enter": "Vào bản mô phỏng",
        "consent.transparency": "Xem cách ứng dụng sử dụng dữ liệu",
        "transparency.title": "Quyền riêng tư và dữ liệu",
        "transparency.intro": "Những gì là thật và những gì là mô phỏng trong bản xem trước này:",
        "transparency.close": "Đóng",
        "transparency.real.title": "Có thật trong bản xem trước này",
        "transparency.real.1": "Bộ máy chính sách là bộ máy đánh giá thật: nó phân tích tệp mẫu đóng gói một cách nghiêm ngặt và trả về đúng các kết quả chính sách.",
        "transparency.real.2": "Bộ quy tắc có sẵn dùng dữ liệu mẫu, không phải quy tắc của một gia đình thật.",
        "transparency.real.3": "Lựa chọn của bạn và kết quả cập nhật trực tiếp chỉ trên thiết bị này, và biến mất khi ứng dụng đóng.",
        "transparency.real.4": "Các chuỗi kết quả (allowed, limited, unavailable, blocked, paused) đến trực tiếp từ bộ máy, hiển thị bên cạnh lý do bằng ngôn ngữ đơn giản.",
        "transparency.real.5": "Bảng điều khiển gia đình là phần kết nối lab tùy chọn: Ghép nối, Đồng bộ ngay, Yêu cầu 15 phút và Hủy ghép nối là các nút rõ ràng. Chúng chỉ nói chuyện với máy chủ lab tổng hợp tại địa chỉ loopback của thiết bị này, gửi mã ghép nối, nền tảng, đồng bộ/xác nhận chính sách và — chỉ khi bạn nhấn nút yêu cầu — dịch vụ đã chọn cùng yêu cầu cố định 15 phút. Máy chủ có thể lưu các phân công, yêu cầu, quyết định, lần đồng bộ cuối và nhật ký kiểm toán tổng hợp trong SQLite. Không có giám sát hoạt động.",
        "transparency.real.6": "Công tắc Tự đồng bộ khi đang mở là tùy chọn bật: khi bật, thiết bị đã ghép nối làm mới từ máy chủ lab mỗi 5 giây khi ứng dụng đang mở và hoạt động, và việc làm mới dừng khi ứng dụng rời tiền cảnh hoặc ghép nối kết thúc. Không có yêu cầu nào diễn ra nếu không bật công tắc này hoặc không nhấn nút.",
        "transparency.sim.title": "Được mô phỏng trong bản xem trước này",
        "transparency.sim.1": "Không có việc chặn, lọc, giám sát hay quản lý thiết bị thật nào diễn ra ở bất kỳ đâu.",
        "transparency.sim.2": "Ứng dụng không đo hoạt động. Bạn tự bật hoặc tắt tín hiệu mẫu để xem kết quả thay đổi.",
        "transparency.sim.3": "Tên dịch vụ (facebook, instagram, youtube, zalo, tiktok) là các định danh lab cố định, không phải ứng dụng được kết nối.",
        "transparency.sim.4": "Không có gì được thu thập hay lưu trên thiết bị này. Việc dùng mạng duy nhất là Bảng điều khiển gia đình tùy chọn, chỉ nói chuyện với máy chủ lab tổng hợp tại địa chỉ loopback của thiết bị này.",
        "transparency.not.managed": "Bản xem trước này không quản lý, giám sát hay chặn thiết bị này. Một sản phẩm phát hành chính thức sẽ hiển thị màn hình minh bạch về thiết bị được quản lý thay vào đó.",
        "home.reset": "Đặt lại",
        "home.footer": "Chỉ trong phiên lab: mọi thứ nằm trong bộ nhớ và biến mất cùng ứng dụng. Đặt lại sẽ xóa phiên và mọi ghép nối lab, rồi quay về màn hình đồng ý.",
        "policy.title": "Chính sách lab đóng gói",
        "policy.schema": "Lược đồ",
        "policy.revision": "Phiên bản",
        "policy.bedtime.window": "Khung giờ đi ngủ",
        "policy.bedtime.state": "Giờ đi ngủ",
        "policy.bedtime.on": "Bật",
        "policy.bedtime.off": "Tắt",
        "policy.services": "Quy tắc dịch vụ",
        "policy.rule.allow": "Cho phép",
        "policy.rule.limit": "Giới hạn",
        "policy.rule.block": "Chặn",
        "policy.error.title": "Sự cố tệp chính sách",
        "policy.error.body": "Không thể dùng tệp family-policy.json đóng gói. Không có gì bị thay đổi; hãy thử lại sau khi sửa tệp:",
        "policy.error.missing": "Không tìm thấy family-policy.json trong gói ứng dụng.",
        "policy.retry": "Thử lại",
        "inputs.title": "Tình huống mẫu",
        "inputs.service": "Dịch vụ",
        "inputs.kind": "Loại nội dung",
        "inputs.hour": "Giờ mẫu",
        "inputs.service.choose": "Chọn dịch vụ",
        "inputs.kind.choose": "Chọn loại nội dung",
        "inputs.signal": "Tín hiệu mẫu (tổng hợp)",
        "inputs.signal.caption": "Công tắc lab nhân tạo. Nó không bao giờ đại diện cho phép đo thật và luôn tắt trừ khi bạn bật.",
        "inputs.bedtime.hint": "Giờ này nằm trong khung giờ đi ngủ của chính sách, vì vậy bộ máy tạm dừng mọi dịch vụ.",
        "kind.short": "Video ngắn",
        "kind.ordinary": "Trang thường",
        "kind.chat": "Trò chuyện",
        "kind.call": "Cuộc gọi",
        "result.title": "Kết quả xem trước",
        "result.placeholder": "Chưa có kết quả",
        "result.placeholder.detail": "Chọn một dịch vụ và loại nội dung ở trên, sau đó điều chỉnh giờ và tín hiệu mẫu để xem bản xem trước cục bộ.",
        "result.engine": "Kết quả từ bộ máy",
        "result.used": "Đầu vào đã dùng",
        "result.unknown.title": "Kết quả không mong đợi",
        "result.unknown.detail": "Bộ máy trả về kết quả nằm ngoài các kết quả chính sách mong đợi. Điều này không nên xảy ra trong lab.",
        "outcome.allowed.title": "Được phép",
        "outcome.allowed.detail": "Chính sách hiện tại không đặt ra giới hạn nào cho mẫu này, nên nó vẫn được phép.",
        "outcome.limited.title": "Bị giới hạn",
        "outcome.limited.detail": "Dịch vụ này có quy tắc giới hạn video ngắn. Tín hiệu mẫu đang bật nên quy tắc có hiệu lực.",
        "outcome.unavailable.title": "Chưa đủ thông tin",
        "outcome.unavailable.detail": "Quy tắc giới hạn video ngắn cần có tín hiệu mẫu. Hiện tín hiệu đang tắt.",
        "outcome.blocked.title": "Bị chặn",
        "outcome.blocked.detail": "Chính sách hiện tại đánh dấu dịch vụ này là 'block', nên bộ máy sẽ chặn nó.",
        "outcome.paused.title": "Tạm dừng",
        "outcome.paused.detail": "Giờ đi ngủ đang được bật trong chính sách này và giờ mẫu nằm trong khung giờ đi ngủ, nên bộ máy tạm dừng mọi dịch vụ trong khung giờ đó.",
        "result.next.title": "Bạn nên làm gì tiếp theo",
        "outcome.allowed.next": "Mẫu này đã ổn. Hãy chọn dịch vụ, loại nội dung hoặc giờ khác để xem kết quả xem trước khác.",
        "outcome.limited.next": "Bạn có thể chọn nội dung khác. Nếu cần thêm thời gian, hãy hỏi người lớn.",
        "outcome.unavailable.next": "Hãy bật tín hiệu mẫu để xem quy tắc dành cho video ngắn hoặc chọn nội dung khác.",
        "outcome.blocked.next": "Dịch vụ này bị chặn trong bản xem trước chính sách. Hãy chọn dịch vụ hoặc giờ khác để tiếp tục khám phá lab.",
        "outcome.paused.next": "Giờ đi ngủ đang bật trong bản xem trước. Hãy dời giờ mẫu ra ngoài khung giờ đi ngủ để xem trước kết quả ban ngày.",
        "result.unknown.next": "Hãy thử chọn mẫu lại. Nếu vẫn lỗi, nhấn Đặt lại để khởi động lại lab.",
        "summary.service": "Dịch vụ",
        "summary.kind": "Nội dung",
        "summary.hour": "Giờ",
        "summary.signal": "Tín hiệu mẫu",
        "signal.on": "bật (tổng hợp)",
        "signal.off": "tắt",
        "family.console.title": "Bảng điều khiển gia đình",
        "family.policy.title": "Chính sách Bảng điều khiển gia đình",
        "family.console.caption": "Ghép nối lab tùy chọn với bảng điều khiển gia đình tổng hợp. Yêu cầu chỉ đi tới điểm cuối loopback 127.0.0.1 trên thiết bị này: khi bạn nhấn nút, hoặc mỗi 5 giây khi công tắc Tự đồng bộ khi đang mở được bật và ứng dụng đang mở và hoạt động. Mã ghép nối và chính sách di chuyển theo cách đó; không có dữ liệu ghép nối nào được lưu trên thiết bị này.",
        "family.code.placeholder": "Mã lab sáu chữ số",
        "family.pair": "Ghép nối",
        "family.sync": "Đồng bộ ngay",
        "family.unpair": "Hủy ghép nối",
        "family.status.unpaired": "Chưa ghép nối",
        "family.status.paired": "Đã ghép nối",
        "family.status.synced.prefix": "Đã đồng bộ",
        "family.status.revoked": "Đã thu hồi ghép nối",
        "family.status.pairing": "Đang ghép nối với máy chủ lab...",
        "family.sync.working": "Đang đồng bộ với máy chủ lab...",
        "family.sync.ok": "Đã tải và xác nhận chính sách hiện tại.",
        "family.sync.failed": "Đồng bộ thất bại",
        "family.sync.stale.shown": "Đang hiển thị chính sách hợp lệ gần nhất; nó có thể đã cũ.",
        "family.sync.invalid.policy": "Chính sách từ máy chủ không hợp lệ và đã không được áp dụng.",
        "family.sync.conflict": "Phiên bản máy chủ đã thay đổi trong lúc đồng bộ. Nhấn Đồng bộ ngay để thử lại.",
        "family.ack.retry": "Xác nhận chưa hoàn tất. Nhấn Đồng bộ ngay để thử lại.",
        "family.pair.failed": "Ghép nối thất bại",
        "family.pair.invalid.policy": "Chính sách từ máy chủ không hợp lệ và đã không được áp dụng.",
        "family.revoked.detail": "Bảng điều khiển đã thu hồi ghép nối này. Chính sách đóng gói đã trở lại; hãy ghép nối lại bằng mã mới.",
        "family.unpair.local": "Đã hủy ghép nối trên thiết bị này.",
        "family.unpair.server.ok": "Máy chủ lab đã thu hồi ghép nối này.",
        "family.unpair.server.offline": "Máy chủ lab có thể chưa nhận được lệnh hủy ghép nối; hãy thu hồi từ bảng điều khiển nếu cần.",
        "family.auto": "Tự đồng bộ khi đang mở",
        "family.auto.caption": "Khi bật, thiết bị đã ghép nối này làm mới chính sách từ máy chủ lab mỗi 5 giây, nhưng chỉ khi ứng dụng đang mở và hoạt động. Việc làm mới dừng khi bạn tắt công tắc, khi ứng dụng rời tiền cảnh, hoặc khi ghép nối kết thúc. Không có làm mới nền, và không có gì được lưu trên thiết bị này.",
        "family.lastSync.label": "Đồng bộ lần cuối:",
        "family.lastSync.never": "Đồng bộ lần cuối: Chưa bao giờ",
        "family.sync.offline": "Ngoại tuyến",
        "family.request.title": "Yêu cầu 15 phút",
        "family.request.hint": "Chọn dịch vụ trong phần Tình huống mẫu để xin thêm 15 phút.",
        "family.request.ready": "Sẵn sàng yêu cầu 15 phút cho",
        "family.request.working": "Đang gửi yêu cầu tới máy chủ lab...",
        "family.request.sent": "Đã gửi yêu cầu",
        "family.request.sent.for": "cho",
        "family.request.sent.receipt": "Hãy xem quyết định trong bảng điều khiển. Đồng bộ để áp dụng phê duyệt nếu có.",
        "family.request.duplicate": "Một yêu cầu cho dịch vụ này đang chờ trong bảng điều khiển lab.",
        "family.request.failed": "Không thể gửi yêu cầu.",
        "family.request.invalid": "Phản hồi lab không phải kết quả yêu cầu hợp lệ, nên trạng thái yêu cầu chưa rõ.",
        "family.decision.approved": "Đã duyệt",
        "family.decision.pending": "Đang chờ",
        "family.decision.denied": "Từ chối",
        "family.decision.ended": "Đã kết thúc",
        "family.remaining.label": "Còn lại",
        "family.status.stale.hint": "Trạng thái có thể đã cũ. Nhấn Đồng bộ ngay để làm mới."
    ]
}

// MARK: - Outcome presentation

/// Visual + wording mapping for the five policy outcomes.
struct OutcomePresentation {
    let symbol: String
    let tint: Color
    let titleKey: String
    let detailKey: String
    let nextKey: String

    static func forOutcome(_ outcome: String) -> OutcomePresentation {
        switch outcome {
        case LabOutcome.allowed:
            return OutcomePresentation(
                symbol: "checkmark.circle.fill",
                tint: .green,
                titleKey: "outcome.allowed.title",
                detailKey: "outcome.allowed.detail",
                nextKey: "outcome.allowed.next"
            )
        case LabOutcome.limited:
            return OutcomePresentation(
                symbol: "clock.badge.exclamationmark",
                tint: .orange,
                titleKey: "outcome.limited.title",
                detailKey: "outcome.limited.detail",
                nextKey: "outcome.limited.next"
            )
        case LabOutcome.unavailable:
            return OutcomePresentation(
                symbol: "cloud.slash.fill",
                tint: .gray,
                titleKey: "outcome.unavailable.title",
                detailKey: "outcome.unavailable.detail",
                nextKey: "outcome.unavailable.next"
            )
        case LabOutcome.blocked:
            return OutcomePresentation(
                symbol: "hand.raised.fill",
                tint: .red,
                titleKey: "outcome.blocked.title",
                detailKey: "outcome.blocked.detail",
                nextKey: "outcome.blocked.next"
            )
        case LabOutcome.paused:
            return OutcomePresentation(
                symbol: "moon.zzz.fill",
                tint: .indigo,
                titleKey: "outcome.paused.title",
                detailKey: "outcome.paused.detail",
                nextKey: "outcome.paused.next"
            )
        default:
            return OutcomePresentation(
                symbol: "questionmark.circle",
                tint: .secondary,
                titleKey: "result.unknown.title",
                detailKey: "result.unknown.detail",
                nextKey: "result.unknown.next"
            )
        }
    }
}

// MARK: - Session state (in-memory only)

enum PolicyLoadState: Equatable {
    case missing
    case failed(String)
}

// MARK: - Family Console pairing state

/// Pairing lifecycle of the optional Family Console. Volatile only: it is
/// never written to disk and dies with the app.
enum FamilyPairingState: Equatable {
    case unpaired
    /// A token is held; the latest revision is not acknowledged yet.
    case paired(label: String)
    /// The current policy was downloaded and acknowledged.
    case synced(label: String, revision: Int)
}

// MARK: - Family Console status

/// One request entry of the /v1/status snapshot, scoped to the current
/// pairing only. The list is newest-first exactly as the server delivered
/// it; no ids, labels, tokens or other devices are ever part of it.
struct FamilyStatusRequest {
    let service: String
    let minutes: Int
    let status: String
    let createdAt: Date
    let decidedAt: Date?
}

/// One exception (temporary grant) of the /v1/status snapshot.
struct FamilyStatusException {
    let service: String
    let expiresAt: Date
    let source: String
}

/// The compact console decision for the selected service.
enum FamilyR9Decision: Equatable {
    case none
    case pending
    case granted
    case denied
    case ended
}

/// The parsed /v1/status reply for the current pairing. Volatile only;
/// replaced by each successful status fetch and cleared by unpair, revoke
/// and reset. It never leaves the session.
struct FamilyStatusSnapshot {
    let serverNow: Date
    let requests: [FamilyStatusRequest]
    let exceptions: [FamilyStatusException]

    /// The newest request of one service (the snapshot is newest-first).
    func newestRequest(for service: String) -> FamilyStatusRequest? {
        requests.first { $0.service == service }
    }

    /// True while one of the service's exceptions is still active at the
    /// server's own clock reading from the same reply.
    func hasActiveException(for service: String) -> Bool {
        exceptions.contains { $0.service == service && $0.expiresAt > serverNow }
    }

    /// Strict parse of the /v1/status reply: only the exact documented
    /// shape passes (top level {now, requests, exceptions}, strict per-entry
    /// keys and types, UTC timestamps in the server's fixed format).
    /// Anything else throws malformed and can never replace valid state.
    static func parse(_ data: Data) throws -> FamilyStatusSnapshot {
        let parsed: Any
        do {
            parsed = try JSONSerialization.jsonObject(with: data, options: [])
        } catch {
            throw FamilyLabError.malformed("The lab server returned invalid JSON.")
        }
        guard let object = parsed as? [String: Any] else {
            throw FamilyLabError.malformed("The status response must be a JSON object.")
        }
        guard Set(object.keys) == ["now", "requests", "exceptions"] else {
            throw FamilyLabError.malformed("The status response has unexpected fields.")
        }
        guard let nowText = object["now"] as? String,
              let serverNow = FamilyStatusTime.parse(nowText) else {
            throw FamilyLabError.malformed("The status response has an invalid clock reading.")
        }
        guard let rawRequests = object["requests"] as? [[String: Any]] else {
            throw FamilyLabError.malformed("The status requests must be a list of entries.")
        }
        var requests: [FamilyStatusRequest] = []
        for entry in rawRequests {
            guard Set(entry.keys)
                    == ["service", "minutes", "status", "createdAt", "decidedAt"],
                  let service = entry["service"] as? String,
                  let minutesNumber = entry["minutes"] as? NSNumber,
                  CFGetTypeID(minutesNumber) != CFBooleanGetTypeID(),
                  !CFNumberIsFloatType(minutesNumber),
                  let minutes = minutesNumber as? Int,
                  let status = entry["status"] as? String,
                  (status == "pending" || status == "approved"
                    || status == "denied" || status == "cancelled"),
                  let createdAtText = entry["createdAt"] as? String,
                  let createdAt = FamilyStatusTime.parse(createdAtText) else {
                throw FamilyLabError.malformed("The status response has an invalid request entry.")
            }
            let decidedAt: Date?
            if let decidedAtText = entry["decidedAt"] as? String {
                guard let decidedDate = FamilyStatusTime.parse(decidedAtText) else {
                    throw FamilyLabError.malformed("The status response has an invalid request entry.")
                }
                decidedAt = decidedDate
            } else if entry["decidedAt"] is NSNull {
                decidedAt = nil
            } else {
                throw FamilyLabError.malformed("The status response has an invalid request entry.")
            }
            requests.append(FamilyStatusRequest(
                service: service,
                minutes: minutes,
                status: status,
                createdAt: createdAt,
                decidedAt: decidedAt
            ))
        }
        guard let rawExceptions = object["exceptions"] as? [[String: Any]] else {
            throw FamilyLabError.malformed("The status exceptions must be a list of entries.")
        }
        var exceptions: [FamilyStatusException] = []
        for entry in rawExceptions {
            guard Set(entry.keys) == ["service", "expiresAt", "source"],
                  let service = entry["service"] as? String,
                  let expiresAtText = entry["expiresAt"] as? String,
                  let expiresAt = FamilyStatusTime.parse(expiresAtText),
                  let source = entry["source"] as? String else {
                throw FamilyLabError.malformed("The status response has an invalid exception entry.")
            }
            exceptions.append(FamilyStatusException(
                service: service,
                expiresAt: expiresAt,
                source: source
            ))
        }
        return FamilyStatusSnapshot(
            serverNow: serverNow,
            requests: requests,
            exceptions: exceptions
        )
    }
}

/// Lab session state. Nothing is persisted: consent, selections, the mock
/// signal, the parsed policy and the volatile Family Console pairing live in
/// memory and die with the app.
@MainActor
final class LabSession: ObservableObject {
    @Published var policy: FamilyPolicy?
    @Published var policyIssue: PolicyLoadState?
    @Published var consentAcknowledged: Bool = false  // never defaulted on
    @Published var sessionActive: Bool = false
    @Published var selectedService: String = ""       // "" = nothing chosen
    @Published var selectedKind: String = ""          // "" = nothing chosen
    @Published var selectedHour: Int = 12
    @Published var mockSignal: Bool = false           // synthetic, off by default

    // MARK: Family Console - volatile lab pairing, in-memory only

    /// Six-digit pairing code being typed into the family.code field.
    @Published var familyCodeInput: String = ""
    /// Current pairing lifecycle; drives the status text and the buttons.
    @Published private(set) var familyState: FamilyPairingState = .unpaired
    /// Transient detail line under the status (errors, retries, notices).
    @Published var familyStatusDetail: String = ""
    /// Persistent Family Console notice for the consent screen. Set when an
    /// explicit Reset could not reach the lab server to unpair, so the
    /// console-revoke caveat stays visible even after the home session ends.
    @Published var familyConsentNotice: String = ""
    /// True while one deliberate lab request is in flight.
    @Published var familyBusy: Bool = false
    /// The `family.auto` opt-in switch state. OFF by default, only
    /// available once paired; while it is on and the scene is active the
    /// session refreshes every 5 seconds. Never persisted.
    @Published var familyAutoSyncEnabled: Bool = false
    /// Local time of the last successful acknowledgement, shown as
    /// `Last sync: ...`. Kept visible across errors; cleared by local
    /// unpair, revoke and reset. Never persisted.
    @Published private(set) var familyLastSyncAt: Date?
    /// The outcome line of the deliberate 15-minute request
    /// (`family.requestStatus`). Empty until the first deliberate request
    /// of this pairing; the success text starts with the exact
    /// `Request sent` and carries the pending-approval explanation. Cleared
    /// by local unpair, revoke and reset. Never persisted.
    @Published private(set) var familyRequestStatus: String = ""

    /// The service a successful deliberate request marked pending. It
    /// shows the Pending line until a newer status snapshot supersedes it.
    /// Cleared by unpair, revoke and reset. Never persisted.
    @Published private(set) var familyRequestPendingService: String?
    /// The parsed /v1/status snapshot of the current pairing, or nil
    /// until the first successful status fetch. Volatile; cleared on unpair,
    /// revoke and reset. Never persisted.
    @Published private(set) var familyStatusSnapshot: FamilyStatusSnapshot?
    /// The live foreground countdown in whole seconds for the selected
    /// service, or nil when no live grant is being counted down.
    @Published private(set) var familyR9RemainingSeconds: Int?
    /// True when the displayed decision may be stale (its countdown
    /// reached zero, or the last status attempt failed) and a sync should
    /// refresh it. The display never implies the policy itself changed.
    @Published private(set) var familyR9StaleHint: Bool = false

    /// Volatile bearer token. Never published, never displayed, never logged
    /// and never written anywhere; dropped on unpair, revoke and reset.
    private var familyToken: String?
    /// Verbatim override for the exact status text
    /// ("Pairing revoked"). Cleared by the next pairing action or reset.
    private var familyStatusOverride: String?
    /// Monotonic counter, bumped on every family action and on reset.
    /// In-flight work captures the counter it started with and is discarded
    /// when it no longer matches, so a reset or a newer action can never be
    /// silently overwritten by a stale response (also across thread hops).
    private var familyGeneration = 0
    /// True while the scene is active (foreground and resumed). The
    /// auto-sync schedule runs only while this and family.auto are both true.
    private var familySceneActive = false
    /// The running auto-sync loop task, if any. Cancelling it is how all
    /// scheduled refresh work is stopped; there are no other background jobs.
    private var familyAutoLoopTask: Task<Void, Never>?

    /// Monotonic countdown anchors per granted service: remaining
    /// seconds at the anchor uptime (ProcessInfo.systemUptime, which never
    /// jumps with the wall clock). Volatile only.
    private var familyR9Anchors: [String: (remaining: TimeInterval, uptime: TimeInterval)] = [:]
    /// Services whose local countdown already reached zero, until the
    /// next successful status fetch. Volatile only.
    private var familyR9ExpiredServices: Set<String> = []
    /// The local 1-second foreground countdown timer. It only redraws
    /// text - it never touches the network - and it runs only while the
    /// selected service shows a live grant and the scene is active.
    private var familyR9Timer: Timer?

    /// True while the policy in memory came from the lab server (Family
    /// Console) instead of the bundled fixture. Drives the policy card title
    /// only; never persisted.
    private var policyIsRemote = false

    /// Ephemeral loopback-only lab client. Created with the session but
    /// sends nothing until a deliberate button press.
    private let familyTransport = FamilyLabTransport()

    /// Loads the bundled family-policy.json. Reads nothing else, ever.
    func loadPolicy() {
        policyIsRemote = false
        policy = nil
        policyIssue = nil
        guard let url = Bundle.main.url(forResource: "family-policy", withExtension: "json") else {
            policyIssue = .missing
            return
        }
        do {
            let data = try Data(contentsOf: url)
            policy = try FamilyPolicy.parse(data)
            policyIssue = nil
        } catch {
            policy = nil
            policyIssue = .failed(describe(error))
        }
    }

    /// Stops the session and returns to the consent screen. The Family
    /// Console withdrawal happens first and is instant: any in-flight lab
    /// response is invalidated, the credential is dropped right away and
    /// the bundled policy is restored. When the device was paired, this
    /// explicit Reset also fires one best-effort server unpair; that
    /// request never blocks or gates any local state, and if it fails the
    /// UI explains that the console may still need a revoke. This Reset also
    /// cancels the auto-sync schedule and clears its opt-in; no other
    /// network activity happens automatically, ever.
    func reset() {
        let tokenToRevoke = familyToken
        clearFamilyPairing()
        consentAcknowledged = false
        sessionActive = false
        selectedService = ""
        selectedKind = ""
        selectedHour = 12
        mockSignal = false
        if let token = tokenToRevoke {
            familyStatusDetail = L10n.text("family.unpair.local")
            notifyServerUnpair(token: token)
        }
    }

    var isSampleReady: Bool {
        !selectedService.isEmpty && !selectedKind.isEmpty
    }

    /// Pure computed evaluation of the current sample; nil when incomplete.
    /// UI inputs are constrained to valid schema values, so the engine
    /// cannot throw here; a nil outcome simply keeps the placeholder visible.
    var currentOutcome: String? {
        guard let policy = policy, isSampleReady else { return nil }
        return try? policy.evaluate(
            service: selectedService,
            kind: selectedKind,
            signal: mockSignal,
            hour: selectedHour
        )
    }

    var isHourInsideBedtime: Bool {
        guard let policy = policy, policy.downtimeEnabled else { return false }
        return policy.isBedtimeActive(atHour: selectedHour)
    }

    var sampleSummary: String {
        let serviceText = selectedService.isEmpty ? "-" : selectedService
        let kindText = selectedKind.isEmpty ? "-" : L10n.text("kind.\(selectedKind)")
        let hourText = LabClock.label(selectedHour)
        let signalText = mockSignal ? L10n.text("signal.on") : L10n.text("signal.off")
        return "\(L10n.text("summary.service")): \(serviceText)\n"
            + "\(L10n.text("summary.kind")): \(kindText)\n"
            + "\(L10n.text("summary.hour")): \(hourText)\n"
            + "\(L10n.text("summary.signal")): \(signalText)"
    }

    private func describe(_ error: Error) -> String {
        if let detailed = error as? CustomStringConvertible {
            return detailed.description
        }
        return error.localizedDescription
    }

    // MARK: Family Console status and enablement

    /// The policy card title key: the bundled fixture title while the device
    /// is unpaired, the Family Console policy title while a remote policy is
    /// active.
    var policyCardTitleKey: String {
        policyIsRemote ? "family.policy.title" : "policy.title"
    }

    /// The status line shown through the family.status identifier. The two
    /// exact texts are assembled here: `Synced: <label> · r<N>` and
    /// `Pairing revoked`. The middle dot is deliberately kept out of
    /// Localizable.strings, which stays ASCII-only. No token or code is
    /// ever part of this text.
    var familyStatusText: String {
        if let override = familyStatusOverride {
            return override
        }
        switch familyState {
        case .unpaired:
            return L10n.text("family.status.unpaired")
        case .paired(let label):
            return "\(L10n.text("family.status.paired")): \(label)"
        case .synced(let label, let revision):
            return "\(L10n.text("family.status.synced.prefix")): \(label) · r\(revision)"
        }
    }

    /// The `family.lastSync` line: the local time of the last successful
    /// acknowledgement. Kept visible even while errors are shown; reads
    /// `Last sync: Never` until the first successful ACK and is cleared by
    /// local unpair, revoke and reset. No token, code or server data is
    /// ever part of this text.
    var familyLastSyncText: String {
        guard let date = familyLastSyncAt else {
            return L10n.text("family.lastSync.never")
        }
        return "\(L10n.text("family.lastSync.label")) \(FamilyLabClock.stamp(date))"
    }

    /// The `family.requestStatus` line. Until the first deliberate request
    /// of this pairing it explains the fixed 15-minute length and the need
    /// to choose a service in the sample inputs; afterwards it carries the
    /// outcome, which always starts with the exact text `Request sent` on
    /// success. No token or code is ever part of this text.
    var familyRequestStatusText: String {
        if !familyRequestStatus.isEmpty {
            return familyRequestStatus
        }
        if selectedService.isEmpty {
            return L10n.text("family.request.hint")
        }
        return "\(L10n.text("family.request.ready")) \(selectedService)."
    }

    /// The compact console decision for the selected service, derived
    /// from the deliberate-request marker, the local countdown knowledge
    /// and the last status snapshot. Pure and synchronous; no network ever
    /// happens here.
    var familyR9Decision: FamilyR9Decision {
        guard !selectedService.isEmpty else { return .none }
        // A successful deliberate request is the freshest truth for its
        // service until a newer snapshot supersedes it.
        if familyRequestPendingService == selectedService {
            return .pending
        }
        if familyR9ExpiredServices.contains(selectedService) {
            return .ended
        }
        if let snapshot = familyStatusSnapshot,
           snapshot.hasActiveException(for: selectedService) {
            return .granted
        }
        if let snapshot = familyStatusSnapshot,
           let newest = snapshot.newestRequest(for: selectedService) {
            switch newest.status {
            case "pending": return .pending
            case "denied": return .denied
            case "cancelled": return .ended
            case "approved": return .ended
            default: break
            }
        }
        return .none
    }

    /// The decision line text, in the device's preferred language.
    var familyR9DecisionText: String {
        switch familyR9Decision {
        case .none:
            return ""
        case .pending:
            return L9.text("family.decision.pending")
        case .granted:
            return L9.text("family.decision.approved")
        case .denied:
            return L9.text("family.decision.denied")
        case .ended:
            return L9.text("family.decision.ended")
        }
    }

    /// The countdown line text (`Remaining mm:ss`), or nil when the
    /// selected service has no live grant. The mm:ss part is built from
    /// plain integers, so it is locale-independent.
    var familyR9RemainingText: String? {
        guard familyR9Decision == .granted,
              let seconds = familyR9RemainingSeconds else { return nil }
        let clamped = max(0, seconds)
        return "\(L9.text("family.remaining.label")) "
            + String(format: "%02d:%02d", clamped / 60, clamped % 60)
    }

    var canPairFamily: Bool {
        familyState == .unpaired && !familyBusy && familyCodeInput.count == 6
    }

    var canSyncFamily: Bool {
        familyState != .unpaired && !familyBusy
    }

    var canUnpairFamily: Bool {
        familyState != .unpaired && !familyBusy
    }

    /// The deliberate request button is enabled only while paired,
    /// while nothing else is in flight and a service is chosen in the
    /// sample inputs picker. It is rendered only while paired and gone
    /// again on unpair, revoke and reset.
    var canRequestFamily: Bool {
        familyState != .unpaired && !familyBusy && !selectedService.isEmpty
    }

    // MARK: Family Console auto-sync

    /// The opt-in setter behind the `family.auto` switch. Only valid once
    /// paired; switching it off cancels the scheduled refresh immediately.
    func setFamilyAutoSync(enabled: Bool) {
        guard familyState != .unpaired else {
            familyAutoSyncEnabled = false
            return
        }
        familyAutoSyncEnabled = enabled
        updateFamilyAutoSyncLoop()
    }

    /// Scene-phase plumbing from the root view. Auto-sync runs only while
    /// the scene is active: leaving the foreground cancels the scheduled
    /// work, and returning to the foreground resumes it when still opted in.
    func setFamilySceneActive(_ active: Bool) {
        familySceneActive = active
        updateFamilyAutoSyncLoop()
        // The foreground countdown resumes (and re-reads its monotonic
        // anchor) with the scene; it never runs in the background.
        if active {
            refreshFamilyR9Countdown()
        }
        updateFamilyR9Timer()
    }

    /// Starts or stops the scheduled refresh so it runs exactly when the
    /// opt-in is on, the scene is active and the device is paired. Nothing
    /// else is ever scheduled; there are no background tasks.
    private func updateFamilyAutoSyncLoop() {
        let shouldRun = familyAutoSyncEnabled && familySceneActive && familyState != .unpaired
        if shouldRun {
            guard familyAutoLoopTask == nil else { return }
            familyAutoLoopTask = Task { [weak self] in
                guard let self = self else { return }
                await self.runFamilyAutoSyncLoop()
            }
        } else {
            familyAutoLoopTask?.cancel()
            familyAutoLoopTask = nil
        }
    }

    /// The scheduled loop: one refresh right after the loop starts, then one
    /// every 5 seconds, until it is cancelled (opt-in off, scene left,
    /// unpair, revoke or reset). Overlaps are impossible because each tick
    /// refuses to start while another request is in flight.
    private func runFamilyAutoSyncLoop() async {
        while !Task.isCancelled {
            performAutoSyncTick()
            do {
                try await Task.sleep(nanoseconds: FamilyAutoSyncTiming.intervalNanoseconds)
            } catch {
                return
            }
        }
    }

    /// One automatic refresh: the manual Sync now path minus the "working"
    /// detail text, so automatic and manual behavior stay consistent. A
    /// transport failure keeps the last validated policy and surfaces
    /// `Offline`; recovery happens on the next tick or a manual retry. The
    /// generation counter still discards stale responses.
    private func performAutoSyncTick() {
        guard familyAutoSyncEnabled, familySceneActive,
              canSyncFamily, let token = familyToken else { return }
        if case .synced(let label, _) = familyState {
            familyState = .paired(label: label)
        }
        let generation = familyGeneration
        familyBusy = true
        Task { [weak self] in
            guard let self = self else { return }
            do {
                let policyData = try await self.familyTransport.sync(token: token)
                self.applySyncPolicy(policyData, token: token, generation: generation)
            } catch let error as FamilyLabError {
                self.applySyncError(error, generation: generation)
            } catch {
                self.applySyncError(FamilyLabError.transport("Sync failed."), generation: generation)
            }
        }
    }

    /// Cancels the scheduled refresh and clears the opt-in. Every pairing
    /// withdrawal (unpair, revoke, reset) calls this: scheduled work must
    /// never outlive the pairing it belongs to.
    private func stopFamilyAutoSync() {
        familyAutoLoopTask?.cancel()
        familyAutoLoopTask = nil
        familyAutoSyncEnabled = false
    }

    // MARK: Family Console actions

    /// Deliberate pairing action: pair with the lab server, validate the
    /// returned policy, then acknowledge its revision so the console stops
    /// showing this device as pending. One button press, no background work.
    func pairFamily() {
        guard canPairFamily else { return }
        let code = familyCodeInput
        // The code belongs to this press only: clear it immediately so it is
        // never retained in the field or the session.
        familyCodeInput = ""
        familyGeneration += 1
        let generation = familyGeneration
        familyStatusOverride = nil
        familyBusy = true
        familyStatusDetail = L10n.text("family.status.pairing")
        Task { [weak self] in
            guard let self = self else { return }
            do {
                let result = try await self.familyTransport.pair(code: code)
                self.applyPairResult(result, generation: generation)
            } catch let error as FamilyLabError {
                self.applyPairError(error, generation: generation)
            } catch {
                self.applyPairError(FamilyLabError.transport("Pairing failed."), generation: generation)
            }
        }
    }

    /// Deliberate manual sync: download the current policy, validate it,
    /// then acknowledge it. Never automatic, never retried in the background.
    func syncFamilyNow() {
        guard canSyncFamily, let token = familyToken else { return }
        // Demote before touching the network: if this sync fails, the UI
        // must never keep claiming "Synced". The last validated policy and
        // its revision stay visible in the policy card until a newer one is
        // validated.
        if case .synced(let label, _) = familyState {
            familyState = .paired(label: label)
        }
        familyGeneration += 1
        let generation = familyGeneration
        familyBusy = true
        familyStatusDetail = L10n.text("family.sync.working")
        Task { [weak self] in
            guard let self = self else { return }
            do {
                let policyData = try await self.familyTransport.sync(token: token)
                self.applySyncPolicy(policyData, token: token, generation: generation)
            } catch let error as FamilyLabError {
                self.applySyncError(error, generation: generation)
            } catch {
                self.applySyncError(FamilyLabError.transport("Sync failed."), generation: generation)
            }
        }
    }

    /// Deliberate paired request: ask the lab console for a fixed
    /// 15-minute temporary allowance for the service chosen in the sample
    /// inputs. Exactly one request per button press, never automatic and
    /// never from the auto-sync loop. A 200 "pending" reply only sets the
    /// family.requestStatus line: no policy, result or pairing state
    /// changes here, because an approval arrives later with a normal sync.
    func requestFamilyAccess() {
        guard canRequestFamily, let token = familyToken else { return }
        // The service belongs to this press only: it is captured now, from
        // the current picker selection, and never read again afterwards.
        let service = selectedService
        familyGeneration += 1
        let generation = familyGeneration
        familyBusy = true
        familyRequestStatus = ""
        familyStatusDetail = L10n.text("family.request.working")
        Task { [weak self] in
            guard let self = self else { return }
            do {
                try await self.familyTransport.request(
                    token: token,
                    service: service,
                    minutes: FamilyRequestTiming.minutes
                )
                self.applyRequestSuccess(generation: generation, service: service)
            } catch let error as FamilyLabError {
                self.applyRequestError(error, generation: generation)
            } catch {
                self.applyRequestError(
                    FamilyLabError.transport("The lab request could not be completed."),
                    generation: generation
                )
            }
        }
    }

    /// Deliberate unpair: the local withdrawal is immediate and never waits
    /// for the network - the credential is dropped and the bundled policy
    /// restored right away - and the server call is best effort only. If the
    /// server cannot be reached, the UI explains that it may still need a
    /// revoke from the console.
    func unpairFamily() {
        guard canUnpairFamily, let token = familyToken else { return }
        clearFamilyPairing()
        familyStatusDetail = L10n.text("family.unpair.local")
        notifyServerUnpair(token: token)
    }

    /// Best-effort server-side unpair for a credential that was already
    /// dropped locally. Exactly one request per deliberate action (the
    /// Unpair button, or an explicit Reset while paired); the outcome only
    /// refines the status detail line and never gates any local state. A
    /// failure surfaces the explicit console-revoke caveat.
    private func notifyServerUnpair(token: String) {
        let generation = familyGeneration
        Task { [weak self] in
            guard let self = self else { return }
            do {
                try await self.familyTransport.unpair(token: token)
                guard generation == self.familyGeneration else { return }
                self.familyStatusDetail = L10n.text("family.unpair.server.ok")
            } catch {
                guard generation == self.familyGeneration else { return }
                let caveat = L10n.text("family.unpair.server.offline")
                self.familyStatusDetail = caveat
                // Keep the caveat visible on the consent screen too, so an
                // offline Reset never hides the console-revoke explanation.
                self.familyConsentNotice = caveat
            }
        }
    }

    /// Best-effort cleanup for a token the device must never use (a reset
    /// during an in-flight pair). Exactly one request; the outcome never
    /// gates local state and never blocks anything.
    private func revokeOrphanToken(_ token: String) {
        Task { [weak self] in
            guard let self = self else { return }
            try? await self.familyTransport.unpair(token: token)
        }
    }

    /// Enters the lab preview: a fresh session never inherits the previous
    /// session's Family Console notice or detail text.
    func enterLab() {
        familyConsentNotice = ""
        familyStatusDetail = ""
        sessionActive = true
    }

    // MARK: Family Console state application

    private func applyPairResult(_ result: FamilyLabTransport.PairResult, generation: Int) {
        guard generation == familyGeneration, sessionActive else {
            // A reset (or a newer action) happened while the pair request
            // was in flight. The server may already have consumed the code
            // and created a pairing this device can no longer reach, so
            // revoke the late token best-effort; never apply it to the
            // current state.
            revokeOrphanToken(result.token)
            return
        }
        familyToken = result.token
        familyStatusOverride = nil
        familyCodeInput = ""
        familyState = .paired(label: result.label)
        var acknowledgedRevision: Int?
        if let parsed = try? FamilyPolicy.parse(result.policy) {
            // Strong validation: only a policy that parses exactly like the
            // bundled fixture may replace the current state.
            policy = parsed
            policyIssue = nil
            policyIsRemote = true
            acknowledgedRevision = parsed.revision
        } else {
            familyStatusDetail = L10n.text("family.pair.invalid.policy")
        }
        guard let revision = acknowledgedRevision else {
            familyBusy = false
            return
        }
        // Acknowledge inside the same deliberate action; the retry path is
        // the Sync now button, never a background job.
        let token = result.token
        let label = result.label
        Task { [weak self] in
            guard let self = self else { return }
            do {
                try await self.familyTransport.ack(token: token, revision: revision)
                self.applyAckSuccess(label: label, revision: revision, generation: generation)
            } catch {
                self.applyAckFailure(error, generation: generation)
            }
        }
    }

    private func applyPairError(_ error: FamilyLabError, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        familyBusy = false
        // A pair request carries no bearer token, so 401 cannot mean a
        // revoked pairing here; any failure simply keeps the device unpaired.
        switch error {
        case .httpStatus(_, let reason):
            if let reason = reason, !reason.isEmpty {
                familyStatusDetail = "\(L10n.text("family.pair.failed")): \(reason)."
            } else {
                familyStatusDetail = L10n.text("family.pair.failed")
            }
        case .transport(let reason), .malformed(let reason):
            familyStatusDetail = "\(L10n.text("family.pair.failed")): \(reason)"
        }
    }

    private func applySyncPolicy(_ policyData: Data, token: String, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        // Strong validation: a malformed policy must never replace valid
        // state; the last validated policy stays visible.
        guard let parsed = try? FamilyPolicy.parse(policyData) else {
            familyBusy = false
            familyStatusDetail = L10n.text("family.sync.invalid.policy")
            return
        }
        policy = parsed
        policyIssue = nil
        policyIsRemote = true
        // Not "synced" until the acknowledgement succeeds: no false synced
        // status is ever shown.
        let label: String
        switch familyState {
        case .paired(let existing), .synced(let existing, _):
            label = existing
        case .unpaired:
            label = ""
        }
        familyState = .paired(label: label)
        Task { [weak self] in
            guard let self = self else { return }
            do {
                try await self.familyTransport.ack(token: token, revision: parsed.revision)
                self.applyAckSuccess(label: label, revision: parsed.revision, generation: generation)
            } catch {
                self.applyAckFailure(error, generation: generation)
            }
        }
    }

    private func applySyncError(_ error: FamilyLabError, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        familyBusy = false
        switch error {
        case .httpStatus(let status, let reason) where status == 401:
            // One-sided console revoke: bundled policy back, pairing cleared,
            // exact status text, back to the unpaired state.
            applyRevoked(generation: generation)
        case .httpStatus(_, let reason):
            if let reason = reason, !reason.isEmpty {
                familyStatusDetail = "\(L10n.text("family.sync.failed")): \(reason). \(L10n.text("family.sync.stale.shown"))"
            } else {
                familyStatusDetail = "\(L10n.text("family.sync.failed")). \(L10n.text("family.sync.stale.shown"))"
            }
        case .transport(let reason):
            // Transport failure: keep the previously validated policy and
            // show Offline visibly. The next manual or automatic retry
            // recovers; a false synced status is never shown.
            familyStatusDetail = "\(L10n.text("family.sync.offline")): \(reason) \(L10n.text("family.sync.stale.shown"))"
        case .malformed(let reason):
            // Server answered with something unusable: keep the previously
            // validated policy; this is not a reachability statement.
            familyStatusDetail = "\(reason) \(L10n.text("family.sync.stale.shown"))"
        }
        // A failed sync leaves the last status snapshot visible but
        // possibly stale; the hint points at the manual or automatic retry.
        if familyR9Decision != .none {
            familyR9StaleHint = true
        }
    }

    private func applyAckSuccess(label: String, revision: Int, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        familyState = .synced(label: label, revision: revision)
        // Record the successful ACK time for the family.lastSync line.
        familyLastSyncAt = Date()
        familyStatusDetail = L10n.text("family.sync.ok")
        familyBusy = false
        // One status fetch rides the completed sync cycle for the
        // current pairing; it is not a separate loop and never runs
        // outside an already-deliberate sync (manual press, auto-sync tick
        // or the pairing acknowledgement).
        fetchFamilyStatus(generation: generation)
    }

    private func applyAckFailure(_ error: Error, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        familyBusy = false
        if case FamilyLabError.httpStatus(let status, _) = error, status == 401 {
            applyRevoked(generation: generation)
            return
        }
        // The policy is validated but the status cycle did not complete;
        // any visible decision may be stale until the next sync.
        if familyR9Decision != .none {
            familyR9StaleHint = true
        }
        if case FamilyLabError.httpStatus(409, _) = error {
            // Stale ack: show retry, never a false synced status.
            familyStatusDetail = L10n.text("family.sync.conflict")
            return
        }
        if case FamilyLabError.transport(let reason) = error {
            // Transport failure after a validated download: show Offline
            // visibly and keep the last validated policy; a manual or
            // automatic retry recovers.
            familyStatusDetail = "\(L10n.text("family.sync.offline")): \(reason) \(L10n.text("family.sync.stale.shown"))"
            return
        }
        familyStatusDetail = L10n.text("family.ack.retry")
    }

    /// Request success: the console accepted the pending request. The
    /// line is an accurate historical receipt of this press: it always
    /// starts with the exact text `Request sent`, names the service that
    /// was requested and points at the console decision and the sync that
    /// applies any approval. It stays true after later syncs or service
    /// changes. Nothing else changes: the last validated policy and the
    /// current result stay.
    private func applyRequestSuccess(generation: Int, service: String) {
        guard generation == familyGeneration, sessionActive else { return }
        familyBusy = false
        familyStatusDetail = ""
        familyRequestStatus = "\(L10n.text("family.request.sent")) \(L10n.text("family.request.sent.for")) \(service). \(L10n.text("family.request.sent.receipt"))"
        // The successful request is the fresh truth for its service
        // until the next status fetch supersedes it: show Pending now, and
        // stop any countdown timer that no longer matches the decision.
        familyRequestPendingService = service
        updateFamilyR9Timer()
    }

    /// Request failure paths. 401 is the same one-sided console revoke
    /// as a failed sync; 409 means a request for this label/service is
    /// already pending (never claimed as sent); transport failures are
    /// shown as Offline; anything else keeps the last validated policy and
    /// explains that the request state is unknown.
    private func applyRequestError(_ error: FamilyLabError, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        familyBusy = false
        familyStatusDetail = ""
        switch error {
        case .httpStatus(let status, let reason) where status == 401:
            applyRevoked(generation: generation)
        case .httpStatus(409, let reason):
            if let reason = reason, !reason.isEmpty {
                familyRequestStatus = "\(L10n.text("family.request.duplicate")) \(reason)"
            } else {
                familyRequestStatus = L10n.text("family.request.duplicate")
            }
        case .httpStatus(_, let reason):
            if let reason = reason, !reason.isEmpty {
                familyRequestStatus = "\(L10n.text("family.request.failed")): \(reason)."
            } else {
                familyRequestStatus = L10n.text("family.request.failed")
            }
        case .transport(let reason):
            familyRequestStatus = "\(L10n.text("family.sync.offline")): \(reason)"
        case .malformed(let reason):
            familyRequestStatus = "\(reason) \(L10n.text("family.request.invalid"))"
        }
    }

    // MARK: Family Console status

    /// One status fetch inside an already-deliberate sync cycle. This
    /// is never a separate loop: it only runs right after a completed sync
    /// acknowledgement (manual Sync now, an auto-sync tick, or the pairing
    /// acknowledgement), exactly as the protocol requires. The generation
    /// counter discards stale answers across resets and newer actions.
    private func fetchFamilyStatus(generation: Int) {
        guard let token = familyToken else { return }
        Task { [weak self] in
            guard let self = self else { return }
            do {
                let snapshot = try await self.familyTransport.status(token: token)
                self.applyFamilyStatusSuccess(snapshot, generation: generation)
            } catch let error as FamilyLabError {
                self.applyFamilyStatusError(error, generation: generation)
            } catch {
                self.applyFamilyStatusError(
                    FamilyLabError.transport("The status request could not be completed."),
                    generation: generation
                )
            }
        }
    }

    /// Apply one fresh status snapshot and re-derive the displayed
    /// decision. The snapshot supersedes the pending marker whenever it
    /// carries an entry for the marker service (the request was committed
    /// before its success reply, so every fetch started after that success
    /// must see it); the marker is kept only when the snapshot is simply
    /// silent about it.
    private func applyFamilyStatusSuccess(_ snapshot: FamilyStatusSnapshot, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        familyStatusSnapshot = snapshot
        if let marker = familyRequestPendingService,
           snapshot.newestRequest(for: marker) == nil {
            // Keep the marker: the snapshot has nothing to say about the
            // pending request; the display must never regress to blank.
        } else {
            familyRequestPendingService = nil
        }
        // The new snapshot supersedes every local timing fact: anchors and
        // local expiries are rebuilt from the server's own clock reading.
        familyR9ExpiredServices.removeAll()
        familyR9Anchors.removeAll()
        familyR9StaleHint = false
        ensureFamilyR9Anchor(for: selectedService)
        refreshFamilyR9Countdown()
        updateFamilyR9Timer()
    }

    /// Status fetch failure paths. 401 is the same one-sided console
    /// revoke as a failed sync. Any other failure keeps the last snapshot
    /// visible but marks the decision as possibly stale, with the hint
    /// pointing at the sync retry.
    private func applyFamilyStatusError(_ error: FamilyLabError, generation: Int) {
        guard generation == familyGeneration, sessionActive else { return }
        if case FamilyLabError.httpStatus(let status, _) = error, status == 401 {
            applyRevoked(generation: generation)
            return
        }
        if familyR9Decision != .none {
            familyR9StaleHint = true
        }
    }

    /// Create the monotonic anchor for one granted service from the
    /// last snapshot, if it does not exist yet. Pure local work; never a
    /// request.
    private func ensureFamilyR9Anchor(for service: String) {
        guard familyR9Anchors[service] == nil,
              let snapshot = familyStatusSnapshot,
              let expiresAt = snapshot.exceptions.first(where: {
                  $0.service == service && $0.expiresAt > snapshot.serverNow
              })?.expiresAt else { return }
        familyR9Anchors[service] = (
            expiresAt.timeIntervalSince(snapshot.serverNow),
            ProcessInfo.processInfo.systemUptime
        )
    }

    /// Remaining seconds of one service's grant right now, derived from
    /// its anchor: `expiresAt minus server now, minus monotonic elapsed`.
    private func familyR9CountdownRemaining(for service: String) -> TimeInterval? {
        guard let anchor = familyR9Anchors[service] else { return nil }
        return anchor.remaining - (ProcessInfo.processInfo.systemUptime - anchor.uptime)
    }

    /// Recompute the live countdown from the monotonic anchor. When it
    /// reaches zero the decision falls back to Ended with a stale + sync
    /// hint; the local display never implies the policy itself changed.
    private func refreshFamilyR9Countdown() {
        guard familyR9Decision == .granted else {
            familyR9RemainingSeconds = nil
            return
        }
        ensureFamilyR9Anchor(for: selectedService)
        guard let remaining = familyR9CountdownRemaining(for: selectedService),
              remaining > 0 else {
            familyR9ExpiredServices.insert(selectedService)
            familyR9RemainingSeconds = nil
            familyR9StaleHint = true
            return
        }
        familyR9RemainingSeconds = Int(remaining)
    }

    /// The local 1-second foreground countdown timer. It only redraws
    /// text - it never touches the network - and it runs exactly while the
    /// selected service shows a live grant and the scene is active; it
    /// stops on background, expiry, unpair, revoke and reset.
    private func updateFamilyR9Timer() {
        let shouldRun = familyR9Decision == .granted
            && familySceneActive
            && familyState != .unpaired
        if shouldRun {
            guard familyR9Timer == nil else { return }
            let timer = Timer(timeInterval: 1.0, repeats: true) { [weak self] _ in
                Task { @MainActor in
                    self?.refreshFamilyR9Countdown()
                    self?.updateFamilyR9Timer()
                }
            }
            timer.tolerance = 0.25
            familyR9Timer = timer
            RunLoop.main.add(timer, forMode: .common)
        } else {
            familyR9Timer?.invalidate()
            familyR9Timer = nil
        }
    }

    /// The selected service changed; re-evaluate the countdown for the
    /// new selection without any network activity.
    func handleFamilySelectionChange() {
        refreshFamilyR9Countdown()
        updateFamilyR9Timer()
    }

    /// Drop every volatile decision state. Every pairing withdrawal
    /// (unpair, revoke, reset) calls this: the countdown timer stops with
    /// the pairing it belonged to.
    private func resetFamilyR9State() {
        familyR9Timer?.invalidate()
        familyR9Timer = nil
        familyStatusSnapshot = nil
        familyRequestPendingService = nil
        familyR9RemainingSeconds = nil
        familyR9StaleHint = false
        familyR9Anchors.removeAll()
        familyR9ExpiredServices.removeAll()
    }

    /// Revoked path: drop the credential, restore the bundled policy and
    /// show the exact text "Pairing revoked"; the state returns to
    /// unpaired so a new code can pair again.
    private func applyRevoked(generation: Int) {
        guard generation == familyGeneration else { return }
        familyToken = nil
        familyState = .unpaired
        familyStatusOverride = L10n.text("family.status.revoked")
        familyStatusDetail = L10n.text("family.revoked.detail")
        familyBusy = false
        familyCodeInput = ""
        stopFamilyAutoSync()
        familyLastSyncAt = nil
        familyRequestStatus = ""
        resetFamilyR9State()
        loadPolicy()
    }

    /// Drops every volatile pairing credential and restores the bundled
    /// policy. Synchronous and instant: never touches the network. Bumping
    /// the generation discards any in-flight lab response.
    private func clearFamilyPairing() {
        familyGeneration += 1
        familyToken = nil
        familyState = .unpaired
        familyStatusOverride = nil
        familyStatusDetail = ""
        familyConsentNotice = ""
        familyBusy = false
        familyCodeInput = ""
        stopFamilyAutoSync()
        familyLastSyncAt = nil
        familyRequestStatus = ""
        resetFamilyR9State()
        loadPolicy()
    }
}

/// 24-hour clock labels, kept free of locale-sensitive formatting.
enum LabClock {
    static func label(_ hour: Int) -> String {
        hour < 10 ? "0\(hour):00" : "\(hour):00"
    }
}

/// Locale-independent stamps for the `family.lastSync` line: HH:mm:ss in the
/// device's current time zone with a fixed POSIX layout, so the text never
/// depends on the user's locale settings.
enum FamilyLabClock {
    private static let stampFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = .current
        formatter.dateFormat = "HH:mm:ss"
        return formatter
    }()

    static func stamp(_ date: Date) -> String {
        stampFormatter.string(from: date)
    }
}

/// Strict parsing of the lab server's fixed UTC timestamp format
/// (`yyyy-MM-dd'T'HH:mm:ss.SSSZ`, e.g. 2026-12-16T09:19:49.123Z). The
/// formatters are pinned to the POSIX locale and the UTC time zone and are
/// not lenient, so a device locale or time zone can never shift the
/// reading; a seconds-precision variant is accepted as a fallback only.
/// Returns nil for anything else; the caller treats nil as malformed.
enum FamilyStatusTime {
    private static let millisecondFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'"
        formatter.isLenient = false
        return formatter
    }()

    private static let secondFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss'Z'"
        formatter.isLenient = false
        return formatter
    }()

    static func parse(_ text: String) -> Date? {
        millisecondFormatter.date(from: text) ?? secondFormatter.date(from: text)
    }
}

/// Fixed auto-sync timing: one manual-equivalent refresh every 5 seconds
/// while the opt-in is on, the scene is active and the device is paired.
enum FamilyAutoSyncTiming {
    static let intervalNanoseconds: UInt64 = 5_000_000_000
}

/// Fixed request length: every deliberate request asks for exactly
/// 15 minutes. The UI never offers or accepts another length.
enum FamilyRequestTiming {
    static let minutes: Int = 15
}

// MARK: - Family Console lab transport

/// The lab device API exists only on this fixed loopback endpoint. No other
/// host, port or URL can ever be built from this file, and responses are
/// checked again against it before they are used.
private enum FamilyLabEndpoint {
    static let baseURLString = "http://127.0.0.1:18744"
    static let expectedHost = "127.0.0.1"
    static let expectedPort = 18744
    static let pairPath = "/v1/pair"
    static let syncPath = "/v1/sync"
    static let ackPath = "/v1/ack"
    static let unpairPath = "/v1/unpair"
    static let requestPath = "/v1/request"
    static let statusPath = "/v1/status"
    static let timeoutSeconds: TimeInterval = 8
    static let maxRequestBytes = 4096
    static let maxResponseBytes = 65536
    static let maxErrorReasonLength = 200
}

/// Failures from the lab transport. Every case carries a short English
/// reason that is safe to display; a reason never contains a token or a
/// code, and nothing here is ever logged.
enum FamilyLabError: Error, CustomStringConvertible {
    case transport(String)
    case httpStatus(status: Int, reason: String?)
    case malformed(String)

    var description: String {
        switch self {
        case .transport(let reason):
            return reason
        case .httpStatus(_, let reason):
            if let reason = reason, !reason.isEmpty {
                return reason
            }
            return "The lab server rejected the request."
        case .malformed(let reason):
            return reason
        }
    }
}

/// One-shot lab HTTP client for the Family Console.
///
/// Guarantees, all enforced here and nowhere configurable:
/// - ephemeral URLSession: no cache, no cookies, nothing written to disk;
/// - the fixed loopback endpoint http://127.0.0.1:18744 only;
/// - every redirect is rejected, and non-200 responses are errors;
/// - 8-second request and resource timeouts, no automatic retries;
/// - bounded request and response payloads;
/// - no token or code ever appears in URLs, logs (there are none) or status.
final class FamilyLabTransport {

    /// Session-level traffic guard: rejects every redirect and caps response
    /// size. The byte counter is lock-protected so it stays correct whatever
    /// queue the session delivers delegate callbacks on.
    private final class TrafficGuard: NSObject, URLSessionDataDelegate {
        private let lock = NSLock()
        private var bytesByTask: [Int: Int] = [:]

        func urlSession(
            _ session: URLSession,
            task: URLSessionTask,
            willPerformHTTPRedirection response: HTTPURLResponse,
            newRequest request: URLRequest,
            completionHandler: @escaping (URLRequest?) -> Void
        ) {
            completionHandler(nil)
        }

        func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
            lock.lock()
            let total = (bytesByTask[dataTask.taskIdentifier] ?? 0) + data.count
            bytesByTask[dataTask.taskIdentifier] = total
            lock.unlock()
            if total > FamilyLabEndpoint.maxResponseBytes {
                dataTask.cancel()
            }
        }

        func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
            lock.lock()
            bytesByTask[task.taskIdentifier] = nil
            lock.unlock()
        }
    }

    /// Result of a successful /v1/pair call. The policy holds the ORIGINAL
    /// raw policy bytes, extracted verbatim from the response envelope after
    /// strict envelope+policy validation (FamilyPolicy.validatedEnvelopePolicy),
    /// so duplicate keys and strict types are judged on the server's actual
    /// bytes, never on a normalized or re-serialized copy.
    struct PairResult {
        let token: String
        let label: String
        let policy: Data
    }

    private let session: URLSession
    private let trafficGuard = TrafficGuard()

    init() {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.urlCache = nil
        configuration.timeoutIntervalForRequest = FamilyLabEndpoint.timeoutSeconds
        configuration.timeoutIntervalForResource = FamilyLabEndpoint.timeoutSeconds
        configuration.httpShouldSetCookies = false
        configuration.httpCookieStorage = nil
        configuration.httpAdditionalHeaders = nil
        configuration.waitsForConnectivity = false
        session = URLSession(configuration: configuration, delegate: trafficGuard, delegateQueue: nil)
    }

    // MARK: Endpoints

    func pair(code: String) async throws -> PairResult {
        let body = ["code": code, "platform": "ios"]
        let (data, http) = try await send(path: FamilyLabEndpoint.pairPath, body: body, token: nil)
        guard http.statusCode == 200 else {
            throw FamilyLabError.httpStatus(status: http.statusCode, reason: serverReason(in: data))
        }
        // Strict validation first, on the raw envelope bytes: the policy
        // slice is taken verbatim and parsed with the full fixture pipeline
        // (duplicate keys, strict types and all). A malformed envelope or
        // policy throws here, so it can never mark the device synced.
        let policyBytes = try FamilyPolicy.validatedEnvelopePolicy(data)
        // The normalized object is used for the token and label only, after
        // the strict validation above has passed.
        let object = try jsonObject(in: data)
        guard let token = object["token"] as? String, !token.isEmpty else {
            throw FamilyLabError.malformed("The pairing response is missing a token.")
        }
        guard let label = object["label"] as? String, !label.isEmpty else {
            throw FamilyLabError.malformed("The pairing response is missing a label.")
        }
        return PairResult(token: token, label: label, policy: policyBytes)
    }

    func sync(token: String) async throws -> Data {
        let (data, http) = try await send(path: FamilyLabEndpoint.syncPath, body: [:], token: token)
        guard http.statusCode == 200 else {
            throw FamilyLabError.httpStatus(status: http.statusCode, reason: serverReason(in: data))
        }
        // Raw envelope bytes in, original policy bytes out, strictly parsed.
        return try FamilyPolicy.validatedEnvelopePolicy(data)
    }

    func ack(token: String, revision: Int) async throws {
        let (data, http) = try await send(path: FamilyLabEndpoint.ackPath, body: ["revision": revision], token: token)
        guard http.statusCode == 200 else {
            throw FamilyLabError.httpStatus(status: http.statusCode, reason: serverReason(in: data))
        }
        let object = try jsonObject(in: data)
        guard strictJSONBoolean(object["ok"]) == true else {
            throw FamilyLabError.malformed("The acknowledgement response is missing ok:true.")
        }
    }

    func unpair(token: String) async throws {
        let (data, http) = try await send(path: FamilyLabEndpoint.unpairPath, body: [:], token: token)
        guard http.statusCode == 200 else {
            throw FamilyLabError.httpStatus(status: http.statusCode, reason: serverReason(in: data))
        }
        let object = try jsonObject(in: data)
        guard strictJSONBoolean(object["ok"]) == true else {
            throw FamilyLabError.malformed("The unpair response is missing ok:true.")
        }
    }

    /// One deliberate paired service request. The bearer token binds
    /// the request to the device label; no device-supplied label is ever
    /// sent. Minutes is the fixed lab length (15). Only the exact success
    /// shape {"ok":true,"status":"pending"} passes: a 200 with anything
    /// else is malformed, and non-200 codes (401 revoked pairing, 409
    /// duplicate pending request, ...) throw with the server reason.
    func request(token: String, service: String, minutes: Int) async throws {
        let body: [String: Any] = ["service": service, "minutes": minutes]
        let (data, http) = try await send(path: FamilyLabEndpoint.requestPath, body: body, token: token)
        guard http.statusCode == 200 else {
            throw FamilyLabError.httpStatus(status: http.statusCode, reason: serverReason(in: data))
        }
        let object = try jsonObject(in: data)
        guard strictJSONBoolean(object["ok"]) == true else {
            throw FamilyLabError.malformed("The request response is missing ok:true.")
        }
        guard let status = object["status"] as? String, status == "pending" else {
            throw FamilyLabError.malformed("The request response is missing status pending.")
        }
    }

    /// One status fetch for the current pairing: POST /v1/status with
    /// an empty object body and the bearer token. The reply carries only
    /// this pairing's requests and exceptions plus the server's own UTC
    /// clock reading that anchors the countdown. Only the exact documented
    /// shape passes strict parsing; anything else throws malformed.
    func status(token: String) async throws -> FamilyStatusSnapshot {
        let (data, http) = try await send(path: FamilyLabEndpoint.statusPath, body: [:], token: token)
        guard http.statusCode == 200 else {
            throw FamilyLabError.httpStatus(status: http.statusCode, reason: serverReason(in: data))
        }
        return try FamilyStatusSnapshot.parse(data)
    }

    // MARK: Plumbing

    private func send(path: String, body: [String: Any], token: String?) async throws -> (Data, HTTPURLResponse) {
        let request = try makeRequest(path: path, body: body, token: token)
        return try await perform(request)
    }

    private func makeRequest(path: String, body: [String: Any], token: String?) throws -> URLRequest {
        guard let url = URL(string: FamilyLabEndpoint.baseURLString + path) else {
            throw FamilyLabError.transport("The lab endpoint URL is invalid.")
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = FamilyLabEndpoint.timeoutSeconds
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let token = token {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        let bodyData = try JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])
        guard bodyData.count <= FamilyLabEndpoint.maxRequestBytes else {
            throw FamilyLabError.transport("The lab request payload is too large.")
        }
        request.httpBody = bodyData
        return request
    }

    private func perform(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError {
            throw FamilyLabError.transport(describe(error))
        } catch {
            throw FamilyLabError.transport("The lab request could not be completed.")
        }
        guard let http = response as? HTTPURLResponse else {
            throw FamilyLabError.transport("The lab response was not HTTP.")
        }
        // Fixed endpoint only: even a redirected or proxied answer is refused.
        guard let responseURL = http.url,
              responseURL.scheme == "http",
              responseURL.host == FamilyLabEndpoint.expectedHost,
              responseURL.port == FamilyLabEndpoint.expectedPort else {
            throw FamilyLabError.transport("The lab answer came from an unexpected endpoint.")
        }
        guard data.count <= FamilyLabEndpoint.maxResponseBytes else {
            throw FamilyLabError.transport("The lab response was too large.")
        }
        return (data, http)
    }

    private func jsonObject(in data: Data) throws -> [String: Any] {
        let parsed: Any
        do {
            parsed = try JSONSerialization.jsonObject(with: data, options: [])
        } catch {
            throw FamilyLabError.malformed("The lab server returned invalid JSON.")
        }
        guard let object = parsed as? [String: Any] else {
            throw FamilyLabError.malformed("The lab response must be a JSON object.")
        }
        return object
    }

    /// Reads the optional {"error":"short English reason"} field of a 4xx
    /// body. Bounded and never contains credentials.
    private func serverReason(in data: Data) -> String? {
        guard let object = try? jsonObject(in: data),
              let reason = object["error"] as? String else {
            return nil
        }
        let trimmed = reason.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        return String(trimmed.prefix(FamilyLabEndpoint.maxErrorReasonLength))
    }

    /// Strict JSON boolean: only a real JSON true/false passes; 1, 0, "true"
    /// and null are all rejected (mirrors FamilyPolicy's strict typing).
    private func strictJSONBoolean(_ raw: Any?) -> Bool? {
        guard let number = raw as? NSNumber else { return nil }
        guard CFGetTypeID(number) == CFBooleanGetTypeID() else { return nil }
        return number.boolValue
    }

    /// Short English transport descriptions, safe to display.
    private func describe(_ error: URLError) -> String {
        switch error.code {
        case .timedOut:
            return "The lab server timed out (8 seconds)."
        case .cancelled:
            return "The lab request was cancelled."
        case .appTransportSecurityRequiresSecureConnection:
            return "The lab request was blocked by the App Transport Security policy."
        case .cannotFindHost, .cannotConnectToHost, .networkConnectionLost, .notConnectedToInternet:
            return "The lab server is not reachable."
        default:
            return "The lab request failed."
        }
    }
}

// MARK: - Root

struct LabRootView: View {
    @StateObject private var session = LabSession()
    @State private var showTransparency = false
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        NavigationStack {
            Group {
                if session.sessionActive {
                    LabHomeView(showTransparency: $showTransparency)
                } else {
                    ConsentView(showTransparency: $showTransparency)
                }
            }
            .environmentObject(session)
            .onAppear {
                // Load the bundled fixture once. A later re-appearance
                // must never clobber a policy validated from the lab
                // server while the pairing is still active.
                if session.policy == nil {
                    session.loadPolicy()
                }
                // Seed the auto-sync schedule with the current scene
                // state; it only runs while the opt-in is also on.
                session.setFamilySceneActive(scenePhase == .active)
            }
        }
        .onChange(of: scenePhase) { phase in
            // the auto-sync schedule runs only while the scene is
            // active. Leaving the foreground cancels the scheduled work;
            // returning to the foreground resumes it when still opted in.
            session.setFamilySceneActive(phase == .active)
        }
        .sheet(isPresented: $showTransparency) {
            TransparencyView()
        }
    }
}

// MARK: - Shared pieces

struct LabBadgeView: View {
    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: "flask.fill")
                .accessibilityHidden(true)
            Text(L10n.text("badge.lab"))
                .fixedSize(horizontal: false, vertical: true)
            Text("-")
            Text(L10n.text("badge.synthetic"))
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .font(.footnote.weight(.semibold))
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(Capsule().fill(Color.orange.opacity(0.12)))
        .overlay(Capsule().strokeBorder(Color.orange.opacity(0.35), lineWidth: 1))
    }
}

struct LabCard<Content: View>: View {
    let titleKey: String
    let systemImage: String
    private let content: Content

    init(titleKey: String, systemImage: String, @ViewBuilder content: () -> Content) {
        self.titleKey = titleKey
        self.systemImage = systemImage
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label(L10n.text(titleKey), systemImage: systemImage)
                .font(.headline)
                .fixedSize(horizontal: false, vertical: true)
            content
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Color(.secondarySystemGroupedBackground))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .strokeBorder(Color(.separator).opacity(0.6), lineWidth: 0.5)
        )
    }
}

// MARK: - Consent

struct ConsentView: View {
    @EnvironmentObject private var session: LabSession
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Binding var showTransparency: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                header
                whatThisIsCard
                childConsentCard
                if !session.familyConsentNotice.isEmpty {
                    consentNoticeCard
                }
                startButton
            }
            .padding(20)
            .frame(maxWidth: 640)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle(L10n.text("app.name"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            if dynamicTypeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 8) {
                    headerIcon
                    headerTitle
                }
            } else {
                HStack(spacing: 12) {
                    headerIcon
                    headerTitle
                }
            }
            LabBadgeView()
        }
    }

    private var headerIcon: some View {
        Image(systemName: "shield.lefthalf.filled")
            .font(.largeTitle.weight(.semibold))
            .foregroundStyle(.tint)
            .accessibilityHidden(true)
    }

    private var headerTitle: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(L10n.text("app.name"))
                .font(.largeTitle.bold())
                .fixedSize(horizontal: false, vertical: true)
            Text(L10n.text("app.tagline"))
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var whatThisIsCard: some View {
        LabCard(titleKey: "consent.what.title", systemImage: "info.circle") {
            VStack(alignment: .leading, spacing: 10) {
                bullet("consent.point.offline")
                bullet("consent.point.bundled")
                bullet("consent.point.noNetwork")
                bullet("consent.point.noBlocking")
                bullet("consent.point.noData")
            }
        }
    }

    private var childConsentCard: some View {
        LabCard(titleKey: "consent.child.title", systemImage: "person.crop.circle.badge.checkmark") {
            VStack(alignment: .leading, spacing: 12) {
                Text(L10n.text("consent.child.body"))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Toggle(isOn: $session.consentAcknowledged) {
                    Text(L10n.text("consent.checkbox"))
                        .font(.callout)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .tint(.green)
                if !session.consentAcknowledged {
                    Text(L10n.text("consent.checkbox.hint"))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    /// The console-revoke caveat after an offline Reset: visible right here
    /// on the consent screen, not hidden behind the home session.
    private var consentNoticeCard: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.orange)
                .padding(.top, 2)
                .accessibilityHidden(true)
            Text(session.familyConsentNotice)
                .font(.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(Color.orange.opacity(0.12))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .strokeBorder(Color.orange.opacity(0.35), lineWidth: 1)
        )
    }

    private var startButton: some View {
        VStack(spacing: 10) {
            Button {
                session.enterLab()
            } label: {
                Label(L10n.text("consent.enter"), systemImage: "play.fill")
                    .font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent)
            .disabled(!session.consentAcknowledged)
            Button {
                showTransparency = true
            } label: {
                Text(L10n.text("consent.transparency"))
                    .font(.footnote)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func bullet(_ key: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "circle.fill")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .padding(.top, 3)
                .accessibilityHidden(true)
            Text(L10n.text(key))
                .font(.callout)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
    }
}

// MARK: - Home

struct LabHomeView: View {
    @EnvironmentObject private var session: LabSession
    @Environment(\.horizontalSizeClass) private var horizontalSizeClass
    @Binding var showTransparency: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                LabBadgeView()
                if let issue = session.policyIssue {
                    PolicyErrorCard(issue: issue)
                }
                if let policy = session.policy {
                    PolicySummaryCard(policy: policy)
                    FamilyConsoleCard()
                    labColumns
                }
                footerNote
            }
            .padding(16)
            .frame(maxWidth: 980, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle(L10n.text("app.name"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .navigationBarTrailing) {
                Button {
                    showTransparency = true
                } label: {
                    Image(systemName: "info.circle")
                }
                .accessibilityLabel(L10n.text("transparency.title"))
            }
            ToolbarItem(placement: .navigationBarTrailing) {
                Button(role: .destructive) {
                    session.reset()
                } label: {
                    Label(L10n.text("home.reset"), systemImage: "arrow.counterclockwise")
                }
                .accessibilityLabel(L10n.text("home.reset"))
            }
        }
    }

    @ViewBuilder
    private var labColumns: some View {
        if horizontalSizeClass == .regular {
            HStack(alignment: .top, spacing: 16) {
                SampleInputsCard()
                    .frame(maxWidth: .infinity)
                ResultCard()
                    .frame(maxWidth: .infinity)
            }
        } else {
            VStack(spacing: 16) {
                SampleInputsCard()
                ResultCard()
            }
        }
    }

    private var footerNote: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "lock.shield")
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            Text(L10n.text("home.footer"))
                .font(.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
    }
}

struct PolicyErrorCard: View {
    @EnvironmentObject private var session: LabSession
    let issue: PolicyLoadState

    var body: some View {
        LabCard(titleKey: "policy.error.title", systemImage: "exclamationmark.triangle.fill") {
            VStack(alignment: .leading, spacing: 10) {
                Text(L10n.text("policy.error.body"))
                    .font(.callout)
                    .fixedSize(horizontal: false, vertical: true)
                if case .failed(let message) = issue {
                    Text(message)
                        .font(.footnote.monospaced())
                        .foregroundStyle(.red)
                        .textSelection(.enabled)
                } else {
                    Text(L10n.text("policy.error.missing"))
                        .font(.footnote.monospaced())
                        .foregroundStyle(.red)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Button {
                    session.loadPolicy()
                } label: {
                    Label(L10n.text("policy.retry"), systemImage: "arrow.clockwise")
                }
                .buttonStyle(.bordered)
            }
        }
    }
}

struct PolicySummaryCard: View {
    @EnvironmentObject private var session: LabSession
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    let policy: FamilyPolicy

    var body: some View {
        LabCard(titleKey: session.policyCardTitleKey, systemImage: "doc.text.magnifyingglass") {
            VStack(alignment: .leading, spacing: 10) {
                summaryRow("policy.schema", FamilyPolicy.schemaIdentifier)
                summaryRow("policy.revision", "#\(policy.revision)")
                summaryRow("policy.bedtime.window", bedtimeWindowLabel)
                summaryRow(
                    "policy.bedtime.state",
                    policy.downtimeEnabled
                        ? L10n.text("policy.bedtime.on")
                        : L10n.text("policy.bedtime.off")
                )
                Divider()
                Text(L10n.text("policy.services"))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.secondary)
                ForEach(FamilyPolicy.serviceIDs, id: \.self) { service in
                    if dynamicTypeSize.isAccessibilitySize {
                        VStack(alignment: .leading, spacing: 4) {
                            serviceName(service)
                            ruleChip(policy.services[service] ?? "-")
                        }
                    } else {
                        HStack {
                            serviceName(service)
                            Spacer()
                            ruleChip(policy.services[service] ?? "-")
                        }
                    }
                }
            }
        }
    }

    private var bedtimeWindowLabel: String {
        "\(LabClock.label(policy.startHour)) - \(LabClock.label(policy.endHour))"
    }

    private func summaryRow(_ labelKey: String, _ value: String) -> some View {
        Group {
            if dynamicTypeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 2) {
                    summaryLabel(labelKey)
                    summaryValue(value)
                }
            } else {
                HStack(alignment: .firstTextBaseline) {
                    summaryLabel(labelKey)
                    Spacer(minLength: 8)
                    summaryValue(value)
                }
            }
        }
    }

    private func summaryLabel(_ labelKey: String) -> some View {
        Text(L10n.text(labelKey))
            .font(.callout)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func summaryValue(_ value: String) -> some View {
        Text(value)
            .font(.callout.weight(.medium))
            .fixedSize(horizontal: false, vertical: true)
    }

    private func serviceName(_ service: String) -> some View {
        Text(service)
            .font(.callout)
            .monospaced()
            .fixedSize(horizontal: false, vertical: true)
    }

    private func ruleChip(_ rule: String) -> some View {
        Text(L10n.text("policy.rule.\(rule)"))
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 10)
            .padding(.vertical, 4)
            .background(Capsule().fill(ruleTint(rule).opacity(0.15)))
            .foregroundStyle(ruleTint(rule))
    }

    private func ruleTint(_ rule: String) -> Color {
        switch rule {
        case "allow": return .green
        case "limit": return .orange
        case "block": return .red
        default: return .secondary
        }
    }
}

struct SampleInputsCard: View {
    @EnvironmentObject private var session: LabSession

    var body: some View {
        LabCard(titleKey: "inputs.title", systemImage: "slider.horizontal.3") {
            VStack(alignment: .leading, spacing: 16) {
                servicePicker
                kindPicker
                hourControl
                signalToggle
                if session.isHourInsideBedtime {
                    bedtimeHint
                }
            }
        }
    }

    private var servicePicker: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(L10n.text("inputs.service"))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(.secondary)
            Picker(L10n.text("inputs.service"), selection: $session.selectedService) {
                Text(L10n.text("inputs.service.choose")).tag("")
                ForEach(FamilyPolicy.serviceIDs, id: \.self) { service in
                    Text(service).tag(service)
                }
            }
            .pickerStyle(.menu)
            .labelsHidden()
        }
    }

    private var kindPicker: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(L10n.text("inputs.kind"))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(.secondary)
            Picker(L10n.text("inputs.kind"), selection: $session.selectedKind) {
                Text(L10n.text("inputs.kind.choose")).tag("")
                ForEach(FamilyPolicy.contentKinds, id: \.self) { kind in
                    Text(L10n.text("kind.\(kind)")).tag(kind)
                }
            }
            .pickerStyle(.menu)
            .labelsHidden()
        }
    }

    private var hourControl: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(L10n.text("inputs.hour"))
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 8)
                Text(LabClock.label(session.selectedHour))
                    .font(.subheadline.weight(.semibold))
                    .monospacedDigit()
            }
            Slider(
                value: Binding(
                    get: { Double(session.selectedHour) },
                    set: { session.selectedHour = Int($0.rounded()) }
                ),
                in: 0...23,
                step: 1
            )
            .accessibilityLabel(L10n.text("inputs.hour"))
            .accessibilityValue(LabClock.label(session.selectedHour))
        }
    }

    private var signalToggle: some View {
        Toggle(isOn: $session.mockSignal) {
            VStack(alignment: .leading, spacing: 2) {
                Text(L10n.text("inputs.signal"))
                    .font(.subheadline.weight(.medium))
                    .fixedSize(horizontal: false, vertical: true)
                Text(L10n.text("inputs.signal.caption"))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .tint(.purple)
    }

    private var bedtimeHint: some View {
        HStack(spacing: 8) {
            Image(systemName: "moon.fill")
                .accessibilityHidden(true)
            Text(L10n.text("inputs.bedtime.hint"))
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .font(.footnote)
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 10).fill(Color.indigo.opacity(0.12)))
    }
}

struct ResultCard: View {
    @EnvironmentObject private var session: LabSession
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    var body: some View {
        LabCard(titleKey: "result.title", systemImage: "sparkles") {
            if let outcome = session.currentOutcome {
                resultBody(
                    outcome,
                    presentation: OutcomePresentation.forOutcome(outcome)
                )
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    Label(L10n.text("result.placeholder"), systemImage: "hand.tap")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    Text(L10n.text("result.placeholder.detail"))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func resultBody(_ outcome: String, presentation: OutcomePresentation) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            if dynamicTypeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 8) {
                    outcomeIcon(presentation)
                    outcomeHeading(outcome, presentation: presentation)
                }
            } else {
                HStack(alignment: .top, spacing: 12) {
                    outcomeIcon(presentation)
                    outcomeHeading(outcome, presentation: presentation)
                    Spacer(minLength: 0)
                }
            }
            Divider()
            Text(L10n.text(presentation.detailKey))
                .font(.callout)
                .fixedSize(horizontal: false, vertical: true)
            nextStep(presentation)
            Divider()
            VStack(alignment: .leading, spacing: 4) {
                Text(L10n.text("result.used"))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.secondary)
                Text(session.sampleSummary)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func outcomeIcon(_ presentation: OutcomePresentation) -> some View {
        Image(systemName: presentation.symbol)
            .font(.largeTitle)
            .foregroundStyle(presentation.tint)
            .accessibilityHidden(true)
    }

    private func outcomeHeading(_ outcome: String, presentation: OutcomePresentation) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            // Keep the plain outcome title as its own readable Text so the
            // existing English XCTest labels ("Allowed", "Limited", ...) and
            // VoiceOver order stay intact.
            Text(L10n.text(presentation.titleKey))
                .font(.title2.bold())
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text("\(L10n.text("result.engine")): \(outcome)")
                .font(.footnote.monospaced())
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func nextStep(_ presentation: OutcomePresentation) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(L10n.text("result.next.title"))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.secondary)
            Label {
                Text(L10n.text(presentation.nextKey))
                    .font(.callout.weight(.medium))
                    .fixedSize(horizontal: false, vertical: true)
            } icon: {
                Image(systemName: "arrow.right.circle.fill")
                    .foregroundStyle(presentation.tint)
                    .accessibilityHidden(true)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(presentation.tint.opacity(0.10))
        )
        .accessibilityElement(children: .combine)
    }
}

// MARK: - Family Console

/// The optional Family Console section. Only rendered inside the opted-in
/// lab preview. Every control carries the stable identifier the UI tests
/// require; the status never shows a token or a code.
struct FamilyConsoleCard: View {
    @EnvironmentObject private var session: LabSession
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @FocusState private var codeFieldFocused: Bool

    var body: some View {
        LabCard(titleKey: "family.console.title", systemImage: "personalhotspot") {
            VStack(alignment: .leading, spacing: 12) {
                Text(L10n.text("family.console.caption"))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                codeRow
                statusRow
                if session.familyState != .unpaired {
                    // Paired controls: available only once paired and gone again
                    // on unpair, revoke and reset.
                    autoSyncRow
                    lastSyncRow
                    // The deliberate 15-minute request, same rule: it
                    // appears only while paired and is cleared on unpair,
                    // revoke and reset.
                    requestRow
                    // Compact console decision for the selected service,
                    // same rule: visible only while paired.
                    r9StatusRow
                }
                actionRow
            }
        }
    }

    /// Six-digit numeric input; digits only, capped at six characters. The
    /// custom binding keeps out-of-schema keystrokes out of the session.
    /// SecureField masks the code so it never shows in clear on screen, in
    /// a screenshot or over a shoulder. No text content type is set on
    /// purpose: the lab never requests system autofill, password or
    /// one-time-code suggestions, and the numeric pad keeps it that way.
    /// Done dismisses the keyboard, so pairing is completed with the Pair
    /// button in the UI.
    private var codeField: some View {
        SecureField(
            L10n.text("family.code.placeholder"),
            text: Binding(
                get: { session.familyCodeInput },
                set: { session.familyCodeInput = String(
                    $0.filter { character in "0123456789".contains(character) }.prefix(6)
                )}
            )
        )
        .focused($codeFieldFocused)
        .keyboardType(.numberPad)
        .textInputAutocapitalization(.never)
        .autocorrectionDisabled(true)
        .submitLabel(.done)
        .onSubmit { codeFieldFocused = false }
        .accessibilityIdentifier("family.code")
        .disabled(session.familyState != .unpaired || session.familyBusy)
    }

    private var codeRow: some View {
        Group {
            if dynamicTypeSize.isAccessibilitySize {
                VStack(spacing: 10) {
                    codeField
                        .frame(maxWidth: .infinity)
                    pairButton
                }
            } else {
                HStack(spacing: 10) {
                    codeField
                        .frame(maxWidth: .infinity)
                    pairButton
                }
            }
        }
    }

    private var pairButton: some View {
        Button {
            session.pairFamily()
        } label: {
            Text(L10n.text("family.pair"))
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity)
        }
        .buttonStyle(.borderedProminent)
        .accessibilityIdentifier("family.pair")
        .disabled(!session.canPairFamily)
    }

    private var statusRow: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(session.familyStatusText)
                .font(.callout.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("family.status")
            if !session.familyStatusDetail.isEmpty {
                Text(session.familyStatusDetail)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    /// Opt-in auto-sync switch (`family.auto`). OFF by default; the
    /// session owns the 5-second schedule and cancels it on scene change,
    /// unpair, revoke and reset, and never arms it while unpaired.
    private var autoSyncRow: some View {
        Toggle(isOn: Binding(
            get: { session.familyAutoSyncEnabled },
            set: { session.setFamilyAutoSync(enabled: $0) }
        )) {
            VStack(alignment: .leading, spacing: 2) {
                Text(L10n.text("family.auto"))
                    .font(.subheadline.weight(.medium))
                    .fixedSize(horizontal: false, vertical: true)
                Text(L10n.text("family.auto.caption"))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityIdentifier("family.auto")
    }

    /// The last successful acknowledgement time. Kept visible even while
    /// errors are shown; the session clears it on local unpair, revoke and
    /// reset.
    private var lastSyncRow: some View {
        Text(session.familyLastSyncText)
            .font(.footnote)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("family.lastSync")
    }

    /// Deliberate request row. The button asks the lab console for the
    /// fixed 15-minute allowance for the service selected in the sample
    /// inputs; it is enabled only while paired, idle and with a service
    /// chosen, and it never fires from any automatic path. The
    /// family.requestStatus line carries the idle hint, then the outcome
    /// (always starting with `Request sent` on success: a historical
    /// receipt naming the requested service, plus the console-decision and
    /// sync explanation).
    private var requestRow: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button {
                session.requestFamilyAccess()
            } label: {
                Text(L10n.text("family.request.title"))
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("family.request")
            .disabled(!session.canRequestFamily)
            Text(session.familyRequestStatusText)
                .font(.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("family.requestStatus")
        }
    }

    /// The compact console decision for the selected service, visible
    /// only while paired: one line for the decision (family.decision), one
    /// line for the live countdown (family.remaining, `Remaining mm:ss`),
    /// and a stale + sync hint when the decision may be outdated. The
    /// countdown is local only; nothing here fetches by itself, and the
    /// lines re-derive from the current selection whenever it changes.
    private var r9StatusRow: some View {
        VStack(alignment: .leading, spacing: 4) {
            if session.familyR9Decision != .none {
                Text(session.familyR9DecisionText)
                    .font(.footnote.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("family.decision")
            }
            if session.familyR9Decision == .granted,
               let remainingText = session.familyR9RemainingText {
                Text(remainingText)
                    .font(.footnote.monospacedDigit())
                    .foregroundStyle(.green)
                    .accessibilityIdentifier("family.remaining")
            }
            if session.familyR9StaleHint && session.familyR9Decision != .none {
                Text(L9.text("family.status.stale.hint"))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .onChange(of: session.selectedService) { _ in
            session.handleFamilySelectionChange()
        }
    }

    private var actionRow: some View {
        Group {
            if dynamicTypeSize.isAccessibilitySize {
                VStack(spacing: 10) {
                    syncButton
                    unpairButton
                }
            } else {
                HStack(spacing: 10) {
                    syncButton
                    unpairButton
                }
            }
        }
    }

    private var syncButton: some View {
        Button {
            session.syncFamilyNow()
        } label: {
            Text(L10n.text("family.sync"))
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity)
        }
        .buttonStyle(.bordered)
        .accessibilityIdentifier("family.sync")
        .disabled(!session.canSyncFamily)
    }

    private var unpairButton: some View {
        Button {
            session.unpairFamily()
        } label: {
            Text(L10n.text("family.unpair"))
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity)
        }
        .buttonStyle(.bordered)
        .tint(.red)
        .accessibilityIdentifier("family.unpair")
        .disabled(!session.canUnpairFamily)
    }
}

// MARK: - Transparency

struct TransparencyView: View {
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Text(L10n.text("transparency.intro"))
                        .font(.callout)
                        .fixedSize(horizontal: false, vertical: true)
                    transparencySection(
                        titleKey: "transparency.real.title",
                        systemImage: "checkmark.seal.fill",
                        tint: .green,
                        keys: [
                            "transparency.real.1",
                            "transparency.real.2",
                            "transparency.real.3",
                            "transparency.real.4",
                            "transparency.real.5",
                            "transparency.real.6"
                        ]
                    )
                    transparencySection(
                        titleKey: "transparency.sim.title",
                        systemImage: "theatermasks.fill",
                        tint: .orange,
                        keys: [
                            "transparency.sim.1",
                            "transparency.sim.2",
                            "transparency.sim.3",
                            "transparency.sim.4"
                        ]
                    )
                    Text(L10n.text("transparency.not.managed"))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(20)
                .frame(maxWidth: 640)
                .frame(maxWidth: .infinity)
            }
            .navigationTitle(L10n.text("transparency.title"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(L10n.text("transparency.close")) {
                        dismiss()
                    }
                }
            }
        }
    }

    private func transparencySection(
        titleKey: String,
        systemImage: String,
        tint: Color,
        keys: [String]
    ) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Label(L10n.text(titleKey), systemImage: systemImage)
                .font(.headline)
                .foregroundStyle(tint)
            ForEach(keys, id: \.self) { key in
                HStack(alignment: .top, spacing: 10) {
                    Image(systemName: "circle.fill")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .padding(.top, 3)
                        .accessibilityHidden(true)
                    Text(L10n.text(key))
                        .font(.callout)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                }
            }
        }
    }
}
