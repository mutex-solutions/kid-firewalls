package org.kidfw.lab;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import android.content.Context;

import androidx.test.platform.app.InstrumentationRegistry;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.BeforeClass;
import org.junit.Test;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Set;

/**
 * Instrumented JUnit4 tests for the FamilyPolicy engine used by MainActivity
 * (Android package org.kidfw.lab, Java, min API 29).
 *
 * Shared interface under test:
 *   public final class FamilyPolicy {
 *     public static FamilyPolicy parse(String json) throws Exception;
 *     public int revision;
 *     public String evaluate(String service, String kind, boolean signal, int hour);
 *   }
 *
 * Result vocabulary, exactly one string, priority order:
 *   paused -> blocked -> limited -> unavailable -> allowed
 *
 * Fixtures are read at runtime with the correct Context for each:
 *   family-policy.json  app asset             target context
 *   cases.json          instrumentation asset instrumentation context
 */
public class FamilyPolicyTest {

    private static final String[] SERVICES = {"facebook", "instagram", "youtube", "zalo", "tiktok"};
    private static final String[] KINDS = {"short", "ordinary", "chat", "call"};
    private static final String[] RESULTS = {"paused", "blocked", "limited", "unavailable", "allowed"};
    /** cases.json is the full cross product: 5 services x 4 kinds x 2 signals x 24 hours. */
    private static final int CASE_COUNT = 960;

    // Synthetic probes for parser and boundary tests only. Deliberately
    // different from the bundled asset; every evaluation loop uses the real
    // file, never duplicated fixture constants.
    private static final String SERVICES_JSON =
            "\"facebook\":\"allow\",\"instagram\":\"limit\",\"youtube\":\"block\",\"zalo\":\"allow\",\"tiktok\":\"limit\"";
    private static final String SERVICES_PART = "\"services\":{" + SERVICES_JSON + "}";
    private static final String CONTROL = "{\"schema\":\"kidfw.lab/1\",\"revision\":3,"
            + "\"startHour\":22,\"endHour\":5,\"downtimeEnabled\":false,"
            + SERVICES_PART + "}";
    private static final String PROBE = "{\"schema\":\"kidfw.lab/1\",\"revision\":5,"
            + "\"startHour\":22,\"endHour\":6,\"downtimeEnabled\":true,"
            + "\"services\":{\"facebook\":\"block\",\"instagram\":\"allow\","
            + "\"youtube\":\"limit\",\"zalo\":\"block\",\"tiktok\":\"allow\"}}";
    private static final String PROBE_DISABLED = "{\"schema\":\"kidfw.lab/1\",\"revision\":6,"
            + "\"startHour\":22,\"endHour\":6,\"downtimeEnabled\":false,"
            + "\"services\":{\"facebook\":\"block\",\"instagram\":\"allow\","
            + "\"youtube\":\"limit\",\"zalo\":\"block\",\"tiktok\":\"allow\"}}";
    /** Hours active for PROBE and PROBE_DISABLED: window 22..6 across midnight. */
    private static final Set<Integer> PROBE_ACTIVE_HOURS =
            new HashSet<Integer>(Arrays.asList(22, 23, 0, 1, 2, 3, 4, 5));

    // Shared state loaded once from the real fixtures.
    private static FamilyPolicy policy;
    private static JSONObject policyDoc;
    private static JSONObject servicesDoc;
    private static JSONArray cases;
    private static boolean downtimeEnabled;
    private static int startHour;
    private static int endHour;

    @BeforeClass
    public static void loadFixtures() throws Exception {
        // Registry calls are inlined directly; this file declares no
        // standalone Instrumentation type.
        Context appContext = InstrumentationRegistry.getInstrumentation().getTargetContext(); // app under test
        Context testContext = InstrumentationRegistry.getInstrumentation().getContext();      // instrumentation APK
        String policyJson = readAsset(appContext, "family-policy.json");
        policyDoc = new JSONObject(policyJson);
        servicesDoc = policyDoc.getJSONObject("services");
        policy = FamilyPolicy.parse(policyJson);
        assertNotNull("FamilyPolicy.parse must return an instance for the bundled fixture", policy);
        downtimeEnabled = policyDoc.getBoolean("downtimeEnabled");
        startHour = policyDoc.getInt("startHour");
        endHour = policyDoc.getInt("endHour");
        cases = new JSONArray(readAsset(testContext, "cases.json"));
    }

    // ---------------------------------------------------------------- tests

    @Test
    public void bundledFixtureSchemaIsStrict() throws Exception {
        assertEquals("kidfw.lab/1", policyDoc.getString("schema"));
        assertEquals(setOf("schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"),
                keysOf(policyDoc));
        assertTrue("revision must be an integer, no type coercion",
                policyDoc.get("revision") instanceof Integer);
        int revision = policyDoc.getInt("revision");
        assertTrue("revision must be positive", revision >= 1);
        assertEquals("engine must expose the fixture revision", revision, policy.revision);
        assertTrue("startHour must be an integer", policyDoc.get("startHour") instanceof Integer);
        assertTrue("endHour must be an integer", policyDoc.get("endHour") instanceof Integer);
        assertTrue("downtimeEnabled must be a boolean", policyDoc.get("downtimeEnabled") instanceof Boolean);
        int start = policyDoc.getInt("startHour");
        int end = policyDoc.getInt("endHour");
        assertTrue("startHour must be 0..23", start >= 0 && start <= 23);
        assertTrue("endHour must be 0..23", end >= 0 && end <= 23);
        assertTrue("startHour and endHour must differ", start != end);
        assertEquals("services must contain exactly the five known ids", 5, keysOf(servicesDoc).size());
        for (String service : SERVICES) {
            String rule = servicesDoc.getString(service);
            assertTrue("rule for " + service + " must be allow|limit|block",
                    rule.equals("allow") || rule.equals("limit") || rule.equals("block"));
        }
    }

    @Test
    public void casesFileIsCompleteAndUnique() throws Exception {
        assertEquals("cases.json must contain exactly 960 items", CASE_COUNT, cases.length());
        Set<String> seen = new HashSet<String>();
        for (int i = 0; i < cases.length(); i++) {
            JSONObject c = cases.getJSONObject(i);
            assertEquals("case " + i + " must carry exactly the five schema keys",
                    setOf("service", "kind", "signal", "hour", "expected"), keysOf(c));
            String service = c.getString("service");
            assertTrue("unknown service in case " + i, contains(SERVICES, service));
            String kind = c.getString("kind");
            assertTrue("unknown kind in case " + i, contains(KINDS, kind));
            assertTrue("signal must be an explicit boolean in case " + i, c.get("signal") instanceof Boolean);
            assertTrue("hour must be an integer in case " + i, c.get("hour") instanceof Integer);
            int hour = c.getInt("hour");
            assertTrue("hour must be 0..23 in case " + i, hour >= 0 && hour <= 23);
            assertTrue("unknown expected result in case " + i, contains(RESULTS, c.getString("expected")));
            String key = service + "|" + kind + "|" + c.getBoolean("signal") + "|" + hour;
            assertTrue("duplicate case tuple at index " + i + ": " + key, seen.add(key));
        }
        assertEquals("tuple set must hold exactly 960 unique tuples", CASE_COUNT, seen.size());
        for (String service : SERVICES) {
            for (String kind : KINDS) {
                for (boolean signal : new boolean[]{false, true}) {
                    for (int hour = 0; hour < 24; hour++) {
                        assertTrue("missing case for " + service + "/" + kind + "/" + signal + "/" + hour,
                                seen.contains(service + "|" + kind + "|" + signal + "|" + hour));
                    }
                }
            }
        }
    }

    @Test
    public void everyCaseMatchesEngine() throws Exception {
        for (int i = 0; i < cases.length(); i++) {
            JSONObject c = cases.getJSONObject(i);
            String actual = policy.evaluate(c.getString("service"), c.getString("kind"),
                    c.getBoolean("signal"), c.getInt("hour"));
            assertEquals("engine mismatch at case " + i + " (" + c.getString("service") + "/"
                    + c.getString("kind") + "/" + c.getBoolean("signal") + "/" + c.getInt("hour") + ")",
                    c.getString("expected"), actual);
        }
    }

    @Test
    public void caseExpectationsMatchDocumentedSemantics() throws Exception {
        // Independent re-derivation of the priority order from the raw
        // fixture document, cross-checking the cases.json expectations.
        for (int i = 0; i < cases.length(); i++) {
            JSONObject c = cases.getJSONObject(i);
            String derived = specExpected(c.getString("service"), c.getString("kind"),
                    c.getBoolean("signal"), c.getInt("hour"));
            assertEquals("expectation drift at case " + i, derived, c.getString("expected"));
        }
    }

    @Test
    public void malformedSchemasAreRejectedStrictly() throws Exception {
        // Control: a valid synthetic policy must parse, so the rejection
        // loop below cannot pass vacuously.
        FamilyPolicy control = FamilyPolicy.parse(CONTROL);
        assertEquals(3, control.revision);

        List<String[]> rows = new ArrayList<String[]>();
        rows.add(new String[]{"empty", ""});
        rows.add(new String[]{"whitespace", "   "});
        rows.add(new String[]{"truncated", "{"});
        rows.add(new String[]{"json-null", "null"});
        rows.add(new String[]{"json-array", "[]"});
        rows.add(new String[]{"missing-schema", drop(CONTROL, "\"schema\":\"kidfw.lab/1\",")});
        rows.add(new String[]{"schema-wrong-version", mutate(CONTROL, "\"schema\":\"kidfw.lab/1\"", "\"schema\":\"kidfw.lab/2\"")});
        rows.add(new String[]{"schema-numeric", mutate(CONTROL, "\"schema\":\"kidfw.lab/1\"", "\"schema\":1")});
        rows.add(new String[]{"schema-case", mutate(CONTROL, "\"schema\":\"kidfw.lab/1\"", "\"schema\":\"KIDFW.LAB/1\"")});
        rows.add(new String[]{"missing-revision", drop(CONTROL, "\"revision\":3,")});
        rows.add(new String[]{"revision-zero", mutate(CONTROL, "\"revision\":3", "\"revision\":0")});
        rows.add(new String[]{"revision-negative", mutate(CONTROL, "\"revision\":3", "\"revision\":-2")});
        rows.add(new String[]{"revision-fractional", mutate(CONTROL, "\"revision\":3", "\"revision\":3.5")});
        rows.add(new String[]{"revision-string", mutate(CONTROL, "\"revision\":3", "\"revision\":\"3\"")});
        rows.add(new String[]{"revision-boolean", mutate(CONTROL, "\"revision\":3", "\"revision\":true")});
        rows.add(new String[]{"missing-startHour", drop(CONTROL, "\"startHour\":22,")});
        rows.add(new String[]{"startHour-negative", mutate(CONTROL, "\"startHour\":22", "\"startHour\":-1")});
        rows.add(new String[]{"startHour-out-of-range", mutate(CONTROL, "\"startHour\":22", "\"startHour\":24")});
        rows.add(new String[]{"startHour-fractional", mutate(CONTROL, "\"startHour\":22", "\"startHour\":22.0")});
        rows.add(new String[]{"startHour-string", mutate(CONTROL, "\"startHour\":22", "\"startHour\":\"22\"")});
        rows.add(new String[]{"missing-endHour", drop(CONTROL, "\"endHour\":5,")});
        rows.add(new String[]{"endHour-out-of-range", mutate(CONTROL, "\"endHour\":5", "\"endHour\":24")});
        rows.add(new String[]{"start-equals-end", mutate(CONTROL, "\"startHour\":22,\"endHour\":5", "\"startHour\":5,\"endHour\":5")});
        rows.add(new String[]{"missing-downtimeEnabled", drop(CONTROL, "\"downtimeEnabled\":false,")});
        rows.add(new String[]{"downtimeEnabled-string", mutate(CONTROL, "\"downtimeEnabled\":false", "\"downtimeEnabled\":\"false\"")});
        rows.add(new String[]{"downtimeEnabled-numeric", mutate(CONTROL, "\"downtimeEnabled\":false", "\"downtimeEnabled\":0")});
        rows.add(new String[]{"missing-services", drop(CONTROL, "," + SERVICES_PART)});
        rows.add(new String[]{"services-empty", mutate(CONTROL, SERVICES_PART, "\"services\":{}")});
        rows.add(new String[]{"services-missing-one", drop(CONTROL, ",\"zalo\":\"allow\"")});
        rows.add(new String[]{"services-extra-service", mutate(CONTROL, "\"tiktok\":\"limit\"", "\"tiktok\":\"limit\",\"snapchat\":\"allow\"")});
        rows.add(new String[]{"services-array", mutate(CONTROL, SERVICES_PART, "\"services\":[]")});
        rows.add(new String[]{"rule-uppercase", mutate(CONTROL, "\"instagram\":\"limit\"", "\"instagram\":\"ALLOW\"")});
        rows.add(new String[]{"rule-near-miss", mutate(CONTROL, "\"instagram\":\"limit\"", "\"instagram\":\"blocked\"")});
        rows.add(new String[]{"rule-numeric", mutate(CONTROL, "\"instagram\":\"limit\"", "\"instagram\":5")});
        rows.add(new String[]{"extra-top-level-field", mutate(CONTROL, "\"revision\":3,", "\"revision\":3,\"extra\":1,")});
        rows.add(new String[]{"trailing-garbage", CONTROL + " junk"});

        int rejected = 0;
        for (String[] row : rows) {
            String label = row[0];
            try {
                FamilyPolicy.parse(row[1]);
                fail("malformed input accepted: " + label);
            } catch (Exception expected) {
                assertNotNull("rejection must carry a clear message: " + label, expected.getMessage());
                rejected++;
            }
        }
        assertEquals("every malformed row must be rejected", rows.size(), rejected);

        // Non-destructive: the valid control still parses after all rejections.
        assertEquals(3, FamilyPolicy.parse(CONTROL).revision);
    }

    @Test
    public void revisionPositiveIntRangeIsEnforced() throws Exception {
        // Agreed portability range: revision is exposed as int, so the
        // maximum positive int must be accepted and exposed, and the next
        // value, which no longer fits an int, must be rejected strictly.
        String maxRevision = mutate(CONTROL, "\"revision\":3", "\"revision\":2147483647");
        FamilyPolicy upper = FamilyPolicy.parse(maxRevision);
        assertEquals("maximum int revision must be accepted", 2147483647, upper.revision);

        String overflow = mutate(CONTROL, "\"revision\":3", "\"revision\":2147483648");
        try {
            FamilyPolicy.parse(overflow);
            fail("revision 2147483648 is outside the int portability range and must be rejected");
        } catch (Exception expected) {
            assertNotNull("rejection must carry a clear message", expected.getMessage());
        }

        // Non-destructive: the control still parses after both probes.
        assertEquals(3, FamilyPolicy.parse(CONTROL).revision);
    }

    @Test
    public void midnightBoundaryIsExact() throws Exception {
        FamilyPolicy probe = FamilyPolicy.parse(PROBE); // window 22..6, enabled
        for (int hour = 0; hour < 24; hour++) {
            String allow = probe.evaluate("instagram", "short", true, hour);
            String block = probe.evaluate("facebook", "short", true, hour);
            assertEquals("allow-rule boundary at hour " + hour,
                    PROBE_ACTIVE_HOURS.contains(hour) ? "paused" : "allowed", allow);
            assertEquals("block-rule boundary at hour " + hour,
                    PROBE_ACTIVE_HOURS.contains(hour) ? "paused" : "blocked", block);
        }
        // Explicit hours around the midnight wrap.
        assertEquals("paused", probe.evaluate("instagram", "short", false, 22)); // start hour, explicit no signal
        assertFalse("not paused one hour before start", "paused".equals(probe.evaluate("instagram", "short", true, 21)));
        assertFalse("not paused at the end hour", "paused".equals(probe.evaluate("instagram", "short", true, 6)));

        // The bundled fixture must agree with its own window.
        for (int hour = 0; hour < 24; hour++) {
            String result = policy.evaluate("facebook", "short", true, hour);
            if (downtimeEnabled && isActiveBundled(hour)) {
                assertEquals("bundled fixture must be paused at hour " + hour, "paused", result);
            } else {
                assertFalse("bundled fixture paused outside its window at hour " + hour, "paused".equals(result));
            }
        }

        // A disabled bedtime never pauses.
        FamilyPolicy off = FamilyPolicy.parse(PROBE_DISABLED);
        for (int hour = 0; hour < 24; hour++) {
            for (String service : SERVICES) {
                assertFalse("disabled probe paused at hour " + hour,
                        "paused".equals(off.evaluate(service, "short", true, hour)));
            }
        }
    }

    @Test
    public void unknownSignalIsExplicitAndNeverFabricated() throws Exception {
        // Vendor apps have no measured signal: an explicit false must never
        // yield "limited", which requires the synthetic signal.
        for (String service : SERVICES) {
            for (String kind : KINDS) {
                for (int hour = 0; hour < 24; hour++) {
                    String result = policy.evaluate(service, kind, false, hour);
                    assertFalse("signal must not be fabricated for " + service + "/" + kind + "/" + hour,
                            "limited".equals(result));
                }
            }
        }
        FamilyPolicy probe = FamilyPolicy.parse(PROBE);
        // youtube is limit in the probe; hour 12 is outside the window 22..6.
        assertEquals("limit + short + signal", "limited", probe.evaluate("youtube", "short", true, 12));
        assertEquals("limit + short + no signal", "unavailable", probe.evaluate("youtube", "short", false, 12));
        // Bundled limit services behave the same outside the bedtime window.
        for (String service : SERVICES) {
            if (ruleOf(service).equals("limit")) {
                int hour = firstInactiveHour();
                assertEquals("limit + short + signal " + service, "limited", policy.evaluate(service, "short", true, hour));
                assertEquals("limit + short + no signal " + service, "unavailable", policy.evaluate(service, "short", false, hour));
            }
        }
    }

    @Test
    public void blockCoversAllKindsAndLimitPreservesOtherKinds() throws Exception {
        FamilyPolicy probe = FamilyPolicy.parse(PROBE);
        int hour = 12; // outside the probe window 22..6
        for (String service : new String[]{"facebook", "zalo"}) { // block rule
            for (String kind : KINDS) {
                for (boolean signal : new boolean[]{false, true}) {
                    assertEquals("block must apply to every kind " + service + "/" + kind,
                            "blocked", probe.evaluate(service, kind, signal, hour));
                }
            }
        }
        for (String service : new String[]{"instagram", "tiktok"}) { // allow rule
            for (String kind : KINDS) {
                for (boolean signal : new boolean[]{false, true}) {
                    assertEquals("allow must preserve every kind " + service + "/" + kind,
                            "allowed", probe.evaluate(service, kind, signal, hour));
                }
            }
        }
        for (String kind : KINDS) {
            if (kind.equals("short")) {
                continue;
            }
            for (boolean signal : new boolean[]{false, true}) {
                assertEquals("limit must preserve " + kind, "allowed", probe.evaluate("youtube", kind, signal, hour));
            }
        }
        // Same preservation against the bundled fixture, outside its window.
        int inactive = firstInactiveHour();
        for (String service : SERVICES) {
            String rule = ruleOf(service);
            for (String kind : KINDS) {
                for (boolean signal : new boolean[]{false, true}) {
                    if (rule.equals("allow") || (rule.equals("limit") && !kind.equals("short"))) {
                        assertEquals(service + "/" + kind + " must stay allowed",
                                "allowed", policy.evaluate(service, kind, signal, inactive));
                    }
                }
            }
        }
    }

    @Test
    public void evaluateIsDeterministicAndNonDestructive() throws Exception {
        int revisionBefore = policy.revision;
        for (int i = 0; i < cases.length(); i++) {
            JSONObject c = cases.getJSONObject(i);
            String service = c.getString("service");
            String kind = c.getString("kind");
            boolean signal = c.getBoolean("signal");
            int hour = c.getInt("hour");
            assertEquals("evaluate must be deterministic at case " + i,
                    policy.evaluate(service, kind, signal, hour),
                    policy.evaluate(service, kind, signal, hour));
        }
        assertEquals("evaluation must not mutate the parsed policy", revisionBefore, policy.revision);
    }

    // --------------------------------------------------------------- helpers

    /** Window is start..end over 0..23 with midnight wrap; start != end per schema. */
    private static boolean isActiveBundled(int hour) {
        if (startHour == endHour) {
            return false;
        }
        if (startHour < endHour) {
            return hour >= startHour && hour < endHour;
        }
        return hour >= startHour || hour < endHour;
    }

    /** Independent re-derivation of the priority order for cross-checks. */
    private static String specExpected(String service, String kind, boolean signal, int hour) {
        if (downtimeEnabled && isActiveBundled(hour)) {
            return "paused";
        }
        String rule = ruleOf(service);
        if (rule.equals("block")) {
            return "blocked";
        }
        if (rule.equals("limit") && kind.equals("short")) {
            return signal ? "limited" : "unavailable";
        }
        return "allowed";
    }

    private static String ruleOf(String service) {
        try {
            return servicesDoc.getString(service);
        } catch (org.json.JSONException cause) {
            throw new AssertionError(cause);
        }
    }

    private static int firstInactiveHour() {
        if (!downtimeEnabled) {
            return 0;
        }
        for (int hour = 0; hour < 24; hour++) {
            if (!isActiveBundled(hour)) {
                return hour;
            }
        }
        return 0; // unreachable: the window is always a proper subset of 0..23
    }

    private static String mutate(String base, String target, String replacement) {
        String out = base.replace(target, replacement);
        if (out.equals(base)) {
            fail("test bug: mutation target not found in control policy: " + target);
        }
        return out;
    }

    private static String drop(String base, String target) {
        return mutate(base, target, "");
    }

    private static Set<String> keysOf(JSONObject object) {
        Set<String> keys = new HashSet<String>();
        Iterator<String> it = object.keys();
        while (it.hasNext()) {
            keys.add(it.next());
        }
        return keys;
    }

    private static Set<String> setOf(String... items) {
        return new HashSet<String>(Arrays.asList(items));
    }

    private static boolean contains(String[] array, String value) {
        for (String item : array) {
            if (item.equals(value)) {
                return true;
            }
        }
        return false;
    }

    private static String readAsset(Context context, String name) throws Exception {
        InputStream in = context.getAssets().open(name);
        try {
            BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            StringBuilder text = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                text.append(line).append('\n');
            }
            return text.toString();
        } finally {
            in.close();
        }
    }
}
