// ---------------------------------------------------------------------------
// FamilyPolicy.swift
// KidFirewall offline lab
//
// Policy engine for the bundled offline lab fixture. Foundation only:
// no SwiftUI, no UIKit, no network, no persistence, no embedded fixture
// values. The app supplies the bundled family-policy.json; this file only
// defines the schema and the evaluation rules.
//
// Policy schema (family-policy.json):
//   schema          exact string "kidfw.lab/1"
//   revision        positive JSON integer within the shared signed 32-bit
//                   range 1...2147483647 (a bool such as true is NOT an int)
//   startHour       JSON integer 0...23
//   endHour         JSON integer 0...23, distinct from startHour
//   downtimeEnabled JSON bool (0, 1, "true" and null are all rejected)
//   services        JSON object with exactly the keys facebook, instagram,
//                   youtube, zalo, tiktok; each value "allow"|"limit"|"block"
// Missing keys, extra keys, wrong types and any type coercion fail clearly.
// Parsing never mutates anything: failures are thrown, state is untouched.
//
// Evaluation returns exactly one of:
//   paused      bedtime (downtime) enabled and hour inside [startHour,endHour)
//   blocked     service rule is "block"
//   limited     rule "limit" + content kind "short" + explicit signal present
//   unavailable rule "limit" + content kind "short" + no signal
//   allowed     everything else
//
// Parser-level edges (not silently "strict"): the bytes pass an explicit
// UTF-8 gate first (no BOM, no raw NUL / UTF-16-style content, strictly valid
// UTF-8), then a small structural guard runs before JSONSerialization. The guard
// rejects duplicate keys at both schema levels (root and services) using
// JSONDecoder-decoded key strings, arrays, objects nested beyond the fixed
// two-level shape, and trailing commas, while preserving normal whitespace, key
// order and valid escaped nonduplicate key tokens. It is not a general JSON
// parser and does not decode values: final syntax and type checks remain with
// JSONSerialization and StrictJSON. JSON text
// formatting such as "021" or NaN literals is rejected by the JSON parser
// itself; unicode escapes inside valid values are accepted by the parser.
// ---------------------------------------------------------------------------

import CoreFoundation
import Foundation

// MARK: - Outcomes

/// The five exact outcome strings the schema allows.
public enum LabOutcome {
    public static let allowed = "allowed"
    public static let limited = "limited"
    public static let unavailable = "unavailable"
    public static let blocked = "blocked"
    public static let paused = "paused"
}

// MARK: - Errors

/// Clear, non-destructive parse/evaluation failures. The UI shows the
/// description verbatim so a bad bundled file is never silently tolerated.
public enum FamilyPolicyError: Error, CustomStringConvertible {
    case unreadableJSON(String)
    case fixtureNotUTF8(reason: String)
    case duplicateJSONKey(key: String, scope: String)
    case unsupportedFixtureStructure(reason: String)
    case rootNotAnObject
    case missingKeys([String])
    case unexpectedKeys([String])
    case schemaNotAString
    case schemaMismatch(found: String)
    case revisionNotAnInteger
    case revisionNotPositive(found: Int)
    case revisionTooLarge(found: Int)
    case startHourNotAnInteger
    case startHourOutOfRange(found: Int)
    case endHourNotAnInteger
    case endHourOutOfRange(found: Int)
    case bedtimeHoursEqual
    case downtimeNotABoolean
    case servicesNotAnObject
    case serviceKeysMismatch(missing: [String], unexpected: [String])
    case serviceRuleNotAString(service: String)
    case unknownRule(service: String, rule: String)
    case unknownService(service: String)
    case invalidKind(kind: String)
    case hourOutOfRange(hour: Int)

    public var description: String {
        switch self {
        case .unreadableJSON(let reason):
            return "family-policy.json is not valid JSON: \(reason)"
        case .fixtureNotUTF8(let reason):
            return "family-policy.json must be plain UTF-8 without BOM: \(reason)"
        case .duplicateJSONKey(let key, let scope):
            return "family-policy.json contains duplicate key \"\(key)\" in the \(scope)."
        case .unsupportedFixtureStructure(let reason):
            return "family-policy.json has unsupported structure: \(reason)."
        case .rootNotAnObject:
            return "family-policy.json must contain a single JSON object at the top level."
        case .missingKeys(let keys):
            return "family-policy.json is missing required keys: \(keys.joined(separator: ", "))."
        case .unexpectedKeys(let keys):
            return "family-policy.json contains keys that are not allowed: \(keys.joined(separator: ", "))."
        case .schemaNotAString:
            return "family-policy.json key \"schema\" must be a string."
        case .schemaMismatch(let found):
            return "family-policy.json \"schema\" must be exactly \"kidfw.lab/1\", found: \(found)."
        case .revisionNotAnInteger:
            return "family-policy.json key \"revision\" must be a JSON integer (a bool such as true is not an integer)."
        case .revisionNotPositive(let found):
            return "family-policy.json \"revision\" must be a positive integer, found: \(found)."
        case .revisionTooLarge(let found):
            return "family-policy.json \"revision\" must fit the shared signed 32-bit range (1 to 2147483647), found: \(found)."
        case .startHourNotAnInteger:
            return "family-policy.json key \"startHour\" must be a JSON integer."
        case .startHourOutOfRange(let found):
            return "family-policy.json \"startHour\" must be between 0 and 23, found: \(found)."
        case .endHourNotAnInteger:
            return "family-policy.json key \"endHour\" must be a JSON integer."
        case .endHourOutOfRange(let found):
            return "family-policy.json key \"endHour\" must be between 0 and 23, found: \(found)."
        case .bedtimeHoursEqual:
            return "family-policy.json \"startHour\" and \"endHour\" must be different hours."
        case .downtimeNotABoolean:
            return "family-policy.json key \"downtimeEnabled\" must be a JSON true/false (0, 1 and \"true\" are rejected)."
        case .servicesNotAnObject:
            return "family-policy.json key \"services\" must be a JSON object."
        case .serviceKeysMismatch(let missing, let unexpected):
            var parts: [String] = []
            if !missing.isEmpty { parts.append("missing: \(missing.joined(separator: ", "))") }
            if !unexpected.isEmpty { parts.append("unexpected: \(unexpected.joined(separator: ", "))") }
            return "family-policy.json \"services\" keys do not match the schema (\(parts.joined(separator: "; ")))."
        case .serviceRuleNotAString(let service):
            return "family-policy.json services.\"\(service)\" must be the string \"allow\", \"limit\" or \"block\"."
        case .unknownRule(let service, let rule):
            return "family-policy.json services.\"\(service)\" has the value \"\(rule)\", which is not allow, limit or block."
        case .unknownService(let service):
            return "Unknown service \"\(service)\". The lab only knows: facebook, instagram, youtube, zalo, tiktok."
        case .invalidKind(let kind):
            return "Unknown content kind \"\(kind)\". Valid kinds are: short, ordinary, chat, call."
        case .hourOutOfRange(let hour):
            return "Sample hour \(hour) is out of range. Hours must be 0...23."
        }
    }
}

// MARK: - Strict JSON type checks

/// Type-strict extraction helpers. Every helper takes the raw optional from
/// a dictionary subscript (Any?) and unwraps it before any cast, so a
/// missing key can never be mistaken for a value. JSON booleans are
/// rejected for integer fields (Foundation bridges them as NSNumber with
/// the CFBoolean type id), and JSON floats such as 21.0 or 21.5 are
/// rejected for integer fields by checking the stored numeric type code.
/// No coercion is ever performed. There are no force unwraps in this file.
private enum StrictJSON {
    static func string(_ raw: Any?) -> String? {
        guard let value = raw else { return nil }
        return value as? String
    }

    static func object(_ raw: Any?) -> [String: Any]? {
        guard let value = raw else { return nil }
        return value as? [String: Any]
    }

    static func integer(_ raw: Any?) -> Int? {
        guard let value = raw else { return nil }
        guard let number = value as? NSNumber else { return nil }
        if CFGetTypeID(number) == CFBooleanGetTypeID() { return nil }
        let type = String(cString: number.objCType)
        guard integerTypeCodes.contains(type) else { return nil }
        guard let exact = Int(exactly: number.int64Value) else { return nil }
        return exact
    }

    static func boolean(_ raw: Any?) -> Bool? {
        guard let value = raw else { return nil }
        guard let number = value as? NSNumber else { return nil }
        guard CFGetTypeID(number) == CFBooleanGetTypeID() else { return nil }
        return number.boolValue
    }

    /// Numeric type encodings that mean "stored as an integer". Float types
    /// ("d", "f") and anything else never pass, so 21.0 is not an integer 21.
    private static let integerTypeCodes: Set<String> = [
        "c", "C", "s", "S", "i", "I", "l", "L", "q", "Q"
    ]
}

// MARK: - Bounded structural duplicate-key guard

/// Tiny pre-scan for the fixed two-level fixture shape only. It is not a
/// general JSON parser: scalar values are skipped and left to JSONSerialization.
/// Its job is to reject duplicate keys at each level before Foundation's
/// dictionary normalization can hide them, while also rejecting structures the
/// format never allows (arrays, deeper objects and trailing commas). Key
/// tokens are decoded with JSONDecoder and compared as strings, so escaped
/// duplicate aliases are caught while valid escaped nonduplicate keys pass.
/// Normal JSON whitespace and any key order are preserved because the input
/// bytes are never rewritten.
private enum FixtureStructureGuard {
    static func validate(_ data: Data) throws {
        let bytes = [UInt8](data)
        var index = 0
        skipWhitespace(bytes, &index)
        guard index < bytes.count else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "fixture is empty")
        }
        if bytes[index] == 0x5B {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "arrays are not valid at the top level")
        }
        guard bytes[index] == 0x7B else {
            // Leave non-object roots to JSONSerialization + rootNotAnObject.
            return
        }
        try parseObject(bytes, &index, depth: 0)
        skipWhitespace(bytes, &index)
        guard index == bytes.count else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unexpected content after the root object")
        }
    }

    /// Parses one object at depth 0 (root) or depth 1 (services). Deeper
    /// objects are rejected by skipScalarValue, so this is bounded to two levels.
    private static func parseObject(_ bytes: [UInt8], _ index: inout Int, depth: Int) throws {
        guard index < bytes.count, bytes[index] == 0x7B else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected the start of an object")
        }
        let scope = depth == 0 ? "root object" : "services object"
        index += 1
        var seenKeys = Set<String>()
        skipWhitespace(bytes, &index)
        if index < bytes.count && bytes[index] == 0x7D {
            index += 1
            return
        }
        while true {
            skipWhitespace(bytes, &index)
            let key = try readKey(bytes, &index, scope: scope)
            guard seenKeys.insert(key).inserted else {
                throw FamilyPolicyError.duplicateJSONKey(key: key, scope: scope)
            }
            skipWhitespace(bytes, &index)
            guard index < bytes.count, bytes[index] == 0x3A else {
                throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected ':' after an object key")
            }
            index += 1
            skipWhitespace(bytes, &index)
            if depth == 0 && key == "services" && index < bytes.count && bytes[index] == 0x7B {
                try parseObject(bytes, &index, depth: 1)
            } else {
                try skipScalarValue(bytes, &index)
            }
            skipWhitespace(bytes, &index)
            guard index < bytes.count else {
                throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unterminated object")
            }
            if bytes[index] == 0x2C {
                index += 1
                skipWhitespace(bytes, &index)
                if index < bytes.count && bytes[index] == 0x7D {
                    throw FamilyPolicyError.unsupportedFixtureStructure(reason: "trailing comma is not allowed")
                }
                continue
            }
            if bytes[index] == 0x7D {
                index += 1
                return
            }
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected ',' or '}' after an object value")
        }
    }

    /// Reads a quoted key token and decodes it with strict JSONDecoder. Duplicate
    /// checks compare the decoded key string, so escaped duplicate aliases are
    /// rejected while valid escaped nonduplicate keys pass through unchanged.
    private static func readKey(_ bytes: [UInt8], _ index: inout Int, scope: String) throws -> String {
        guard index < bytes.count, bytes[index] == 0x22 else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected a quoted key in the \(scope)")
        }
        let end = try quotedEnd(bytes, from: index)
        let token = Data(bytes[index..<end])
        let key: String
        do {
            key = try JSONDecoder().decode(String.self, from: token)
        } catch {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "object key is not a valid JSON string")
        }
        index = end
        return key
    }

    /// Skips a string, scalar literal or number without interpreting it.
    /// Arrays and nested objects are rejected because this policy format has no
    /// arrays and only the single services level of nesting.
    private static func skipScalarValue(_ bytes: [UInt8], _ index: inout Int) throws {
        guard index < bytes.count else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "missing value after ':'")
        }
        if bytes[index] == 0x5B {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "arrays are not valid in this policy format")
        }
        if bytes[index] == 0x7B {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "objects are only allowed at the root and services levels")
        }
        if bytes[index] == 0x22 {
            index = try quotedEnd(bytes, from: index)
            return
        }
        let start = index
        while index < bytes.count {
            let byte = bytes[index]
            if byte == 0x2C || byte == 0x7D || byte == 0x5D || isWhitespace(byte) {
                break
            }
            if byte == 0x7B || byte == 0x5B || byte == 0x22 || byte == 0x3A {
                throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unexpected token inside a scalar value")
            }
            index += 1
        }
        guard index > start else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "missing value after ':'")
        }
    }

    /// Returns the index just past a JSON string boundary, respecting backslash
    /// escapes. Content validation is left to JSONDecoder (keys) or
    /// JSONSerialization (values).
    private static func quotedEnd(_ bytes: [UInt8], from start: Int) throws -> Int {
        var index = start + 1
        while index < bytes.count {
            let byte = bytes[index]
            if byte == 0x5C {
                guard index + 1 < bytes.count else { break }
                index += 2
                continue
            }
            if byte == 0x22 {
                return index + 1
            }
            index += 1
        }
        throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unterminated JSON string")
    }

    /// Validates the response envelope object and returns the exact byte range
    /// of its policy object. Outer keys are decoded and required to be unique
    /// and to match exactly one allowed envelope shape.
    static func envelopePolicy(_ data: Data) throws -> Data {
        let bytes = [UInt8](data)
        var index = 0
        skipWhitespace(bytes, &index)
        guard index < bytes.count else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope is empty")
        }
        guard bytes[index] == 0x7B else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope must be a single JSON object")
        }
        let range = try parseEnvelopeObject(bytes, &index)
        skipWhitespace(bytes, &index)
        guard index == bytes.count else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unexpected content after the response envelope object")
        }
        return Data(bytes[range])
    }

    /// Parses one response envelope object at depth 0 (outer). The policy value
    /// is parsed once with the existing depth-0 policy object parser so its
    /// exact original substring is captured for FamilyPolicy.parse.
    private static func parseEnvelopeObject(_ bytes: [UInt8], _ index: inout Int) throws -> Range<Int> {
        guard index < bytes.count, bytes[index] == 0x7B else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected the start of the response envelope object")
        }
        let scope = "response envelope object"
        let allowedOuterKeys: Set<String> = ["token", "label", "policy"]
        index += 1
        var seenKeys = Set<String>()
        var policyRange: Range<Int>?
        skipWhitespace(bytes, &index)
        if index < bytes.count && bytes[index] == 0x7D {
            index += 1
        } else {
            while true {
                skipWhitespace(bytes, &index)
                let key = try readKey(bytes, &index, scope: scope)
                guard seenKeys.insert(key).inserted else {
                    throw FamilyPolicyError.duplicateJSONKey(key: key, scope: scope)
                }
                guard allowedOuterKeys.contains(key) else {
                    throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unexpected key \"\(key)\" in the response envelope")
                }
                skipWhitespace(bytes, &index)
                guard index < bytes.count, bytes[index] == 0x3A else {
                    throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected ':' after a response envelope key")
                }
                index += 1
                skipWhitespace(bytes, &index)
                if key == "policy" {
                    guard index < bytes.count, bytes[index] == 0x7B else {
                        throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope policy must be a JSON object")
                    }
                    let start = index
                    try parseObject(bytes, &index, depth: 0)
                    policyRange = start..<index
                } else {
                    _ = try readStringValue(bytes, &index, field: key)
                }
                skipWhitespace(bytes, &index)
                guard index < bytes.count else {
                    throw FamilyPolicyError.unsupportedFixtureStructure(reason: "unterminated response envelope object")
                }
                if bytes[index] == 0x2C {
                    index += 1
                    skipWhitespace(bytes, &index)
                    if index < bytes.count && bytes[index] == 0x7D {
                        throw FamilyPolicyError.unsupportedFixtureStructure(reason: "trailing comma is not allowed in the response envelope")
                    }
                    continue
                }
                if bytes[index] == 0x7D {
                    index += 1
                    break
                }
                throw FamilyPolicyError.unsupportedFixtureStructure(reason: "expected ',' or '}' after a response envelope value")
            }
        }
        guard let range = policyRange else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope is missing a policy object")
        }
        let policyOnlyShape: Set<String> = ["policy"]
        let pairShape: Set<String> = ["token", "label", "policy"]
        if seenKeys != policyOnlyShape && seenKeys != pairShape {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope must contain exactly policy, or token, label and policy")
        }
        return range
    }

    /// Reads and decodes a JSON string value (for envelope token and label).
    private static func readStringValue(
        _ bytes: [UInt8],
        _ index: inout Int,
        field: String
    ) throws -> String {
        guard index < bytes.count, bytes[index] == 0x22 else {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope \"\(field)\" must be a JSON string")
        }
        let end = try quotedEnd(bytes, from: index)
        let token = Data(bytes[index..<end])
        let value: String
        do {
            value = try JSONDecoder().decode(String.self, from: token)
        } catch {
            throw FamilyPolicyError.unsupportedFixtureStructure(reason: "response envelope \"\(field)\" is not a valid JSON string")
        }
        index = end
        return value
    }

    private static func skipWhitespace(_ bytes: [UInt8], _ index: inout Int) {
        while index < bytes.count && isWhitespace(bytes[index]) {
            index += 1
        }
    }

    private static func isWhitespace(_ byte: UInt8) -> Bool {
        return byte == 0x20 || byte == 0x09 || byte == 0x0A || byte == 0x0D
    }
}

// MARK: - Policy

public struct FamilyPolicy {
    // Schema constants (protocol identifiers, not fixture values).
    public static let schemaIdentifier = "kidfw.lab/1"
    public static let serviceIDs: [String] = ["facebook", "instagram", "youtube", "zalo", "tiktok"]
    public static let contentKinds: [String] = ["short", "ordinary", "chat", "call"]

    /// Shared portable integer bound for revision, matching the other platforms
    /// (1...2147483647). Explicit Int so the comparison in parse never mixes
    /// integer types (Int vs Int32).
    static let maxSharedRevision = Int(Int32.max)

    /// Policy revision from the bundled file.
    public let revision: Int
    /// Parsed policy content, exposed read-only for the transparency UI.
    public let startHour: Int
    public let endHour: Int
    public let downtimeEnabled: Bool
    public let services: [String: String]

    private init(
        revision: Int,
        startHour: Int,
        endHour: Int,
        downtimeEnabled: Bool,
        services: [String: String]
    ) {
        self.revision = revision
        self.startHour = startHour
        self.endHour = endHour
        self.downtimeEnabled = downtimeEnabled
        self.services = services
    }

    /// Explicit encoding gate for the bundled-fixture boundary. JSONSerialization
    /// is lenient (it accepts UTF-16 payloads and BOMs), but the schema
    /// fixture is plain UTF-8 without BOM, so the bytes are validated first.
    /// Duplicate keys and unsupported structural shapes are rejected afterwards
    /// by FixtureStructureGuard, before Foundation normalizes the object.
    private static func validateFixtureEncoding(_ data: Data) throws {
        if data.starts(with: [0xEF, 0xBB, 0xBF]) {
            throw FamilyPolicyError.fixtureNotUTF8(reason: "UTF-8 byte-order mark is not allowed")
        }
        if data.starts(with: [0xFF, 0xFE]) || data.starts(with: [0xFE, 0xFF]) {
            throw FamilyPolicyError.fixtureNotUTF8(reason: "UTF-16/UTF-32 byte-order mark is not allowed")
        }
        if data.contains(0x00) {
            throw FamilyPolicyError.fixtureNotUTF8(reason: "raw NUL byte found; expected plain UTF-8 JSON text")
        }
        guard String(data: data, encoding: .utf8) != nil else {
            throw FamilyPolicyError.fixtureNotUTF8(reason: "bytes are not strictly valid UTF-8")
        }
    }

    /// Parses the bundled family-policy.json bytes. Fails clearly and never
    /// mutates state on any problem.
    public static func parse(_ data: Data) throws -> FamilyPolicy {
        try FamilyPolicy.validateFixtureEncoding(data)
        try FixtureStructureGuard.validate(data)
        let rootAny: Any
        do {
            rootAny = try JSONSerialization.jsonObject(with: data, options: [])
        } catch {
            throw FamilyPolicyError.unreadableJSON(error.localizedDescription)
        }
        guard let root = rootAny as? [String: Any] else {
            throw FamilyPolicyError.rootNotAnObject
        }

        let expectedKeys: Set<String> = [
            "schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"
        ]
        let foundKeys = Set(root.keys)
        let missing = expectedKeys.subtracting(foundKeys).sorted()
        let unexpected = foundKeys.subtracting(expectedKeys).sorted()
        if !missing.isEmpty {
            throw FamilyPolicyError.missingKeys(missing)
        }
        if !unexpected.isEmpty {
            throw FamilyPolicyError.unexpectedKeys(unexpected)
        }

        guard let schemaValue = StrictJSON.string(root["schema"]) else {
            throw FamilyPolicyError.schemaNotAString
        }
        guard schemaValue == FamilyPolicy.schemaIdentifier else {
            throw FamilyPolicyError.schemaMismatch(found: schemaValue)
        }

        guard let revisionValue = StrictJSON.integer(root["revision"]) else {
            throw FamilyPolicyError.revisionNotAnInteger
        }
        guard revisionValue > 0 else {
            throw FamilyPolicyError.revisionNotPositive(found: revisionValue)
        }
        guard revisionValue <= FamilyPolicy.maxSharedRevision else {
            throw FamilyPolicyError.revisionTooLarge(found: revisionValue)
        }

        guard let start = StrictJSON.integer(root["startHour"]) else {
            throw FamilyPolicyError.startHourNotAnInteger
        }
        guard (0...23).contains(start) else {
            throw FamilyPolicyError.startHourOutOfRange(found: start)
        }
        guard let end = StrictJSON.integer(root["endHour"]) else {
            throw FamilyPolicyError.endHourNotAnInteger
        }
        guard (0...23).contains(end) else {
            throw FamilyPolicyError.endHourOutOfRange(found: end)
        }
        guard start != end else {
            throw FamilyPolicyError.bedtimeHoursEqual
        }

        guard let downtime = StrictJSON.boolean(root["downtimeEnabled"]) else {
            throw FamilyPolicyError.downtimeNotABoolean
        }

        guard let servicesAny = StrictJSON.object(root["services"]) else {
            throw FamilyPolicyError.servicesNotAnObject
        }
        let expectedServices = Set(FamilyPolicy.serviceIDs)
        let foundServices = Set(servicesAny.keys)
        let missingServices = expectedServices.subtracting(foundServices).sorted()
        let unexpectedServices = foundServices.subtracting(expectedServices).sorted()
        if !missingServices.isEmpty || !unexpectedServices.isEmpty {
            throw FamilyPolicyError.serviceKeysMismatch(missing: missingServices, unexpected: unexpectedServices)
        }

        var rules: [String: String] = [:]
        let allowedRules: Set<String> = ["allow", "limit", "block"]
        for (service, value) in servicesAny {
            guard let rule = StrictJSON.string(value) else {
                throw FamilyPolicyError.serviceRuleNotAString(service: service)
            }
            guard allowedRules.contains(rule) else {
                throw FamilyPolicyError.unknownRule(service: service, rule: rule)
            }
            rules[service] = rule
        }

        return FamilyPolicy(
            revision: revisionValue,
            startHour: start,
            endHour: end,
            downtimeEnabled: downtime,
            services: rules
        )
    }

    /// Validates a lab server response envelope strictly from its raw bytes
    /// and returns the original policy object substring for FamilyPolicy.parse.
    /// Allowed shapes are {"policy":POLICY} or
    /// {"token":"...","label":"...","policy":POLICY}. The envelope is traversed
    /// once; duplicate decoded outer keys, disallowed shapes, invalid strings,
    /// trailing commas and trailing content are rejected before returning any
    /// bytes. The raw policy bytes are then validated by FamilyPolicy.parse so
    /// duplicate keys and float-typed integers are never hidden by Foundation
    /// JSONSerialization normalization.
    public static func validatedEnvelopePolicy(_ data: Data) throws -> Data {
        try FamilyPolicy.validateFixtureEncoding(data)
        let policyData = try FixtureStructureGuard.envelopePolicy(data)
        _ = try FamilyPolicy.parse(policyData)
        return policyData
    }

    /// True when the half-open window [startHour, endHour) contains `hour`,
    /// including a window that wraps past midnight (for example 21 -> 7).
    public func isBedtimeActive(atHour hour: Int) -> Bool {
        if startHour < endHour {
            return hour >= startHour && hour < endHour
        }
        return hour >= startHour || hour < endHour
    }

    /// Policy evaluation. Validates its inputs strictly, then returns
    /// exactly one of: paused, blocked, limited, unavailable, allowed.
    public func evaluate(service: String, kind: String, signal: Bool, hour: Int) throws -> String {
        guard FamilyPolicy.serviceIDs.contains(service) else {
            throw FamilyPolicyError.unknownService(service: service)
        }
        guard FamilyPolicy.contentKinds.contains(kind) else {
            throw FamilyPolicyError.invalidKind(kind: kind)
        }
        guard (0...23).contains(hour) else {
            throw FamilyPolicyError.hourOutOfRange(hour: hour)
        }

        if downtimeEnabled && isBedtimeActive(atHour: hour) {
            return LabOutcome.paused
        }
        guard let rule = services[service] else {
            // Unreachable after a successful parse; defensive only.
            throw FamilyPolicyError.unknownService(service: service)
        }
        switch rule {
        case "block":
            return LabOutcome.blocked
        case "limit":
            if kind == "short" {
                return signal ? LabOutcome.limited : LabOutcome.unavailable
            }
            return LabOutcome.allowed
        default:
            // Only "allow" remains after a successful parse.
            return LabOutcome.allowed
        }
    }
}
