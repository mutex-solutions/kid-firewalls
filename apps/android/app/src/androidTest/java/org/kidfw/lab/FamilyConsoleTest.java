package org.kidfw.lab;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import android.app.Activity;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.RadioButton;
import android.widget.Switch;
import android.widget.TextView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.platform.app.InstrumentationRegistry;

import org.json.JSONException;
import org.json.JSONObject;
import org.junit.Test;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/**
 * End-to-end Family Console UI sequence for MainActivity, driven by the
 * test-only loopback driver at 127.0.0.1:18746 (never product code).
 *
 * Sequence (fixed driver order): begin -> pair + ack rN -> publish rN+1 ->
 * sync -> rollback rN+2 -> sync -> console revoke -> sync shows Pairing
 * revoked -> fresh code again -> re-pair -> unpair -> done -> Stop / Reset.
 *
 * Threading rules honored here:
 * - All driver HTTP calls run on the instrumentation (test) thread only.
 * - All view lookups, clicks and text assertions run on the main thread via
 *   ActivityScenario.onActivity.
 * - Asynchronous UI outcomes (pair, sync, revoke, unpair) are awaited with
 *   bounded polling timeouts instead of fixed sleeps.
 *
 * Secret hygiene: the pairing code returned by the driver is entered into
 * the code field and nothing else. It is never logged, never attached, and
 * never included in assertion messages. The status text is always
 * free of tokens and codes, so last-observed status may appear in failures.
 *
 * View location: family controls are found by their stable lab tags
 * (family.code, family.pair, family.status, family.sync, family.unpair);
 * pre-existing baseline controls are found by their string resources. No
 * structural positions (sibling order, "status above controls") are assumed.
 */
public class FamilyConsoleTest {

    /** Test-only driver on loopback; absent from packaged clients. */
    private static final String DRIVER_URL = "http://127.0.0.1:18746/step";
    private static final int DRIVER_TIMEOUT_MS = 8000;
    /** Expect Synced status within 15s after pairing. */
    private static final long STATUS_TIMEOUT_MS = 15000L;
    private static final long UNPAIR_TIMEOUT_MS = 10000L;
    private static final long POLL_INTERVAL_MS = 250L;

    private static final String TAG_CODE = "family.code";
    private static final String TAG_PAIR = "family.pair";
    private static final String TAG_STATUS = "family.status";
    private static final String TAG_SYNC = "family.sync";
    private static final String TAG_UNPAIR = "family.unpair";

    /** Auto-sync protocol: stable lab tags for the auto-sync switch and the
     * last successful ACK time. */
    private static final String TAG_FAMILY_AUTO = "family.auto";
    private static final String TAG_FAMILY_LAST_SYNC = "family.lastSync";
    /** Request protocol: lab tags for the fixed-15-minute request button and
     * its status text. */
    private static final String TAG_FAMILY_REQUEST = "family.request";
    private static final String TAG_FAMILY_REQUEST_STATUS = "family.requestStatus";
    /** Timing budgets for the auto-sync checks. The driver `await` polls may
     * block up to 165s per step and only ever run on this instrumentation
     * (test) thread. */
    private static final long R7_AUTO_SYNC_TIMEOUT_MS = 30000L;
    private static final long R7_RECOVERED_TIMEOUT_MS = 35000L;
    private static final long R7_OFFLINE_TIMEOUT_MS = 45000L;
    private static final long R7_DRIVER_AWAIT_TIMEOUT_MS = 165000L;
    private static final long R7_DRIVER_POLL_INTERVAL_MS = 1000L;
    private static final long R7_NO_ACK_WAIT_MS = 7000L;

    @Test
    public void testFamilyRoundTrip() {
        try (ActivityScenario<MainActivity> scenario =
                     ActivityScenario.launch(MainActivity.class)) {
            runRoundTrip(scenario);
        }
    }

    /**
     * Standalone strict-parse checks for FamilyPolicy.parseEnvelope using the
     * bundled fixture asset wrapped in a realistic server-shaped pair/sync
     * response envelope: a valid envelope maps to revision 1, while duplicate
     * keys at the envelope top level, inside the policy object, and nested
     * inside policy.services are all rejected. Duplicate-key payloads are
     * built by raw-text surgery on the fixture because org.json cannot emit
     * duplicate keys. No pairing code, token, or invite ever appears here;
     * the token placeholder is synthetic and never leaves this test.
     */
    @Test
    public void testPolicyEnvelopeValidation() throws Exception {
        String fixture = readAsset(InstrumentationRegistry.getInstrumentation()
                .getTargetContext(), "family-policy.json");

        String validEnvelope = "{\"token\":\"synthetic-lab-token-placeholder\","
                + "\"label\":\"Pixel 3\",\"policy\":" + fixture + "}";
        FamilyPolicy parsed = FamilyPolicy.parseEnvelope(validEnvelope);
        assertNotNull("A valid envelope must parse", parsed);
        assertEquals("A valid envelope must map to revision 1", 1, parsed.revision);

        // Duplicate "policy" key at the envelope top level.
        String duplicatePolicyEnvelope = "{\"label\":\"Pixel 3\",\"policy\":"
                + fixture + ",\"policy\":" + fixture + "}";
        assertDuplicateFieldRejected(duplicatePolicyEnvelope, "policy");

        // Duplicate "revision" key inside the policy object, different values.
        String duplicateRevisionEnvelope = "{\"token\":\"synthetic-lab-token-placeholder\","
                + "\"label\":\"Pixel 3\",\"policy\":"
                + duplicateKeyPayload(fixture, "revision", "7") + "}";
        assertDuplicateFieldRejected(duplicateRevisionEnvelope, "revision");

        // Duplicate nested field inside policy.services, different values.
        String duplicateServiceEnvelope = "{\"token\":\"synthetic-lab-token-placeholder\","
                + "\"label\":\"Pixel 3\",\"policy\":"
                + duplicateKeyPayload(fixture, "facebook", "\"allow\"") + "}";
        assertDuplicateFieldRejected(duplicateServiceEnvelope, "facebook");
    }

    private static void assertDuplicateFieldRejected(String envelope, String expectedKey) {
        try {
            FamilyPolicy.parseEnvelope(envelope);
            fail("Envelope with duplicate field '" + expectedKey + "' must be rejected");
        } catch (Exception expected) {
            String message = expected.getMessage();
            // The rejection message from the strict scanner names only the
            // duplicate field key, so matching on it never echoes payloads.
            assertTrue("Rejection must identify the duplicate field: " + expectedKey,
                    message != null && message.contains("Duplicate")
                            && message.contains(expectedKey));
        }
    }

    private static String duplicateKeyPayload(String json, String key, String duplicateValue) {
        String anchor = "\"" + key + "\"";
        int index = json.indexOf(anchor);
        assertTrue("Fixture must contain field " + key, index >= 0);
        return json.substring(0, index + anchor.length())
                + ": " + duplicateValue + ", " + anchor
                + json.substring(index + anchor.length());
    }

    private static String readAsset(Context context, String name) throws Exception {
        InputStream input = context.getAssets().open(name);
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(input, StandardCharsets.UTF_8))) {
            StringBuilder text = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                text.append(line).append('\n');
            }
            return text.toString();
        }
    }

    private static void runRoundTrip(ActivityScenario<MainActivity> scenario) {
        final TextView[] resultView = new TextView[1];

        // Step 1: opt in, start the local preview, pick the fixed sample
        // (Facebook / short / signal on / hour 12) and prove the bundled
        // policy limits it. Selections are set before Pair.
        scenario.onActivity(activity -> {
            CheckBox consent = requireCheckBox(activity, R.string.consent_label);
            Button start = requireButton(activity, R.string.start_preview);
            consent.performClick();
            assertTrue("Consent opt-in must check the consent box", consent.isChecked());
            start.performClick();
            assertEquals("Preview controls must be visible after Start",
                    View.VISIBLE, requireButton(activity, R.string.evaluate_button).getVisibility());
            // Start resets the result view to the prompt; capture it now, before
            // any evaluation replaces the prompt text.
            resultView[0] = requireResultPromptView(activity);

            requireRadio(activity, R.string.service_facebook).performClick();
            requireRadio(activity, R.string.kind_short).performClick();
            requireSignal(activity).performClick();
            requireHourInput(activity).setText("12");
            requireButton(activity, R.string.evaluate_button).performClick();

            assertEquals("Bundled sample with signal on must be limited",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        // Step 2: driver begin, pair with the fresh code, then publish the
        // Facebook allow change and sync it.
        JSONObject begin = driverStep("begin");
        final String label = requireNonEmptyField(begin, "label");
        final String inviteCode = requireNonEmptyField(begin, "code");
        final int revisionFirst = requireRevision(begin);

        scenario.onActivity(activity -> {
            requireTaggedEditText(activity, TAG_CODE).setText(inviteCode);
            Button pair = requireTaggedButton(activity, TAG_PAIR);
            assertTrue("Pair must be enabled once a code is entered", pair.isEnabled());
            pair.performClick();
        });

        awaitExactStatus(scenario, syncedStatus(label, revisionFirst));

        JSONObject publish = driverStep("publish");
        final int revisionAllowed = requireRevision(publish);
        clickSync(scenario);
        awaitExactStatus(scenario, syncedStatus(label, revisionAllowed));

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Published allow policy must allow the same sample",
                    expectedResultFirstLine(activity, "allowed"),
                    resultFirstLine(resultView[0]));
        });

        // Step 3: rollback restores the limit as a NEW revision; sync it.
        JSONObject rollback = driverStep("rollback");
        final int revisionRolledBack = requireRevision(rollback);
        clickSync(scenario);
        awaitExactStatus(scenario, syncedStatus(label, revisionRolledBack));

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Rolled-back policy must limit the same sample again",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        // Step 4: console revoke. The next Sync now reports Pairing revoked,
        // Sync must not stay active, and the preview falls back to the
        // bundled sample (a lab decision only, not an enforcement claim).
        JSONObject revoke = driverStep("revoke");
        assertTrue("Test driver revoke step did not report ok",
                revoke.optBoolean("ok", false));
        clickSync(scenario);
        awaitStatusContains(scenario, "Pairing revoked");

        scenario.onActivity(activity -> {
            Button sync = requireTaggedButton(activity, TAG_SYNC);
            assertTrue("Sync must not stay active after revoke",
                    !sync.isEnabled() || sync.getVisibility() != View.VISIBLE);
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Revoked pairing must fall back to the bundled limited sample",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        // Step 5: fresh code at the current revision, re-pair, verify
        // synced, then Unpair and wait for the paired controls to go away.
        JSONObject again = driverStep("again");
        final String labelAgain = requireNonEmptyField(again, "label");
        final String inviteCodeAgain = requireNonEmptyField(again, "code");
        final int revisionAgain = requireRevision(again);

        scenario.onActivity(activity -> {
            requireTaggedEditText(activity, TAG_CODE).setText(inviteCodeAgain);
            Button pair = requireTaggedButton(activity, TAG_PAIR);
            assertTrue("Pair must be available again after revoke", pair.isEnabled());
            pair.performClick();
        });

        awaitExactStatus(scenario, syncedStatus(labelAgain, revisionAgain));

        scenario.onActivity(activity -> {
            Button unpair = requireTaggedButton(activity, TAG_UNPAIR);
            assertTrue("Unpair must be enabled while synced", unpair.isEnabled());
            unpair.performClick();
        });

        awaitPairedControlsInactive(scenario);

        // Step 6: driver confirms unpair/revocation, then Stop / Reset must
        // turn consent off.
        JSONObject done = driverStep("done");
        assertTrue("Test driver done step did not report ok",
                done.optBoolean("ok", false));

        scenario.onActivity(activity -> {
            CheckBox consent = requireCheckBox(activity, R.string.consent_label);
            Button start = requireButton(activity, R.string.start_preview);
            Button stop = requireButton(activity, R.string.stop_reset);
            stop.performClick();
            assertFalse("Stop / Reset must revoke consent", consent.isChecked());
            assertFalse("Stop / Reset must disable start", start.isEnabled());
            assertTrue("Stop / Reset must remain available", stop.isEnabled());
        });
    }

    // ---- Test driver (test thread only, loopback :18746) ------------------

    private static JSONObject driverStep(String stepName) {
        HttpURLConnection connection = null;
        try {
            URL url = new URL(DRIVER_URL);
            // Same explicit no-proxy transport as the app client:
            // loopback lab traffic must never go through a proxy.
            connection = (HttpURLConnection) url.openConnection(Proxy.NO_PROXY);
            connection.setRequestMethod("POST");
            connection.setConnectTimeout(DRIVER_TIMEOUT_MS);
            connection.setReadTimeout(DRIVER_TIMEOUT_MS);
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            byte[] payload = ("{\"step\":\"" + stepName + "\"}")
                    .getBytes(StandardCharsets.UTF_8);
            connection.setFixedLengthStreamingMode(payload.length);
            try (OutputStream out = connection.getOutputStream()) {
                out.write(payload);
            }

            int status = connection.getResponseCode();
            if (status != 200) {
                String detail = readBody(
                        status >= 400 ? connection.getErrorStream() : connection.getInputStream());
                if (detail.length() > 160) {
                    detail = detail.substring(0, 160);
                }
                throw new AssertionError("Test driver step '" + stepName
                        + "' failed with HTTP " + status + ": " + detail);
            }
            String body = readBody(connection.getInputStream());
            try {
                return new JSONObject(body);
            } catch (JSONException error) {
                // Never embed the response body: it may carry the pairing code.
                throw new AssertionError("Test driver step '" + stepName
                        + "' returned malformed JSON");
            }
        } catch (IOException error) {
            throw new AssertionError("Test driver step '" + stepName
                    + "' could not reach the loopback fixture: "
                    + safeSocketReason(error));
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private static String readBody(InputStream stream) throws IOException {
        if (stream == null) {
            return "";
        }
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            StringBuilder text = new StringBuilder();
            char[] buffer = new char[1024];
            int read;
            while ((read = reader.read(buffer)) != -1) {
                text.append(buffer, 0, read);
            }
            return text.toString();
        }
    }

    /**
     * Sanitized diagnostics for loopback socket failures. Raw exception
     * messages are never echoed; only the top-level exception class name and
     * known errno / error-reason categories extracted from the exception
     * chain may appear in failures.
     */
    private static final String[] SAFE_REASON_CATEGORIES = {
            "ECONNRESET", "ECONNREFUSED", "ECONNABORTED", "EPIPE",
            "EPERM", "EACCES", "ENETUNREACH", "EHOSTUNREACH", "ENETDOWN",
            "Connection reset", "Connection refused", "Connection aborted",
            "Broken pipe", "Unexpected end of stream",
            "Network is unreachable", "Permission denied",
            "Operation not permitted", "No route to host",
            "timeout", "timed out", "proxy"
    };

    private static String safeSocketReason(IOException error) {
        String topLevelClass = error.getClass().getSimpleName();
        StringBuilder chain = new StringBuilder();
        Throwable current = error;
        int depth = 0;
        while (current != null && depth < 4) {
            chain.append(current.getClass().getSimpleName()).append(' ');
            String message = current.getMessage();
            if (message != null) {
                chain.append(message).append(' ');
            }
            current = current.getCause();
            depth++;
        }
        String normalized = chain.toString().toLowerCase(Locale.US);
        StringBuilder matched = new StringBuilder();
        for (String category : SAFE_REASON_CATEGORIES) {
            if (normalized.contains(category.toLowerCase(Locale.US))) {
                if (matched.length() > 0) {
                    matched.append("; ");
                }
                matched.append(category);
            }
        }
        if (matched.length() == 0) {
            return topLevelClass + " (unclassified loopback socket error)";
        }
        return topLevelClass + " [" + matched + "]";
    }

    private static String requireNonEmptyField(JSONObject json, String field) {
        String value = json.optString(field);
        if (value.isEmpty()) {
            throw new AssertionError("Test driver response is missing field: " + field);
        }
        return value;
    }

    private static int requireRevision(JSONObject json) {
        int revision = json.optInt("revision", -1);
        if (revision < 1) {
            throw new AssertionError("Test driver response is missing a positive revision");
        }
        return revision;
    }

    // ---- Async UI waits (poll on the test thread) ------------------------

    private static String syncedStatus(String label, int revision) {
        return "Synced: " + label + " \u00B7 r" + revision;
    }

    private static void awaitExactStatus(ActivityScenario<MainActivity> scenario,
                                         String expected) {
        awaitStatus(scenario, expected, true);
    }

    private static void awaitStatusContains(ActivityScenario<MainActivity> scenario,
                                            String needle) {
        awaitStatus(scenario, needle, false);
    }

    private static void awaitStatus(ActivityScenario<MainActivity> scenario,
                                    String expected, boolean exact) {
        long deadline = SystemClock.uptimeMillis() + STATUS_TIMEOUT_MS;
        String last = "";
        while (SystemClock.uptimeMillis() < deadline) {
            final String[] holder = new String[1];
            scenario.onActivity(activity ->
                    holder[0] = requireTaggedTextView(activity, TAG_STATUS).getText().toString());
            last = holder[0];
            if (exact ? expected.equals(last) : last.contains(expected)) {
                return;
            }
            sleepForPolling();
        }
        // family.status is always free of codes and tokens.
        fail("family.status did not " + (exact ? "equal" : "contain")
                + " the expected text within " + (STATUS_TIMEOUT_MS / 1000)
                + "s; last observed: " + last);
    }

    private static void clickSync(ActivityScenario<MainActivity> scenario) {
        scenario.onActivity(activity -> {
            Button sync = requireTaggedButton(activity, TAG_SYNC);
            assertTrue("Sync now must be enabled while synced", sync.isEnabled());
            sync.performClick();
        });
    }

    private static void awaitPairedControlsInactive(ActivityScenario<MainActivity> scenario) {
        long deadline = SystemClock.uptimeMillis() + UNPAIR_TIMEOUT_MS;
        while (SystemClock.uptimeMillis() < deadline) {
            final boolean[] inactive = new boolean[1];
            scenario.onActivity(activity -> {
                Button sync = requireTaggedButton(activity, TAG_SYNC);
                Button unpair = requireTaggedButton(activity, TAG_UNPAIR);
                inactive[0] = isInactive(sync) && isInactive(unpair);
            });
            if (inactive[0]) {
                return;
            }
            sleepForPolling();
        }
        fail("Family sync/unpair controls did not become disabled or hidden after Unpair within "
                + (UNPAIR_TIMEOUT_MS / 1000) + "s");
    }

    private static boolean isInactive(View view) {
        return !view.isEnabled() || view.getVisibility() != View.VISIBLE;
    }

    private static void sleepForPolling() {
        try {
            Thread.sleep(POLL_INTERVAL_MS);
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            throw new AssertionError("Interrupted while waiting for the family console UI");
        }
    }

    // ---- Result line helpers (resource-driven, no position assumptions) ---

    private static String expectedResultFirstLine(Activity activity, String status) {
        String sample = activity.getString(R.string.result_format, status, "");
        int newline = sample.indexOf('\n');
        return newline >= 0 ? sample.substring(0, newline) : sample;
    }

    private static String resultFirstLine(TextView result) {
        String text = result.getText().toString();
        int newline = text.indexOf('\n');
        return newline >= 0 ? text.substring(0, newline) : text;
    }

    // ---- View lookup by lab tag ------------------------------------------

    private static View requireTaggedView(Activity activity, String tag) {
        View found = findByTag(activity.findViewById(android.R.id.content), tag);
        assertNotNull("Missing view with lab tag: " + tag, found);
        return found;
    }

    private static Button requireTaggedButton(Activity activity, String tag) {
        View view = requireTaggedView(activity, tag);
        assertTrue("Expected Button for lab tag: " + tag, view instanceof Button);
        return (Button) view;
    }

    private static EditText requireTaggedEditText(Activity activity, String tag) {
        View view = requireTaggedView(activity, tag);
        assertTrue("Expected EditText for lab tag: " + tag, view instanceof EditText);
        return (EditText) view;
    }

    private static TextView requireTaggedTextView(Activity activity, String tag) {
        View view = requireTaggedView(activity, tag);
        assertTrue("Expected TextView for lab tag: " + tag, view instanceof TextView);
        return (TextView) view;
    }

    private static View findByTag(View root, String tag) {
        if (tag.equals(root.getTag())) {
            return root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int index = 0; index < group.getChildCount(); index++) {
                View found = findByTag(group.getChildAt(index), tag);
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    // ---- View lookup by string resource (baseline controls) ---------------

    private static View requireByText(Activity activity, int textResource) {
        String label = activity.getString(textResource);
        View found = findByText(activity.findViewById(android.R.id.content), label);
        assertNotNull("Missing view with text: " + label, found);
        return found;
    }

    private static View findByText(View root, String label) {
        if (root instanceof TextView) {
            CharSequence text = ((TextView) root).getText();
            if (text != null && label.equalsIgnoreCase(text.toString().trim())) {
                return root;
            }
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int index = 0; index < group.getChildCount(); index++) {
                View found = findByText(group.getChildAt(index), label);
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static CheckBox requireCheckBox(Activity activity, int textResource) {
        View view = requireByText(activity, textResource);
        assertTrue("Expected CheckBox for " + activity.getString(textResource),
                view instanceof CheckBox);
        return (CheckBox) view;
    }

    private static Button requireButton(Activity activity, int textResource) {
        View view = requireByText(activity, textResource);
        assertTrue("Expected Button for " + activity.getString(textResource),
                view instanceof Button);
        return (Button) view;
    }

    private static RadioButton requireRadio(Activity activity, int textResource) {
        View view = requireByText(activity, textResource);
        assertTrue("Expected RadioButton for " + activity.getString(textResource),
                view instanceof RadioButton);
        return (RadioButton) view;
    }

    private static Switch requireSignal(Activity activity) {
        View view = requireByText(activity, R.string.signal_label);
        assertTrue("Expected Switch for signal label", view instanceof Switch);
        return (Switch) view;
    }

    private static EditText requireHourInput(Activity activity) {
        String hint = activity.getString(R.string.hour_hint);
        EditText found = findHourInput(activity.findViewById(android.R.id.content), hint);
        assertNotNull("Missing hour EditText with hint: " + hint, found);
        return found;
    }

    private static EditText findHourInput(View root, String hint) {
        if (root instanceof EditText) {
            CharSequence current = ((EditText) root).getHint();
            if (current != null && hint.contentEquals(current)) {
                return (EditText) root;
            }
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int index = 0; index < group.getChildCount(); index++) {
                EditText found = findHourInput(group.getChildAt(index), hint);
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static TextView requireResultPromptView(Activity activity) {
        View found = requireByText(activity, R.string.result_prompt);
        assertTrue("Expected TextView for result prompt", found instanceof TextView);
        return (TextView) found;
    }

    // ---- Auto-sync protocol -------------------------------------------------

    /**
     * End-to-end auto-sync sequence. Fixed driver stage order:
     * begin -> ready -> await/allowed -> await/restored -> offline ->
     * await/recovered -> await/done, then Stop / Reset.
     *
     * Threading: every driver HTTP call (including the bounded 165s
     * `await` polls) runs on this instrumentation (test) thread only, never
     * on the UI thread; every view lookup, click and text read runs on the
     * activity thread through the scenario, and the app stays in the
     * foreground for the whole sequence.
     *
     * User opt-in is explicit OFF -> ON -> OFF: the switch defaults to OFF
     * after pairing, is turned ON only by this test, and is turned OFF again
     * before the final step.
     *
     * Secret hygiene: the pairing code is entered into the code field and
     * never logged, asserted on, or captured; the optional evidence
     * screenshot clears the code field before anything is drawn. The
     * family.status text is always free of codes and tokens, so it may
     * appear in failure messages.
     */
    @Test
    public void testR7AutoSync() {
        try (ActivityScenario<MainActivity> scenario =
                     ActivityScenario.launch(MainActivity.class)) {
            runR7AutoSync(scenario);
        }
    }

    private static void runR7AutoSync(ActivityScenario<MainActivity> scenario) {
        final TextView[] resultView = new TextView[1];

        // Step 1: consent + Start and the fixed sample selections
        // (Facebook / short / signal on / hour 12). Pairing then pulls the
        // first policy in; auto-sync must default to OFF and the first
        // successful ACK must already be reflected in family.lastSync.
        scenario.onActivity(activity -> {
            CheckBox consent = requireCheckBox(activity, R.string.consent_label);
            Button start = requireButton(activity, R.string.start_preview);
            consent.performClick();
            assertTrue("Consent opt-in must check the consent box", consent.isChecked());
            start.performClick();
            assertEquals("Preview controls must be visible after Start",
                    View.VISIBLE, requireButton(activity, R.string.evaluate_button).getVisibility());
            // Start resets the result view to the prompt; capture it now,
            // before any evaluation replaces the prompt text.
            resultView[0] = requireResultPromptView(activity);

            requireRadio(activity, R.string.service_facebook).performClick();
            requireRadio(activity, R.string.kind_short).performClick();
            requireSignal(activity).performClick();
            requireHourInput(activity).setText("12");
        });

        JSONObject begin = driverStep("begin");
        final String label = requireNonEmptyField(begin, "label");
        final String inviteCode = requireNonEmptyField(begin, "code");
        final int revisionInitial = requireRevision(begin);

        scenario.onActivity(activity -> {
            requireTaggedEditText(activity, TAG_CODE).setText(inviteCode);
            Button pair = requireTaggedButton(activity, TAG_PAIR);
            assertTrue("Pair must be enabled once a code is entered", pair.isEnabled());
            pair.performClick();
        });

        awaitExactStatus(scenario, syncedStatus(label, revisionInitial));

        // Auto-sync is OFF by default and only available after pairing.
        final boolean[] autoStartsOff = new boolean[1];
        scenario.onActivity(activity -> {
            CompoundButton auto = requireTaggedCompoundButton(activity, TAG_FAMILY_AUTO);
            autoStartsOff[0] = !auto.isChecked();
        });
        assertTrue("Auto-sync must default to OFF after pairing", autoStartsOff[0]);

        // The first successful ACK must already show a real last sync time.
        scenario.onActivity(activity -> assertLastSyncRecorded(activity));

        // The bundled policy limits the sample; evaluate manually.
        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Bundled sample with signal on must be limited",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        // Explicit user opt-in: auto ON. The app stays in the foreground for
        // every remaining step.
        scenario.onActivity(activity -> {
            CompoundButton auto = requireTaggedCompoundButton(activity, TAG_FAMILY_AUTO);
            auto.performClick();
            assertTrue("Auto-sync must be ON after the explicit opt-in", auto.isChecked());
        });

        // Step 2: driver ready barrier, then await the published allow
        // revision. No manual Sync now: auto-sync must pull the new revision
        // in by itself and the sample must evaluate as allowed.
        JSONObject ready = driverStep("ready");
        assertTrue("Test driver ready step did not report ok", ready.optBoolean("ok", false));

        int revisionAllowed = awaitDriverRevision(0);
        awaitStatusWithin(scenario, syncedStatus(label, revisionAllowed), true,
                R7_AUTO_SYNC_TIMEOUT_MS);

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Published allow policy must allow the same sample",
                    expectedResultFirstLine(activity, "allowed"),
                    resultFirstLine(resultView[0]));
        });
        captureScreenshotIfSafe(scenario);

        JSONObject allowed = driverStep("allowed");
        assertTrue("Test driver allowed step did not report ok", allowed.optBoolean("ok", false));

        // Step 3: the restore target is a NEW version of the assigned
        // profile. Still no manual sync.
        int revisionRestored = awaitDriverRevision(revisionAllowed);
        awaitStatusWithin(scenario, syncedStatus(label, revisionRestored), true,
                R7_AUTO_SYNC_TIMEOUT_MS);

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Restored policy must limit the same sample again",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        JSONObject restored = driverStep("restored");
        assertTrue("Test driver restored step did not report ok", restored.optBoolean("ok", false));

        // Step 4: the console is stopped externally. A visible Offline text
        // must appear within 45s while the last successful sync stays shown
        // and the locally validated policy keeps limiting the sample.
        awaitOfflineTextVisible(scenario);

        scenario.onActivity(activity -> {
            assertLastSyncRecorded(activity);
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Locally validated policy must still limit while offline",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        JSONObject offline = driverStep("offline");
        assertTrue("Test driver offline step did not report ok", offline.optBoolean("ok", false));

        // The console restarts from SQLite with the same session and
        // publishes Allow again; auto-sync must recover within 35s.
        int revisionRecovered = awaitDriverRevision(revisionRestored);
        awaitStatusWithin(scenario, syncedStatus(label, revisionRecovered), true,
                R7_RECOVERED_TIMEOUT_MS);

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Re-published allow policy must allow the same sample",
                    expectedResultFirstLine(activity, "allowed"),
                    resultFirstLine(resultView[0]));
        });

        // Explicit user opt-out for the remaining steps.
        scenario.onActivity(activity -> {
            CompoundButton auto = requireTaggedCompoundButton(activity, TAG_FAMILY_AUTO);
            auto.performClick();
            assertFalse("Auto-sync must be OFF after the explicit opt-out", auto.isChecked());
        });

        JSONObject recovered = driverStep("recovered");
        assertTrue("Test driver recovered step did not report ok", recovered.optBoolean("ok", false));

        // Step 5: final Limit target. With auto OFF there must be no ACK:
        // after 7s the synced revision is unchanged and only an explicit
        // Sync now pulls the target in. Then Unpair and driver done.
        int revisionFinal = awaitDriverRevision(revisionRecovered);
        sleepFor(R7_NO_ACK_WAIT_MS);
        awaitExactStatus(scenario, syncedStatus(label, revisionRecovered));

        clickSync(scenario);
        awaitExactStatus(scenario, syncedStatus(label, revisionFinal));

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Final limit policy must limit the same sample",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        scenario.onActivity(activity -> {
            Button unpair = requireTaggedButton(activity, TAG_UNPAIR);
            assertTrue("Unpair must be enabled while synced", unpair.isEnabled());
            unpair.performClick();
        });

        awaitPairedControlsInactive(scenario);
        awaitAutoDisabledOrHidden(scenario);

        JSONObject done = driverStep("done");
        assertTrue("Test driver done step did not report ok", done.optBoolean("ok", false));

        scenario.onActivity(activity -> {
            CheckBox consent = requireCheckBox(activity, R.string.consent_label);
            Button start = requireButton(activity, R.string.start_preview);
            Button stop = requireButton(activity, R.string.stop_reset);
            stop.performClick();
            assertFalse("Stop / Reset must revoke consent", consent.isChecked());
            assertFalse("Stop / Reset must disable start", start.isEnabled());
            assertTrue("Stop / Reset must remain available", stop.isEnabled());
        });
    }

    /**
     * Polls the test driver `await` step about once per second, up to 165s,
     * strictly on this instrumentation (test) thread. Before the
     * coordinator releases the stage the driver answers
     * {"revision":0}; that zero is normal and must not be treated as an
     * error, so the field is read with optInt directly. The wait ends at
     * the first revision greater than minimumExclusive.
     */
    private static int awaitDriverRevision(int minimumExclusive) {
        long deadline = SystemClock.uptimeMillis() + R7_DRIVER_AWAIT_TIMEOUT_MS;
        while (SystemClock.uptimeMillis() < deadline) {
            int revision = driverStep("await").optInt("revision", 0);
            if (revision > minimumExclusive) {
                return revision;
            }
            sleepFor(R7_DRIVER_POLL_INTERVAL_MS);
        }
        throw new AssertionError("Test driver await did not report a revision greater than "
                + minimumExclusive + " within "
                + (R7_DRIVER_AWAIT_TIMEOUT_MS / 1000) + "s");
    }

    /**
     * Bounded family.status wait with an explicit timeout, for the auto-sync
     * timing budgets (30s auto-sync, 35s recovery). The family.status text is
     * always free of codes and tokens.
     */
    private static void awaitStatusWithin(ActivityScenario<MainActivity> scenario,
                                          String expected, boolean exact,
                                          long timeoutMs) {
        long deadline = SystemClock.uptimeMillis() + timeoutMs;
        String last = "";
        while (SystemClock.uptimeMillis() < deadline) {
            final String[] holder = new String[1];
            scenario.onActivity(activity ->
                    holder[0] = requireTaggedTextView(activity, TAG_STATUS).getText().toString());
            last = holder[0];
            if (exact ? expected.equals(last) : last.contains(expected)) {
                return;
            }
            sleepForPolling();
        }
        fail("family.status did not " + (exact ? "equal" : "contain")
                + " the expected text within " + (timeoutMs / 1000)
                + "s; last observed: " + last);
    }

    /**
     * Waits up to 45s until any view that is actually visible shows the word
     * Offline somewhere in its text (case-insensitive), matching the
     * status/detail transport-failure texts. Hidden text never counts.
     */
    private static void awaitOfflineTextVisible(ActivityScenario<MainActivity> scenario) {
        long deadline = SystemClock.uptimeMillis() + R7_OFFLINE_TIMEOUT_MS;
        while (SystemClock.uptimeMillis() < deadline) {
            final boolean[] visible = new boolean[1];
            scenario.onActivity(activity -> {
                visible[0] = visibleTextContains(
                        activity.findViewById(android.R.id.content), "offline");
            });
            if (visible[0]) {
                return;
            }
            sleepForPolling();
        }
        fail("No visible Offline text appeared within "
                + (R7_OFFLINE_TIMEOUT_MS / 1000) + "s");
    }

    /** Case-insensitive substring search over visible TextViews only. */
    private static boolean visibleTextContains(View root, String needleLower) {
        if (root.getVisibility() == View.VISIBLE && root.isShown()
                && root instanceof TextView) {
            CharSequence text = ((TextView) root).getText();
            if (text != null && text.toString().toLowerCase(Locale.US)
                    .contains(needleLower)) {
                return true;
            }
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int index = 0; index < group.getChildCount(); index++) {
                if (visibleTextContains(group.getChildAt(index), needleLower)) {
                    return true;
                }
            }
        }
        return false;
    }

    /** family.lastSync must show a real last successful ACK time. */
    private static void assertLastSyncRecorded(Activity activity) {
        String lastSync = requireTaggedTextView(activity, TAG_FAMILY_LAST_SYNC)
                .getText().toString();
        assertTrue("family.lastSync must start with the Last sync prefix",
                lastSync.startsWith("Last sync:"));
        assertFalse("family.lastSync must show the first successful ACK",
                lastSync.startsWith("Last sync: Never"));
    }

    /**
     * After Unpair the auto switch must no longer be usable: it may be
     * removed, disabled or hidden; all three count as satisfied.
     */
    private static void awaitAutoDisabledOrHidden(ActivityScenario<MainActivity> scenario) {
        long deadline = SystemClock.uptimeMillis() + UNPAIR_TIMEOUT_MS;
        while (SystemClock.uptimeMillis() < deadline) {
            final boolean[] satisfied = new boolean[1];
            scenario.onActivity(activity -> {
                View auto = findByTag(activity.findViewById(android.R.id.content),
                        TAG_FAMILY_AUTO);
                satisfied[0] = auto == null || isInactive(auto);
            });
            if (satisfied[0]) {
                return;
            }
            sleepForPolling();
        }
        fail("family.auto must be disabled or hidden after Unpair within "
                + (UNPAIR_TIMEOUT_MS / 1000) + "s");
    }

    private static CompoundButton requireTaggedCompoundButton(Activity activity, String tag) {
        View view = requireTaggedView(activity, tag);
        assertTrue("Expected CompoundButton for lab tag: " + tag, view instanceof CompoundButton);
        return (CompoundButton) view;
    }

    private static void sleepFor(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            throw new AssertionError("Interrupted while waiting during the auto-sync sequence");
        }
    }

    /**
     * Optional evidence capture. The pairing code field is cleared BEFORE
     * anything is drawn, so the saved image can never contain the code, a
     * token or any other secret. Any capture problem is ignored: screenshots
     * are evidence, never a test outcome.
     */
    private static void captureScreenshotIfSafe(ActivityScenario<MainActivity> scenario) {
        try {
            final Bitmap[] captured = new Bitmap[1];
            scenario.onActivity(activity -> {
                View codeField = findByTag(activity.findViewById(android.R.id.content),
                        TAG_CODE);
                if (codeField instanceof EditText) {
                    ((EditText) codeField).setText("");
                }
                View decor = activity.getWindow().getDecorView();
                int width = decor.getWidth();
                int height = decor.getHeight();
                if (width <= 0 || height <= 0) {
                    return;
                }
                Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
                Canvas canvas = new Canvas(bitmap);
                decor.draw(canvas);
                captured[0] = bitmap;
            });
            Bitmap bitmap = captured[0];
            if (bitmap != null) {
                try (OutputStream out = new FileOutputStream(new File(
                        InstrumentationRegistry.getInstrumentation().getContext().getFilesDir(),
                        "r7-allowed-evidence.png"))) {
                    bitmap.compress(Bitmap.CompressFormat.PNG, 100, out);
                } finally {
                    bitmap.recycle();
                }
            }
        } catch (Throwable ignored) {
            // Optional evidence only; never fail the run over a capture issue.
        }
    }

    // ---- Request extension protocol ----------------------------------------

    /**
     * Labels the driver assigns to the study profile (limit): Pixel 6,
     * iPad Air and iPad Pro. Every other paired label uses the newly created
     * focus profile (block), so the client-side expected outcome is keyed on
     * the label reported by the driver begin step.
     */
    private static final String[] R8_LIMITED_LABELS = {"Pixel 6", "iPad Air", "iPad Pro"};

    /**
     * End-to-end request extension flow. Fixed driver stage order:
     * begin -> pair -> ready -> await/assigned -> requested ->
     * await/approved -> allowed -> await/reverted -> unpair -> done, then
     * Stop / Reset.
     *
     * Threading: every driver HTTP call (including the bounded 165s
     * `await` polls, one about per second, up to 165s) runs on this
     * instrumentation (test) thread only, never on the UI thread; every
     * view lookup, click and text read runs on the activity thread
     * through the scenario, and the app stays in the foreground for the
     * whole sequence.
     *
     * Auto-sync stays OFF for the whole flow: each new revision arrives
     * through an explicit Sync now press (reliable manual opt-in), and no
     * fixed revision number is ever assumed.
     *
     * Secret hygiene: the pairing code is entered into the code field and
     * never logged, asserted on, or captured. The family.status and
     * family.requestStatus texts are always free of codes and tokens, so
     * last-observed status may appear in failure messages.
     */
    @Test
    public void testR8Extension() {
        try (ActivityScenario<MainActivity> scenario =
                     ActivityScenario.launch(MainActivity.class)) {
            runR8Extension(scenario);
        }
    }

    private static void runR8Extension(ActivityScenario<MainActivity> scenario) {
        final TextView[] resultView = new TextView[1];

        // Step 1: consent + Start and the fixed sample selections
        // (Facebook / short / signal on / hour 12). The bundled policy
        // must limit the sample before any pairing happens.
        scenario.onActivity(activity -> {
            CheckBox consent = requireCheckBox(activity, R.string.consent_label);
            Button start = requireButton(activity, R.string.start_preview);
            consent.performClick();
            assertTrue("Consent opt-in must check the consent box", consent.isChecked());
            start.performClick();
            assertEquals("Preview controls must be visible after Start",
                    View.VISIBLE, requireButton(activity, R.string.evaluate_button).getVisibility());
            // Start resets the result view to the prompt; capture it now,
            // before any evaluation replaces the prompt text.
            resultView[0] = requireResultPromptView(activity);

            requireRadio(activity, R.string.service_facebook).performClick();
            requireRadio(activity, R.string.kind_short).performClick();
            requireSignal(activity).performClick();
            requireHourInput(activity).setText("12");
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Bundled sample with signal on must be limited",
                    expectedResultFirstLine(activity, "limited"),
                    resultFirstLine(resultView[0]));
        });

        // Driver begin, pair with the fresh code, then await the exact
        // synced label/status at the initial revision.
        JSONObject begin = driverStep("begin");
        final String label = requireNonEmptyField(begin, "label");
        final String inviteCode = requireNonEmptyField(begin, "code");
        final int revisionInitial = requireRevision(begin);

        scenario.onActivity(activity -> {
            requireTaggedEditText(activity, TAG_CODE).setText(inviteCode);
            Button pair = requireTaggedButton(activity, TAG_PAIR);
            assertTrue("Pair must be enabled once a code is entered", pair.isEnabled());
            pair.performClick();
        });

        awaitExactStatus(scenario, syncedStatus(label, revisionInitial));

        // Auto-sync must stay OFF for the whole extension flow; it is never
        // enabled here (manual sync tests the reliable explicit opt-in).
        final boolean[] autoStartsOff = new boolean[1];
        scenario.onActivity(activity -> {
            CompoundButton auto = requireTaggedCompoundButton(activity, TAG_FAMILY_AUTO);
            autoStartsOff[0] = !auto.isChecked();
        });
        assertTrue("Auto-sync must default to OFF after pairing", autoStartsOff[0]);

        // Marker ready, then await the driver-released assignment
        // revision. The driver has assigned Pixel 6 / iPad Air / iPad Pro
        // to the study profile (limit); every other label uses the newly
        // created focus profile (block).
        JSONObject ready = driverStep("ready");
        assertTrue("Test driver ready step did not report ok", ready.optBoolean("ok", false));

        final int revisionAssigned = awaitDriverRevision(revisionInitial);
        clickSync(scenario);
        awaitExactStatus(scenario, syncedStatus(label, revisionAssigned));

        // Android compares the result first line via the existing evaluate
        // after each sync.
        final String expectedAssignedStatus = r8ExpectsLimited(label) ? "limited" : "blocked";
        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Assigned policy must evaluate as " + expectedAssignedStatus,
                    expectedResultFirstLine(activity, expectedAssignedStatus),
                    resultFirstLine(resultView[0]));
        });

        // Step 2: request the fixed 15-minute extension for the selected
        // service. The UI must confirm the request was sent, and the prior
        // outcome must remain until the next sync (no premature change).
        scenario.onActivity(activity -> {
            Button request = requireTaggedButton(activity, TAG_FAMILY_REQUEST);
            assertTrue("Request button must be visible and enabled while paired",
                    request.getVisibility() == View.VISIBLE && request.isEnabled());
            request.performClick();
        });
        awaitRequestSent(scenario);
        awaitDecision(scenario, "Pending");

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Prior outcome must remain until the next sync",
                    expectedResultFirstLine(activity, expectedAssignedStatus),
                    resultFirstLine(resultView[0]));
        });

        JSONObject requested = driverStep("requested");
        assertTrue("Test driver requested step did not report ok", requested.optBoolean("ok", false));

        // The driver verifies the pending request, then approves exactly
        // 15 minutes for facebook scoped to this label; manual sync must
        // pull the exception in and the sample must evaluate as allowed.
        final int revisionAllowed = awaitDriverRevision(revisionAssigned);
        clickSync(scenario);
        awaitExactStatus(scenario, syncedStatus(label, revisionAllowed));

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Approved 15-minute extension must allow the same sample",
                    expectedResultFirstLine(activity, "allowed"),
                    resultFirstLine(resultView[0]));
        });

        awaitDecision(scenario, "Approved");
        // Step 3: marker allowed, then the driver cancels the exception
        // scoped to this device; manual sync must restore the original
        // profile outcome with no stale Allowed.
        JSONObject allowed = driverStep("allowed");
        assertTrue("Test driver allowed step did not report ok", allowed.optBoolean("ok", false));

        final int revisionReverted = awaitDriverRevision(revisionAllowed);
        clickSync(scenario);
        awaitExactStatus(scenario, syncedStatus(label, revisionReverted));

        scenario.onActivity(activity -> {
            requireButton(activity, R.string.evaluate_button).performClick();
            assertEquals("Cancelled exception must restore the original profile outcome",
                    expectedResultFirstLine(activity, expectedAssignedStatus),
                    resultFirstLine(resultView[0]));
        });

        awaitDecision(scenario, "Ended");
        // Unpair explicitly and await the unpaired state, then the driver
        // done marker and Stop / Reset must turn consent off.
        scenario.onActivity(activity -> {
            Button unpair = requireTaggedButton(activity, TAG_UNPAIR);
            assertTrue("Unpair must be enabled while synced", unpair.isEnabled());
            unpair.performClick();
        });

        awaitPairedControlsInactive(scenario);

        JSONObject done = driverStep("done");
        assertTrue("Test driver done step did not report ok", done.optBoolean("ok", false));

        scenario.onActivity(activity -> {
            CheckBox consent = requireCheckBox(activity, R.string.consent_label);
            Button start = requireButton(activity, R.string.start_preview);
            Button stop = requireButton(activity, R.string.stop_reset);
            stop.performClick();
            assertFalse("Stop / Reset must revoke consent", consent.isChecked());
            assertFalse("Stop / Reset must disable start", start.isEnabled());
            assertTrue("Stop / Reset must remain available", stop.isEnabled());
        });
    }

    /**
     * Waits until family.requestStatus confirms the request was sent; an
     * explicit request failure fails the test immediately. The status
     * text is always free of codes and tokens.
     */
    private static void awaitRequestSent(ActivityScenario<MainActivity> scenario) {
        long deadline = SystemClock.uptimeMillis() + STATUS_TIMEOUT_MS;
        String last = "";
        while (SystemClock.uptimeMillis() < deadline) {
            final String[] holder = new String[1];
            scenario.onActivity(activity ->
                    holder[0] = requireTaggedTextView(activity, TAG_FAMILY_REQUEST_STATUS)
                            .getText().toString());
            last = holder[0];
            if (last.contains("Request sent")) {
                return;
            }
            if (last.contains("Request failed") || last.contains("Request not sent")) {
                fail("Family request failed instead of being sent; last observed: " + last);
            }
            sleepForPolling();
        }
        // family.requestStatus is always free of codes and tokens.
        fail("family.requestStatus did not contain the Request sent confirmation within "
                + (STATUS_TIMEOUT_MS / 1000) + "s; last observed: " + last);
    }

    /** True for the labels the test driver assigns to the study (limit)
     * profile; every other paired label uses the focus (block) profile. */
    private static boolean r8ExpectsLimited(String label) {
        for (String limitedLabel : R8_LIMITED_LABELS) {
            if (limitedLabel.equals(label)) {
                return true;
            }
        }
        return false;
    }
    // The decision check verifies a live countdown, not merely a static message.
    private static void awaitDecision(ActivityScenario<MainActivity> scenario, String expected) {
        long end = SystemClock.uptimeMillis() + 10000;
        int first = -1;
        while (SystemClock.uptimeMillis() < end) {
            final String[] values = {"", ""};
            scenario.onActivity(activity -> {
                TextView state = requireTaggedTextView(activity, "family.decision");
                if (state.isShown()) values[0] = state.getText().toString();
                TextView timer = requireTaggedTextView(activity, "family.remaining");
                if (timer.isShown()) values[1] = timer.getText().toString();
            });
            if (values[0].contains(expected)) {
                java.util.regex.Matcher clock = java.util.regex.Pattern.compile("([0-9]{1,2}):([0-5][0-9])").matcher(values[1]);
                if (!expected.equals("Approved")) {
                    if (!clock.find()) return;
                } else if (clock.find()) {
                    int seconds = Integer.parseInt(clock.group(1)) * 60 + Integer.parseInt(clock.group(2));
                    assertTrue(seconds > 0 && seconds <= 900);
                    if (first < 0) first = seconds;
                    else if (seconds < first) return;
                }
            }
            sleepForPolling();
        }
        fail("Expected request decision/countdown: " + expected);
    }
}
