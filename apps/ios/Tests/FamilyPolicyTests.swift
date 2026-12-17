import CoreFoundation
import Foundation
import XCTest
@testable import KidFirewallLab

final class FamilyPolicyTests: XCTestCase {

    private struct PolicyCase: Decodable {
        let service: String
        let kind: String
        let signal: Bool
        let hour: Int
        let expected: String

        private enum CodingKeys: String, CodingKey, CaseIterable {
            case service
            case kind
            case signal
            case hour
            case expected
        }

        init(from decoder: Decoder) throws {
            let container = try decoder.container(keyedBy: CodingKeys.self)
            guard container.allKeys.count == CodingKeys.allCases.count else {
                throw DecodingError.dataCorrupted(
                    DecodingError.Context(
                        codingPath: decoder.codingPath,
                        debugDescription: "case must have exactly service, kind, signal, hour, expected"
                    )
                )
            }
            service = try container.decode(String.self, forKey: .service)
            kind = try container.decode(String.self, forKey: .kind)
            signal = try container.decode(Bool.self, forKey: .signal)
            hour = try container.decode(Int.self, forKey: .hour)
            expected = try container.decode(String.self, forKey: .expected)
        }
    }

    private struct CaseKey: Hashable {
        let service: String
        let kind: String
        let signal: Bool
        let hour: Int
    }

    private let serviceIDs = ["facebook", "instagram", "youtube", "zalo", "tiktok"]
    private let kindIDs = ["short", "ordinary", "chat", "call"]
    private let outcomeIDs: Set<String> = ["allowed", "limited", "unavailable", "blocked", "paused"]

    // MARK: - Bundle loading

    private func fixtureData() throws -> Data {
        let url = try XCTUnwrap(
            Bundle.main.url(forResource: "family-policy", withExtension: "json"),
            "family-policy.json must be bundled in the app (Bundle.main)"
        )
        return try Data(contentsOf: url)
    }

    private func fixtureObject() throws -> [String: Any] {
        let data = try fixtureData()
        let object = try JSONSerialization.jsonObject(with: data, options: [])
        return try XCTUnwrap(object as? [String: Any], "family-policy.json must contain a JSON object")
    }

    private func serialize(_ object: Any) throws -> Data {
        return try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
    }

    private func mutatedFixtureData(_ mutation: (inout [String: Any]) -> Void) throws -> Data {
        var object = try fixtureObject()
        mutation(&object)
        return try serialize(object)
    }

    private func loadCases() throws -> [PolicyCase] {
        let bundle = Bundle(for: FamilyPolicyTests.self)
        let url = try XCTUnwrap(
            bundle.url(forResource: "cases", withExtension: "json"),
            "cases.json must be bundled in the XCTest bundle"
        )
        let data = try Data(contentsOf: url)
        return try JSONDecoder().decode([PolicyCase].self, from: data)
    }

    private func key(for testCase: PolicyCase) -> CaseKey {
        return CaseKey(
            service: testCase.service,
            kind: testCase.kind,
            signal: testCase.signal,
            hour: testCase.hour
        )
    }

    private func assertParseRejects(
        _ payload: Data,
        _ label: String,
        file: StaticString = #filePath,
        line: UInt = #line
    ) {
        XCTAssertThrowsError(try FamilyPolicy.parse(payload), label, file: file, line: line)
    }

    // MARK: - Schedule helpers used only to choose/oracle test samples

    private func schedule(start: Int, end: Int, hour: Int) -> Bool {
        if start < end {
            return hour >= start && hour < end
        }
        return hour >= start || hour < end
    }

    private func fixtureSchedule() throws -> (start: Int, end: Int, downtimeEnabled: Bool) {
        let object = try fixtureObject()
        let start = try XCTUnwrap(object["startHour"] as? Int, "fixture startHour")
        let end = try XCTUnwrap(object["endHour"] as? Int, "fixture endHour")
        let downtimeEnabled = try XCTUnwrap(object["downtimeEnabled"] as? Bool, "fixture downtimeEnabled")
        return (start, end, downtimeEnabled)
    }

    private func quietHour() throws -> Int {
        let scheduleInfo = try fixtureSchedule()
        if !scheduleInfo.downtimeEnabled {
            return 0
        }
        let hour = (0...23).first {
            !schedule(start: scheduleInfo.start, end: scheduleInfo.end, hour: $0)
        }
        return try XCTUnwrap(hour, "fixture schedule must leave at least one inactive hour")
    }

    // MARK: - Fixture parse and revision

    func testBundledFixtureParsesAndExposesRevision() throws {
        let data = try fixtureData()
        let policy = try FamilyPolicy.parse(data)
        let object = try fixtureObject()
        let expectedRevision = try XCTUnwrap(object["revision"] as? Int, "fixture revision")

        XCTAssertEqual(policy.revision, expectedRevision)
        XCTAssertGreaterThan(policy.revision, 0)

        let revisionedData = try mutatedFixtureData { object in
            object["revision"] = 7
        }
        let revisioned = try FamilyPolicy.parse(revisionedData)
        XCTAssertEqual(revisioned.revision, 7)
    }

    // MARK: - Supplied cases completeness and evaluation

    func testSuppliedCasesAreTheUniqueCompleteCartesianProduct() throws {
        let cases = try loadCases()
        let expectedCount = serviceIDs.count * kindIDs.count * 2 * 24
        XCTAssertEqual(cases.count, expectedCount, "cases.json must contain 960 cases")
        XCTAssertEqual(cases.count, 960, "cases.json must contain 960 cases")

        var seen = Set<CaseKey>()
        for testCase in cases {
            XCTAssertTrue(serviceIDs.contains(testCase.service), "unknown case service \(testCase.service)")
            XCTAssertTrue(kindIDs.contains(testCase.kind), "unknown case kind \(testCase.kind)")
            XCTAssertTrue((0...23).contains(testCase.hour), "case hour out of range \(testCase.hour)")
            XCTAssertTrue(outcomeIDs.contains(testCase.expected), "unknown expected outcome \(testCase.expected)")
            XCTAssertTrue(
                seen.insert(key(for: testCase)).inserted,
                "duplicate case \(testCase.service) \(testCase.kind) \(testCase.signal) \(testCase.hour)"
            )
        }

        var expectedKeys = Set<CaseKey>()
        for service in serviceIDs {
            for kind in kindIDs {
                for signal in [false, true] {
                    for hour in 0...23 {
                        expectedKeys.insert(CaseKey(service: service, kind: kind, signal: signal, hour: hour))
                    }
                }
            }
        }
        XCTAssertEqual(seen.count, expectedKeys.count)
        XCTAssertEqual(seen, expectedKeys)
    }

    func testAllSuppliedCasesMatchEvaluate() throws {
        let policy = try FamilyPolicy.parse(try fixtureData())
        let cases = try loadCases()

        for testCase in cases {
            let actual = try policy.evaluate(
                service: testCase.service,
                kind: testCase.kind,
                signal: testCase.signal,
                hour: testCase.hour
            )
            XCTAssertEqual(
                actual,
                testCase.expected,
                "case \(testCase.service) \(testCase.kind) signal=\(testCase.signal) hour=\(testCase.hour)"
            )
        }
    }

    // MARK: - Rule semantics from the bundled fixture

    func testFixtureRulesCoverAllowLimitAndPreserveOrdinaryAndCommunication() throws {
        let policy = try FamilyPolicy.parse(try fixtureData())
        let object = try fixtureObject()
        let services = try XCTUnwrap(object["services"] as? [String: Any], "fixture services")
        let quiet = try quietHour()

        var observedRules = Set<String>()
        for service in serviceIDs {
            let rule = try XCTUnwrap(services[service] as? String, "fixture rule for \(service)")
            observedRules.insert(rule)
            XCTAssertTrue(["allow", "limit", "block"].contains(rule), "unexpected fixture rule \(rule)")

            for kind in kindIDs {
                for signal in [false, true] {
                    let expected: String
                    if rule == "block" {
                        expected = "blocked"
                    } else if rule == "limit" && kind == "short" {
                        expected = signal ? "limited" : "unavailable"
                    } else {
                        expected = "allowed"
                    }
                    let actual = try policy.evaluate(
                        service: service,
                        kind: kind,
                        signal: signal,
                        hour: quiet
                    )
                    XCTAssertEqual(
                        actual,
                        expected,
                        "service=\(service) rule=\(rule) kind=\(kind) signal=\(signal) at quiet hour \(quiet)"
                    )
                }
            }
        }
        XCTAssertTrue(observedRules.contains("allow"), "sample fixture must exercise allow")
        XCTAssertTrue(observedRules.contains("limit"), "sample fixture must exercise limit")
    }

    func testLimitShortOutcomesAndOrdinaryCommunicationPreserved() throws {
        let object = try fixtureObject()
        var services = try XCTUnwrap(object["services"] as? [String: Any], "fixture services")
        services["facebook"] = "limit"
        let limitData = try mutatedFixtureData { mutable in
            mutable["services"] = services
            mutable["downtimeEnabled"] = false
        }
        let policy = try FamilyPolicy.parse(limitData)
        let quiet = try quietHour()

        XCTAssertEqual(try policy.evaluate(service: "facebook", kind: "short", signal: true, hour: quiet), "limited")
        XCTAssertEqual(try policy.evaluate(service: "facebook", kind: "short", signal: false, hour: quiet), "unavailable")
        for kind in ["ordinary", "chat", "call"] {
            XCTAssertEqual(try policy.evaluate(service: "facebook", kind: kind, signal: true, hour: quiet), "allowed")
            XCTAssertEqual(try policy.evaluate(service: "facebook", kind: kind, signal: false, hour: quiet), "allowed")
        }
    }

    func testBlockRuleCoversEveryServiceKindAndSignal() throws {
        let policy = try FamilyPolicy.parse(
            try mutatedFixtureData { object in
                var services = object["services"] as? [String: Any] ?? [:]
                for service in self.serviceIDs {
                    services[service] = "block"
                }
                object["services"] = services
                object["downtimeEnabled"] = false
            }
        )

        for service in serviceIDs {
            for kind in kindIDs {
                for signal in [false, true] {
                    for hour in [0, 6, 7, 12, 20, 21, 23] {
                        let actual = try policy.evaluate(
                            service: service,
                            kind: kind,
                            signal: signal,
                            hour: hour
                        )
                        XCTAssertEqual(
                            actual,
                            "blocked",
                            "block must apply to service=\(service) kind=\(kind) signal=\(signal) hour=\(hour)"
                        )
                    }
                }
            }
        }
    }

    // MARK: - Schedule boundaries and priority

    func testScheduleBoundariesIncludingMidnight() throws {
        let policy = try FamilyPolicy.parse(try fixtureData())
        let scheduleInfo = try fixtureSchedule()
        let start = scheduleInfo.start
        let end = scheduleInfo.end

        let baseHour = try XCTUnwrap(
            (0...23).first { !schedule(start: start, end: end, hour: $0) },
            "fixture schedule must have an inactive hour"
        )
        let baseOutcome = try policy.evaluate(service: "instagram", kind: "ordinary", signal: false, hour: baseHour)

        for hour in 0...23 {
            let actual = try policy.evaluate(service: "instagram", kind: "ordinary", signal: false, hour: hour)
            if scheduleInfo.downtimeEnabled && schedule(start: start, end: end, hour: hour) {
                XCTAssertEqual(actual, "paused", "hour \(hour) must be within [\(start),\(end)) and paused")
            } else {
                XCTAssertEqual(actual, baseOutcome, "hour \(hour) must be outside [\(start),\(end))")
            }
        }

        if scheduleInfo.downtimeEnabled {
            let beforeStart = (start + 23) % 24
            let lastActive = (end + 23) % 24
            XCTAssertEqual(try policy.evaluate(service: "instagram", kind: "ordinary", signal: false, hour: start), "paused")
            XCTAssertEqual(try policy.evaluate(service: "instagram", kind: "ordinary", signal: false, hour: lastActive), "paused")
            XCTAssertEqual(try policy.evaluate(service: "instagram", kind: "ordinary", signal: false, hour: end), baseOutcome)
            XCTAssertEqual(try policy.evaluate(service: "instagram", kind: "ordinary", signal: false, hour: beforeStart), baseOutcome)
        }
    }

    func testScheduleVariantsAndDowntimeDisabled() throws {
        let variants: [(Int, Int)] = [(0, 1), (0, 23), (1, 2), (22, 23), (23, 0), (21, 7)]
        for (start, end) in variants {
            let policy = try FamilyPolicy.parse(
                try mutatedFixtureData { object in
                    object["startHour"] = start
                    object["endHour"] = end
                    object["downtimeEnabled"] = true
                }
            )
            let inactiveHour = try XCTUnwrap(
                (0...23).first { !schedule(start: start, end: end, hour: $0) },
                "variant \(start)-\(end) must have an inactive hour"
            )
            let baseOutcome = try policy.evaluate(
                service: "tiktok",
                kind: "chat",
                signal: false,
                hour: inactiveHour
            )
            for hour in 0...23 {
                let actual = try policy.evaluate(service: "tiktok", kind: "chat", signal: false, hour: hour)
                let expected = schedule(start: start, end: end, hour: hour) ? "paused" : baseOutcome
                XCTAssertEqual(actual, expected, "variant [\(start),\(end)) hour \(hour)")
            }
        }

        let disabled = try FamilyPolicy.parse(
            try mutatedFixtureData { object in
                object["downtimeEnabled"] = false
            }
        )
        let baseOutcome = try disabled.evaluate(service: "tiktok", kind: "chat", signal: false, hour: 0)
        for hour in 0...23 {
            let actual = try disabled.evaluate(service: "tiktok", kind: "chat", signal: false, hour: hour)
            XCTAssertEqual(actual, baseOutcome, "disabled downtime must never pause at hour \(hour)")
        }
    }

    func testPausedTakesPriorityOverBlockedAndBlockedOverLimit() throws {
        let scheduleInfo = try fixtureSchedule()
        let activeHour = scheduleInfo.start
        let blockedPolicy = try FamilyPolicy.parse(
            try mutatedFixtureData { object in
                var services = object["services"] as? [String: Any] ?? [:]
                services["facebook"] = "block"
                object["services"] = services
                object["downtimeEnabled"] = true
            }
        )
        XCTAssertEqual(
            try blockedPolicy.evaluate(service: "facebook", kind: "short", signal: true, hour: activeHour),
            "paused"
        )

        let blockWithoutDowntime = try FamilyPolicy.parse(
            try mutatedFixtureData { object in
                var services = object["services"] as? [String: Any] ?? [:]
                services["facebook"] = "block"
                object["services"] = services
                object["downtimeEnabled"] = false
            }
        )
        XCTAssertEqual(
            try blockWithoutDowntime.evaluate(service: "facebook", kind: "short", signal: true, hour: activeHour),
            "blocked"
        )
        XCTAssertEqual(
            try blockWithoutDowntime.evaluate(service: "facebook", kind: "short", signal: false, hour: activeHour),
            "blocked"
        )
    }

    // MARK: - Parser rejection: schema, keys, rules, types, bool-as-int

    func testParseRejectsMalformedAndNonObjectJSON() throws {
        let payloads: [(String, Data)] = [
            ("empty", Data()),
            ("truncated", Data("{\"schema\":".utf8)),
            ("array", Data("[]".utf8)),
            ("null", Data("null".utf8)),
            ("string", Data("\"kidfw.lab/1\"".utf8)),
            ("number", Data("1".utf8)),
            ("boolean", Data("true".utf8)),
            ("invalidUTF8", Data([0x7B, 0xFF, 0x7D]))
        ]
        for (label, payload) in payloads {
            assertParseRejects(payload, "malformed JSON must be rejected: \(label)")
        }
    }

    func testParseRejectsWrongSchemaAndKeySet() throws {
        let invalidSchemas: [(String, Any)] = [
            ("version2", "kidfw.lab/2"),
            ("uppercase", "KIDFW.LAB/1"),
            ("empty", ""),
            ("whitespace", " kidfw.lab/1"),
            ("integer", 1),
            ("bool", true),
            ("null", NSNull()),
            ("array", ["kidfw.lab/1"])
        ]
        for (label, value) in invalidSchemas {
            let payload = try mutatedFixtureData { object in
                object["schema"] = value
            }
            assertParseRejects(payload, "wrong schema must be rejected: \(label)")
        }

        for key in ["schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"] {
            let payload = try mutatedFixtureData { object in
                object.removeValue(forKey: key)
            }
            assertParseRejects(payload, "missing top-level key must be rejected: \(key)")
        }

        for key in ["extra", "note", "version", "rules"] {
            let payload = try mutatedFixtureData { object in
                object[key] = "unexpected"
            }
            assertParseRejects(payload, "extra top-level key must be rejected: \(key)")
        }

        for service in serviceIDs {
            let payload = try mutatedFixtureData { object in
                var services = object["services"] as? [String: Any] ?? [:]
                services.removeValue(forKey: service)
                object["services"] = services
            }
            assertParseRejects(payload, "missing service must be rejected: \(service)")
        }

        let extraService = try mutatedFixtureData { object in
            var services = object["services"] as? [String: Any] ?? [:]
            services["snapchat"] = "allow"
            object["services"] = services
        }
        assertParseRejects(extraService, "extra unknown service must be rejected")

        let invalidServicesContainers: [(String, Any)] = [
            ("array", [Any]()),
            ("string", "allow"),
            ("integer", 1),
            ("bool", true),
            ("null", NSNull())
        ]
        for (label, value) in invalidServicesContainers {
            let payload = try mutatedFixtureData { object in
                object["services"] = value
            }
            assertParseRejects(payload, "services must be an object: \(label)")
        }

        let invalidRules: [(String, Any)] = [
            ("unknown", "pause"),
            ("uppercase", "ALLOW"),
            ("empty", ""),
            ("whitespace", "allow "),
            ("integer", 1),
            ("bool", true),
            ("null", NSNull()),
            ("array", ["allow"])
        ]
        for (label, value) in invalidRules {
            let payload = try mutatedFixtureData { object in
                var services = object["services"] as? [String: Any] ?? [:]
                services["facebook"] = value
                object["services"] = services
            }
            assertParseRejects(payload, "unknown rule must be rejected: \(label)")
        }
    }

    func testParseRejectsBoolAsIntAndIntAsBool() throws {
        for field in ["revision", "startHour", "endHour"] {
            for value in [true, false] {
                let payload = try mutatedFixtureData { object in
                    object[field] = value
                }
                assertParseRejects(payload, "\(field) must reject bool \(value)")
            }
        }

        for value in [1, 0] {
            let payload = try mutatedFixtureData { object in
                object["downtimeEnabled"] = value
            }
            assertParseRejects(payload, "downtimeEnabled must reject integer \(value)")
        }
        let invalidDowntime: [(String, Any)] = [
            ("string", "true"),
            ("null", NSNull()),
            ("array", [true])
        ]
        for (label, value) in invalidDowntime {
            let payload = try mutatedFixtureData { object in
                object["downtimeEnabled"] = value
            }
            assertParseRejects(payload, "downtimeEnabled must reject \(label)")
        }
    }

    func testParseRejectsInvalidRevisionAndHourRanges() throws {
        let invalidRevisions: [(String, Any)] = [
            ("zero", 0),
            ("negative", -3),
            ("fractional", 1.5),
            ("string", "7"),
            ("null", NSNull()),
            ("array", [7]),
            ("object", ["value": 7])
        ]
        for (label, value) in invalidRevisions {
            let payload = try mutatedFixtureData { object in
                object["revision"] = value
            }
            assertParseRejects(payload, "invalid revision must be rejected: \(label)")
        }

        let invalidHours: [(String, Any)] = [
            ("negative", -1),
            ("tooLarge", 24),
            ("farTooLarge", 100),
            ("fractional", 21.5),
            ("string", "21"),
            ("null", NSNull()),
            ("boolTrue", true),
            ("array", [21])
        ]
        for field in ["startHour", "endHour"] {
            for (label, value) in invalidHours {
                let payload = try mutatedFixtureData { object in
                    object[field] = value
                }
                assertParseRejects(payload, "invalid \(field) must be rejected: \(label)")
            }
        }

        for equal in [0, 12, 21, 23] {
            let payload = try mutatedFixtureData { object in
                object["startHour"] = equal
                object["endHour"] = equal
            }
            assertParseRejects(payload, "equal startHour/endHour must be rejected: \(equal)")
        }
    }

    // MARK: - Evaluate input validation and non-destructive failures

    func testEvaluateRejectsUnknownInputs() throws {
        let policy = try FamilyPolicy.parse(try fixtureData())
        let quiet = try quietHour()

        for service in ["", "FACEBOOK", "snapchat", " facebook", "facebook "] {
            XCTAssertThrowsError(
                try policy.evaluate(service: service, kind: "short", signal: false, hour: quiet),
                "unknown service must throw: \(service)"
            )
        }
        for kind in ["", "SHORT", "video", "short ", "message"] {
            XCTAssertThrowsError(
                try policy.evaluate(service: "facebook", kind: kind, signal: false, hour: quiet),
                "unknown kind must throw: \(kind)"
            )
        }
        for hour in [-25, -1, 24, 25, 100] {
            XCTAssertThrowsError(
                try policy.evaluate(service: "facebook", kind: "short", signal: false, hour: hour),
                "hour out of range must throw: \(hour)"
            )
        }
    }

    func testFailedParseDoesNotMutateExistingPolicy() throws {
        let originalData = try fixtureData()
        let policy = try FamilyPolicy.parse(originalData)
        let revisionBefore = policy.revision
        let quiet = try quietHour()
        let outcomeBefore = try policy.evaluate(
            service: "facebook",
            kind: "short",
            signal: true,
            hour: quiet
        )

        let badSchema = try mutatedFixtureData { object in
            object["schema"] = "kidfw.lab/2"
        }
        let badBoolInt = try mutatedFixtureData { object in
            object["revision"] = true
        }
        XCTAssertThrowsError(try FamilyPolicy.parse(badSchema))
        XCTAssertThrowsError(try FamilyPolicy.parse(badBoolInt))
        XCTAssertThrowsError(try FamilyPolicy.parse(Data("not json".utf8)))

        XCTAssertEqual(policy.revision, revisionBefore)
        let outcomeAfter = try policy.evaluate(
            service: "facebook",
            kind: "short",
            signal: true,
            hour: quiet
        )
        XCTAssertEqual(outcomeAfter, outcomeBefore)

        let reparsed = try FamilyPolicy.parse(originalData)
        XCTAssertEqual(reparsed.revision, revisionBefore)
        XCTAssertEqual(
            try reparsed.evaluate(service: "facebook", kind: "short", signal: true, hour: quiet),
            outcomeBefore
        )
    }

    // MARK: - Portable numeric bounds and UTF-16LE rejection

    func testRevisionAcceptsInt32Maximum() throws {
        let payload = try mutatedFixtureData { object in
            object["revision"] = 2147483647
        }
        let policy = try FamilyPolicy.parse(payload)
        XCTAssertEqual(policy.revision, 2147483647)
    }

    func testRevisionRejectsInt32MaximumPlusOne() throws {
        let payload = try mutatedFixtureData { object in
            object["revision"] = 2147483648
        }
        assertParseRejects(payload, "revision 2147483648 must be rejected")
    }

    func testFixtureEncodedAsUTF16LERejected() throws {
        let fixtureText = try XCTUnwrap(
            String(data: try fixtureData(), encoding: .utf8),
            "fixture must be UTF-8 text"
        )
        var utf16LEWithoutBOM = Data()
        for unit in fixtureText.utf16 {
            utf16LEWithoutBOM.append(UInt8(unit & 0xFF))
            utf16LEWithoutBOM.append(UInt8((unit >> 8) & 0xFF))
        }
        assertParseRejects(utf16LEWithoutBOM, "UTF-16LE fixture bytes must be rejected")

        var utf16LEWithBOM = Data([0xFF, 0xFE])
        utf16LEWithBOM.append(utf16LEWithoutBOM)
        assertParseRejects(utf16LEWithBOM, "UTF-16LE fixture bytes with BOM must be rejected")
    }

    // MARK: - Raw JSON text: duplicate keys and invalid trailing commas
    //
    // Duplicate keys, escapes, key order and trailing commas exist only in JSON
    // *text* (a Swift dictionary collapses duplicates), so the payloads below
    // are controlled raw strings re-emitted from the bundled fixture values.
    // Schema rule: ANY duplicate key anywhere is rejected - even identical
    // values, even when both values are independently valid (for example
    // revision 1 and 2). Rejection must not depend on which occurrence a
    // lenient parser such as JSONSerialization would keep: every duplicate
    // payload below carries two independently valid values, so a first-/last-
    // winner parser would accept it and only true duplicate rejection throws.

    private func fixtureRawText(
        keyOrder: [String] = ["schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"],
        servicesKeyOrder: [String] = ["facebook", "instagram", "youtube", "zalo", "tiktok"],
        escaped: Bool = false,
        appendedPairs: [String] = [],
        servicesAppendedPairs: [String] = [],
        trailingComma: Bool = false,
        servicesTrailingComma: Bool = false
    ) throws -> Data {
        let object = try fixtureObject()
        func valueText(_ value: Any) throws -> String {
            if let string = value as? String { return "\"\(string)\"" }
            if let number = value as? NSNumber {
                if CFGetTypeID(number) == CFBooleanGetTypeID() {
                    return number.boolValue ? "true" : "false"
                }
                return number.stringValue
            }
            throw FamilyPolicyError.unreadableJSON("fixture value cannot be re-emitted as raw JSON text")
        }
        func keyText(_ key: String) -> String {
            guard escaped else { return "\"\(key)\"" }
            var text = "\""
            for scalar in key.unicodeScalars {
                text += String(format: "\\u%04x", scalar.value)
            }
            return text + "\""
        }
        func servicesText(_ services: Any) throws -> String {
            let servicesObject = try XCTUnwrap(services as? [String: Any], "fixture services")
            var pairs: [String] = []
            for service in servicesKeyOrder {
                let rule = try XCTUnwrap(servicesObject[service], "fixture rule for \(service)")
                let raw = try valueText(rule)
                pairs.append("\(keyText(service)):\(raw)")
            }
            pairs.append(contentsOf: servicesAppendedPairs)
            var text = "{" + pairs.joined(separator: ",")
            text += servicesTrailingComma ? "," : ""
            return text + "}"
        }
        var pairs: [String] = []
        for key in keyOrder {
            let value = try XCTUnwrap(object[key], "fixture value for \(key)")
            let raw: String
            if key == "services" {
                raw = try servicesText(value)
            } else {
                raw = try valueText(value)
            }
            pairs.append("\(keyText(key)):\(raw)")
        }
        pairs.append(contentsOf: appendedPairs)
        var text = "{" + pairs.joined(separator: ",")
        text += trailingComma ? "," : ""
        text += "}"
        return Data(text.utf8)
    }

    func testParseRejectsAnyDuplicateTopLevelKey() throws {
        let baseline = try FamilyPolicy.parse(try fixtureData())
        // Identical values and independently valid differing values are BOTH
        // rejected: no last-wins tolerance, no identical-value exception.
        let duplicates: [(String, [String])] = [
            ("schema identical", ["\"schema\":\"kidfw.lab/1\""]),
            ("revision identical", ["\"revision\":1"]),
            ("revision differing valid", ["\"revision\":2"]),
            ("startHour identical", ["\"startHour\":21"]),
            ("startHour differing valid", ["\"startHour\":5"]),
            ("endHour differing valid", ["\"endHour\":3"]),
            ("downtimeEnabled identical", ["\"downtimeEnabled\":true"]),
            ("downtimeEnabled differing valid", ["\"downtimeEnabled\":false"]),
            ("services identical", ["\"services\":{\"facebook\":\"limit\",\"instagram\":\"allow\",\"youtube\":\"limit\",\"zalo\":\"allow\",\"tiktok\":\"allow\"}"]),
            ("escaped revision equals plain key", ["\"r\\u0065vision\":1"])
        ]
        for (label, appended) in duplicates {
            let payload = try fixtureRawText(appendedPairs: appended)
            assertParseRejects(payload, "duplicate top-level key must be rejected: \(label)")
        }
        // The bundled fixture itself, re-emitted without any duplicate, still
        // parses with the same revision - duplicates alone cause the failures.
        let reemitted = try FamilyPolicy.parse(try fixtureRawText())
        XCTAssertEqual(reemitted.revision, baseline.revision)
    }

    func testParseRejectsDuplicateNestedServiceIDs() throws {
        // facebook rule "limit" is duplicated: identical value, differing
        // independently valid value ("block"), and an escaped equivalent key
        // are all rejected regardless of which occurrence a lenient parser keeps.
        let identical = try fixtureRawText(servicesAppendedPairs: ["\"facebook\":\"limit\""])
        assertParseRejects(identical, "duplicate service ID with identical rule must be rejected")
        let differing = try fixtureRawText(
            servicesAppendedPairs: ["\"facebook\":\"block\""]
        )
        assertParseRejects(differing, "duplicate service ID with differing valid rules must be rejected")
        let escapedKey = try fixtureRawText(
            servicesAppendedPairs: ["\"f\\u0061cebook\":\"limit\""]
        )
        assertParseRejects(escapedKey, "duplicate service ID written with an escaped key must be rejected")
    }

    func testParseAcceptsReorderedAndReEscapedNonDuplicatePayload() throws {
        // Valid JSON text properties that are NOT duplicates must still parse:
        // reordered top-level and services keys plus fully unicode-escaped keys.
        // This keeps the duplicate rejections above from masking valid escapes.
        let baseline = try FamilyPolicy.parse(try fixtureData())
        let reversedKeys = Array(
            ["schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"].reversed()
        )
        let reversedServices = Array(
            ["facebook", "instagram", "youtube", "zalo", "tiktok"].reversed()
        )
        let payload = try fixtureRawText(
            keyOrder: reversedKeys,
            servicesKeyOrder: reversedServices,
            escaped: true
        )
        let policy = try FamilyPolicy.parse(payload)
        XCTAssertEqual(policy.revision, baseline.revision)
        XCTAssertEqual(policy.startHour, baseline.startHour)
        XCTAssertEqual(policy.endHour, baseline.endHour)
        XCTAssertEqual(policy.downtimeEnabled, baseline.downtimeEnabled)
        XCTAssertEqual(policy.services, baseline.services)
    }

    func testParseRejectsTrailingCommasInPolicyObjects() throws {
        // Otherwise schema-conformant objects; the trailing comma alone must
        // make them fail. No trailing-comma payload may parse successfully.
        let topLevel = try fixtureRawText(trailingComma: true)
        assertParseRejects(topLevel, "trailing comma before the top-level closing brace must be rejected")
        let servicesLevel = try fixtureRawText(servicesTrailingComma: true)
        assertParseRejects(servicesLevel, "trailing comma inside services must be rejected")
    }
    // MARK: - Validated envelope policy: raw sync/pair bytes in, raw policy bytes out
    //
    // validatedEnvelopePolicy(_:) judges the server response envelope on its
    // raw bytes (duplicate keys, allowed shapes, trailing commas) and returns
    // the exact original nested policy substring for FamilyPolicy.parse -
    // never a re-serialized copy. Payloads below are controlled mutations of
    // the bundled fixture text; every mutation asserts that it actually
    // changed the fixture, so a silent no-op cannot masquerade as coverage.

    func testValidatedEnvelopePolicyReturnsExactRawNestedPolicyBytes() throws {
        let fixtureText = try XCTUnwrap(
            String(data: try fixtureData(), encoding: .utf8),
            "fixture must be UTF-8 text"
        )
        let trimmedPolicyText = fixtureText.trimmingCharacters(in: .whitespacesAndNewlines)
        XCTAssertNotEqual(trimmedPolicyText, fixtureText, "fixture must carry surrounding whitespace to trim")
        let trimmedPolicy = Data(trimmedPolicyText.utf8)
        XCTAssertTrue(trimmedPolicyText.hasPrefix("{"), "trimmed fixture must start at the policy object")
        XCTAssertTrue(trimmedPolicyText.hasSuffix("}"), "trimmed fixture must end at the policy object")
        let fixtureRevision = try XCTUnwrap(fixtureObject()["revision"] as? Int, "fixture revision")

        // Sync shape {"policy":POLICY}: the nested policy bytes come back verbatim.
        let syncEnvelope = Data("{\"policy\":".utf8) + trimmedPolicy + Data("}".utf8)
        let syncPolicy = try FamilyPolicy.validatedEnvelopePolicy(syncEnvelope)
        XCTAssertEqual(syncPolicy, trimmedPolicy, "sync envelope must return the nested policy bytes unchanged")

        // Pair shape {"token":"dummy","label":"iPhone SE","policy":POLICY}:
        // the same verbatim policy bytes, which still parse as the fixture.
        let pairEnvelope = Data(
            "{\"token\":\"dummy\",\"label\":\"iPhone SE\",\"policy\":".utf8
        ) + trimmedPolicy + Data("}".utf8)
        let pairPolicy = try FamilyPolicy.validatedEnvelopePolicy(pairEnvelope)
        XCTAssertEqual(pairPolicy, trimmedPolicy, "pair envelope must return the nested policy bytes unchanged")
        XCTAssertEqual(try FamilyPolicy.parse(pairPolicy).revision, fixtureRevision)

        // Reordered keys plus extra internal whitespace survive byte-exact:
        // controlled mutations of the bundled fixture text, each asserted.
        let reorderNeedle = "\"revision\": 1,\n  \"startHour\": 21,"
        let reorderReplacement = "\"startHour\": 21,\n  \"revision\": 1,"
        XCTAssertTrue(trimmedPolicyText.contains(reorderNeedle), "fixture must contain the reorder anchor")
        let reordered = trimmedPolicyText.replacingOccurrences(of: reorderNeedle, with: reorderReplacement)
        XCTAssertNotEqual(reordered, trimmedPolicyText, "key reorder mutation must occur")

        let whitespaceNeedle = "\"endHour\": 7,"
        let whitespaceReplacement = "\"endHour\"    :    7,"
        XCTAssertTrue(reordered.contains(whitespaceNeedle), "fixture must contain the whitespace anchor")
        let nonCanonical = reordered.replacingOccurrences(of: whitespaceNeedle, with: whitespaceReplacement)
        XCTAssertNotEqual(nonCanonical, reordered, "whitespace mutation must occur")
        XCTAssertTrue(nonCanonical.contains(whitespaceReplacement), "whitespace mutation must be visible in the result")

        // The mutated policy is still a valid policy with the fixture revision.
        XCTAssertEqual(try FamilyPolicy.parse(Data(nonCanonical.utf8)).revision, fixtureRevision)

        let mutatedEnvelope = Data("{\"policy\":".utf8) + Data(nonCanonical.utf8) + Data("}".utf8)
        let extracted = try FamilyPolicy.validatedEnvelopePolicy(mutatedEnvelope)
        XCTAssertEqual(
            extracted,
            Data(nonCanonical.utf8),
            "reordered/whitespace policy bytes must be returned unchanged, not re-serialized"
        )
    }

    func testValidatedEnvelopePolicyRejectsDuplicateKeysFloatRevisionAndTrailingCommas() throws {
        let fixtureText = try XCTUnwrap(
            String(data: try fixtureData(), encoding: .utf8),
            "fixture must be UTF-8 text"
        )
        let trimmedPolicyText = fixtureText.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedPolicy = Data(trimmedPolicyText.utf8)

        // Duplicate decoded envelope keys. Identical values, so a lenient
        // last-wins parser would accept them: "policy" twice in the sync
        // shape and "token" twice in the pair shape.
        let duplicateEnvelopePolicy = Data("{\"policy\":".utf8) + trimmedPolicy
            + Data(",\"policy\":".utf8) + trimmedPolicy + Data("}".utf8)
        let duplicateEnvelopeToken = Data(
            "{\"token\":\"dummy\",\"token\":\"dummy\",\"label\":\"iPhone SE\",\"policy\":".utf8
        ) + trimmedPolicy + Data("}".utf8)

        // Duplicate key inside the nested policy: "revision" appears twice.
        let revisionNeedle = "\"revision\": 1,"
        XCTAssertTrue(trimmedPolicyText.contains(revisionNeedle), "fixture must contain the revision anchor")
        let duplicateRevisionText = trimmedPolicyText.replacingOccurrences(
            of: revisionNeedle,
            with: revisionNeedle + "\n  \"revision\": 1,"
        )
        XCTAssertNotEqual(duplicateRevisionText, trimmedPolicyText, "duplicate revision mutation must occur")
        XCTAssertEqual(duplicateRevisionText.components(separatedBy: "\"revision\":").count - 1, 2)

        // Duplicate service ID inside the nested services object: "facebook"
        // appears twice with the identical rule.
        let facebookNeedle = "\"facebook\": \"limit\","
        XCTAssertTrue(trimmedPolicyText.contains(facebookNeedle), "fixture must contain the facebook anchor")
        let duplicateServiceText = trimmedPolicyText.replacingOccurrences(
            of: facebookNeedle,
            with: facebookNeedle + "\n    \"facebook\": \"limit\","
        )
        XCTAssertNotEqual(duplicateServiceText, trimmedPolicyText, "duplicate service mutation must occur")
        XCTAssertEqual(duplicateServiceText.components(separatedBy: "\"facebook\":").count - 1, 2)

        // revision written as the float 1.0 in an integer-typed schema field.
        let floatRevisionText = trimmedPolicyText.replacingOccurrences(
            of: revisionNeedle,
            with: "\"revision\": 1.0,"
        )
        XCTAssertNotEqual(floatRevisionText, trimmedPolicyText, "float revision mutation must occur")
        XCTAssertTrue(floatRevisionText.contains("\"revision\": 1.0"))

        // Trailing comma inside the nested services object.
        let tiktokNeedle = "\"tiktok\": \"allow\"\n  }"
        XCTAssertTrue(trimmedPolicyText.contains(tiktokNeedle), "fixture must contain the tiktok anchor")
        let trailingCommaText = trimmedPolicyText.replacingOccurrences(
            of: tiktokNeedle,
            with: "\"tiktok\": \"allow\",\n  }"
        )
        XCTAssertNotEqual(trailingCommaText, trimmedPolicyText, "trailing comma mutation must occur")

        // Trailing comma at the envelope level.
        let envelopeTrailingComma = Data("{\"policy\":".utf8) + trimmedPolicy + Data(",}".utf8)

        let rejected: [(String, Data)] = [
            ("duplicate envelope policy key", duplicateEnvelopePolicy),
            ("duplicate envelope token key", duplicateEnvelopeToken),
            ("duplicate nested policy revision key", Data("{\"policy\":".utf8) + Data(duplicateRevisionText.utf8) + Data("}".utf8)),
            ("duplicate nested service ID", Data("{\"policy\":".utf8) + Data(duplicateServiceText.utf8) + Data("}".utf8)),
            ("float revision 1.0", Data("{\"policy\":".utf8) + Data(floatRevisionText.utf8) + Data("}".utf8)),
            ("trailing comma in nested services", Data("{\"policy\":".utf8) + Data(trailingCommaText.utf8) + Data("}".utf8)),
            ("trailing comma in envelope", envelopeTrailingComma)
        ]
        for (label, payload) in rejected {
            XCTAssertThrowsError(
                try FamilyPolicy.validatedEnvelopePolicy(payload),
                "envelope must be rejected: \(label)"
            )
        }
    }

}
