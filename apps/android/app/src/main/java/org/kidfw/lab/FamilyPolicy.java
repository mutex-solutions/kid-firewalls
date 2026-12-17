package org.kidfw.lab;

import org.json.JSONObject;
import org.json.JSONTokener;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Map;
import java.util.Set;

/**
 * Offline lab policy model parsed strictly from the bundled family-policy.json.
 * Pure Java/Android framework code; it performs no I/O, network, or OS actions.
 */
public final class FamilyPolicy {
    private static final String SCHEMA = "kidfw.lab/1";
    private static final String[] ROOT_KEYS = {
            "schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"
    };
    private static final String[] SERVICE_IDS = {
            "facebook", "instagram", "youtube", "zalo", "tiktok"
    };
    private static final String[] RULES = {"allow", "limit", "block"};
    private static final String[] KINDS = {"short", "ordinary", "chat", "call"};

    public int revision;

    private final int startHour;
    private final int endHour;
    private final boolean downtimeEnabled;
    private final Map<String, String> services;

    private FamilyPolicy(int revision, int startHour, int endHour,
                         boolean downtimeEnabled, Map<String, String> services) {
        this.revision = revision;
        this.startHour = startHour;
        this.endHour = endHour;
        this.downtimeEnabled = downtimeEnabled;
        this.services = services;
    }

    /**
     * Parse and strictly validate the bundled policy fixture.
     * Validation completes before any object state is produced, so failures are non-destructive.
     */
    public static FamilyPolicy parse(String json) throws Exception {
        if (json == null) {
            throw new Exception("Policy JSON is missing");
        }
        rejectDuplicateKeys(json);

        JSONTokener tokener = new JSONTokener(json);
        Object rootValue = tokener.nextValue();
        if (!(rootValue instanceof JSONObject)) {
            throw new Exception("Policy root must be a JSON object");
        }
        if (tokener.nextClean() != 0) {
            throw new Exception("Unexpected trailing content after policy JSON");
        }
        JSONObject root = (JSONObject) rootValue;
        requireExactKeys(root, ROOT_KEYS, "policy");

        String schema = requireString(root, "schema", "policy");
        if (!SCHEMA.equals(schema)) {
            throw new Exception("policy.schema must be exactly " + SCHEMA);
        }

        int revision = requireInt(root, "revision", "policy");
        if (revision <= 0) {
            throw new Exception("policy.revision must be a positive integer");
        }

        int startHour = requireInt(root, "startHour", "policy");
        int endHour = requireInt(root, "endHour", "policy");
        if (startHour < 0 || startHour > 23) {
            throw new Exception("policy.startHour must be an integer from 0 to 23");
        }
        if (endHour < 0 || endHour > 23) {
            throw new Exception("policy.endHour must be an integer from 0 to 23");
        }
        if (startHour == endHour) {
            throw new Exception("policy.startHour and policy.endHour must be distinct");
        }

        boolean downtimeEnabled = requireBoolean(root, "downtimeEnabled", "policy");

        Object servicesValue = root.opt("services");
        if (!(servicesValue instanceof JSONObject)) {
            throw new Exception("policy.services must be a JSON object");
        }
        JSONObject servicesObject = (JSONObject) servicesValue;
        requireExactKeys(servicesObject, SERVICE_IDS, "policy.services");

        Map<String, String> parsedServices = new HashMap<>();
        for (String serviceId : SERVICE_IDS) {
            String rule = requireString(servicesObject, serviceId, "policy.services");
            if (!isOneOf(rule, RULES)) {
                throw new Exception("policy.services." + serviceId
                        + " must be exactly allow, limit, or block");
            }
            parsedServices.put(serviceId, rule);
        }

        return new FamilyPolicy(revision, startHour, endHour,
                downtimeEnabled, parsedServices);
    }

    /**
     * Parse a strict JSON envelope carrying a "policy" object, as used by the
     * synthetic lab sync/pair responses. Whole-envelope duplicate keys,
     * trailing content, and malformed policy bodies are rejected.
     */
    static FamilyPolicy parseEnvelope(String json) throws Exception {
        if (json == null) {
            throw new Exception("Response JSON is missing");
        }
        rejectDuplicateKeys(json);
        JSONTokener tokener = new JSONTokener(json);
        Object rootValue = tokener.nextValue();
        if (!(rootValue instanceof JSONObject)) {
            throw new Exception("Response root must be a JSON object");
        }
        if (tokener.nextClean() != 0) {
            throw new Exception("Unexpected trailing content after response JSON");
        }
        JSONObject root = (JSONObject) rootValue;
        Object policyValue = root.opt("policy");
        if (!(policyValue instanceof JSONObject)) {
            throw new Exception("Response is missing policy object");
        }
        return parse(((JSONObject) policyValue).toString());
    }

    /**
     * Evaluate one explicit lab sample. Returns exactly one of:
     * paused, blocked, limited, unavailable, allowed.
     */
    public String evaluate(String service, String kind, boolean signal, int hour) {
        if (service == null || !services.containsKey(service)) {
            throw new IllegalArgumentException("Unknown service id");
        }
        if (!isOneOf(kind, KINDS)) {
            throw new IllegalArgumentException("Unknown content kind");
        }
        if (hour < 0 || hour > 23) {
            throw new IllegalArgumentException("hour must be an integer from 0 to 23");
        }

        if (downtimeEnabled && isBedtimeActive(hour)) {
            return "paused";
        }
        String rule = services.get(service);
        if ("block".equals(rule)) {
            return "blocked";
        }
        if ("limit".equals(rule) && "short".equals(kind)) {
            return signal ? "limited" : "unavailable";
        }
        return "allowed";
    }

    private boolean isBedtimeActive(int hour) {
        if (startHour < endHour) {
            return hour >= startHour && hour < endHour;
        }
        // Overnight window [startHour, 24) U [0, endHour).
        return hour >= startHour || hour < endHour;
    }

    /**
     * Strict JSON structure pass: rejects duplicate object keys and non-standard JSON tokens.
     * Keeps numeric values untouched as text so org.json can parse them without coercion.
     */
    private static void rejectDuplicateKeys(String json) throws Exception {
        int[] pos = {0};
        skipWhitespace(json, pos);
        scanValue(json, pos);
        skipWhitespace(json, pos);
        if (pos[0] != json.length()) {
            throw new Exception("Unexpected trailing content after policy JSON");
        }
    }

    private static void scanValue(String json, int[] pos) throws Exception {
        if (pos[0] >= json.length()) {
            throw new Exception("Unexpected end of policy JSON");
        }
        char c = json.charAt(pos[0]);
        if (c == '{') {
            scanObject(json, pos);
        } else if (c == '[') {
            scanArray(json, pos);
        } else if (c == '"') {
            scanString(json, pos);
        } else if (c == '-' || (c >= '0' && c <= '9')) {
            scanNumber(json, pos);
        } else if (c == 't' && json.startsWith("true", pos[0])) {
            pos[0] += 4;
        } else if (c == 'f' && json.startsWith("false", pos[0])) {
            pos[0] += 5;
        } else if (c == 'n' && json.startsWith("null", pos[0])) {
            pos[0] += 4;
        } else {
            throw new Exception("Invalid JSON value at character " + pos[0]);
        }
    }

    private static void scanObject(String json, int[] pos) throws Exception {
        pos[0]++;
        skipWhitespace(json, pos);
        if (pos[0] < json.length() && json.charAt(pos[0]) == '}') {
            pos[0]++;
            return;
        }
        Set<String> seen = new HashSet<>();
        while (true) {
            skipWhitespace(json, pos);
            if (pos[0] >= json.length() || json.charAt(pos[0]) != '"') {
                throw new Exception("Expected JSON object key at character " + pos[0]);
            }
            String key = scanString(json, pos);
            if (!seen.add(key)) {
                throw new Exception("Duplicate JSON field: " + key);
            }
            skipWhitespace(json, pos);
            if (pos[0] >= json.length() || json.charAt(pos[0]) != ':') {
                throw new Exception("Expected ':' after field " + key);
            }
            pos[0]++;
            skipWhitespace(json, pos);
            scanValue(json, pos);
            skipWhitespace(json, pos);
            if (pos[0] >= json.length()) {
                throw new Exception("Unexpected end of JSON object");
            }
            char next = json.charAt(pos[0]++);
            if (next == '}') {
                return;
            }
            if (next != ',') {
                throw new Exception("Expected ',' or '}' in JSON object at character "
                        + (pos[0] - 1));
            }
        }
    }

    private static void scanArray(String json, int[] pos) throws Exception {
        pos[0]++;
        skipWhitespace(json, pos);
        if (pos[0] < json.length() && json.charAt(pos[0]) == ']') {
            pos[0]++;
            return;
        }
        while (true) {
            skipWhitespace(json, pos);
            scanValue(json, pos);
            skipWhitespace(json, pos);
            if (pos[0] >= json.length()) {
                throw new Exception("Unexpected end of JSON array");
            }
            char next = json.charAt(pos[0]++);
            if (next == ']') {
                return;
            }
            if (next != ',') {
                throw new Exception("Expected ',' or ']' in JSON array at character "
                        + (pos[0] - 1));
            }
        }
    }

    private static String scanString(String json, int[] pos) throws Exception {
        if (json.charAt(pos[0]) != '"') {
            throw new Exception("Expected JSON string at character " + pos[0]);
        }
        pos[0]++;
        StringBuilder decoded = new StringBuilder();
        while (pos[0] < json.length()) {
            char c = json.charAt(pos[0]++);
            if (c == '"') {
                return decoded.toString();
            }
            if (c < 0x20) {
                throw new Exception("Control character in JSON string at character "
                        + (pos[0] - 1));
            }
            if (c != '\\') {
                decoded.append(c);
                continue;
            }
            if (pos[0] >= json.length()) {
                throw new Exception("Unterminated JSON string escape");
            }
            char escaped = json.charAt(pos[0]++);
            if (escaped == '"') {
                decoded.append('"');
            } else if (escaped == '\\') {
                decoded.append('\\');
            } else if (escaped == '/') {
                decoded.append('/');
            } else if (escaped == 'b') {
                decoded.append('\b');
            } else if (escaped == 'f') {
                decoded.append('\f');
            } else if (escaped == 'n') {
                decoded.append('\n');
            } else if (escaped == 'r') {
                decoded.append('\r');
            } else if (escaped == 't') {
                decoded.append('\t');
            } else if (escaped == 'u') {
                if (pos[0] + 4 > json.length()) {
                    throw new Exception("Incomplete JSON unicode escape");
                }
                int codePoint = 0;
                for (int index = 0; index < 4; index++) {
                    int digit = Character.digit(json.charAt(pos[0] + index), 16);
                    if (digit < 0) {
                        throw new Exception("Invalid JSON unicode escape at character "
                                + pos[0]);
                    }
                    codePoint = (codePoint * 16) + digit;
                }
                decoded.append((char) codePoint);
                pos[0] += 4;
            } else {
                throw new Exception("Invalid JSON string escape at character "
                        + (pos[0] - 1));
            }
        }
        throw new Exception("Unterminated JSON string");
    }

    private static void scanNumber(String json, int[] pos) throws Exception {
        if (json.charAt(pos[0]) == '-') {
            pos[0]++;
        }
        if (pos[0] >= json.length()) {
            throw new Exception("Invalid JSON number");
        }
        char first = json.charAt(pos[0]);
        if (first == '0') {
            pos[0]++;
        } else if (first >= '1' && first <= '9') {
            pos[0]++;
            while (pos[0] < json.length() && isDigit(json.charAt(pos[0]))) {
                pos[0]++;
            }
        } else {
            throw new Exception("Invalid JSON number at character " + pos[0]);
        }
        if (pos[0] < json.length() && json.charAt(pos[0]) == '.') {
            pos[0]++;
            if (pos[0] >= json.length() || !isDigit(json.charAt(pos[0]))) {
                throw new Exception("Invalid JSON number fraction");
            }
            while (pos[0] < json.length() && isDigit(json.charAt(pos[0]))) {
                pos[0]++;
            }
        }
        if (pos[0] < json.length()
                && (json.charAt(pos[0]) == 'e' || json.charAt(pos[0]) == 'E')) {
            pos[0]++;
            if (pos[0] < json.length()
                    && (json.charAt(pos[0]) == '+' || json.charAt(pos[0]) == '-')) {
                pos[0]++;
            }
            if (pos[0] >= json.length() || !isDigit(json.charAt(pos[0]))) {
                throw new Exception("Invalid JSON number exponent");
            }
            while (pos[0] < json.length() && isDigit(json.charAt(pos[0]))) {
                pos[0]++;
            }
        }
    }

    private static boolean isDigit(char c) {
        return c >= '0' && c <= '9';
    }

    private static void skipWhitespace(String json, int[] pos) {
        while (pos[0] < json.length()) {
            char c = json.charAt(pos[0]);
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                pos[0]++;
            } else {
                return;
            }
        }
    }

    private static void requireExactKeys(JSONObject object, String[] required,
                                         String context) throws Exception {
        Iterator<String> keys = object.keys();
        int seen = 0;
        while (keys.hasNext()) {
            String key = keys.next();
            boolean known = false;
            for (String allowedKey : required) {
                if (allowedKey.equals(key)) {
                    known = true;
                    break;
                }
            }
            if (!known) {
                throw new Exception(context + " has unexpected field: " + key);
            }
            seen++;
        }
        for (String requiredKey : required) {
            if (!object.has(requiredKey)) {
                throw new Exception(context + " is missing required field: " + requiredKey);
            }
        }
        if (seen != required.length) {
            throw new Exception(context + " must have exactly " + required.length + " fields");
        }
    }

    private static String requireString(JSONObject object, String key,
                                        String context) throws Exception {
        Object value = object.opt(key);
        if (!(value instanceof String)) {
            throw new Exception(context + "." + key + " must be a string");
        }
        return (String) value;
    }

    private static int requireInt(JSONObject object, String key,
                                  String context) throws Exception {
        Object value = object.opt(key);
        if (!(value instanceof Integer) && !(value instanceof Long)) {
            throw new Exception(context + "." + key + " must be an integer");
        }
        long longValue = ((Number) value).longValue();
        if (longValue < Integer.MIN_VALUE || longValue > Integer.MAX_VALUE) {
            throw new Exception(context + "." + key + " is out of integer range");
        }
        return (int) longValue;
    }

    private static boolean requireBoolean(JSONObject object, String key,
                                          String context) throws Exception {
        Object value = object.opt(key);
        if (!(value instanceof Boolean)) {
            throw new Exception(context + "." + key + " must be a boolean");
        }
        return ((Boolean) value).booleanValue();
    }

    private static boolean isOneOf(String value, String[] allowed) {
        if (value == null) {
            return false;
        }
        for (String item : allowed) {
            if (item.equals(value)) {
                return true;
            }
        }
        return false;
    }
}
