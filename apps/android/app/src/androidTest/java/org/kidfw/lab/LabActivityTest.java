package org.kidfw.lab;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import android.app.Activity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.Switch;
import android.widget.TextView;

import androidx.test.core.app.ActivityScenario;

import org.junit.Test;

/**
 * Short on-device instrumented UI state checks for MainActivity.
 * Uses only the real framework view tree under android.R.id.content and
 * string resources; all view interactions run on the main thread via
 * ActivityScenario.onActivity.
 */
public class LabActivityTest {

    /** Change only the instrumentation process locale; leave the AVD settings alone. */
    @Test
    public void vietnameseResultGuidanceAndAccessibleControls() {
        java.util.Locale prior = java.util.Locale.getDefault();
        android.app.Application application = (android.app.Application)
                androidx.test.platform.app.InstrumentationRegistry.getInstrumentation()
                        .getTargetContext().getApplicationContext();
        // Android can refresh the process locale between launch and onCreate.
        android.app.Application.ActivityLifecycleCallbacks callbacks =
                new android.app.Application.ActivityLifecycleCallbacks() {
            public void onActivityPreCreated(Activity a, android.os.Bundle b) {
                java.util.Locale.setDefault(java.util.Locale.forLanguageTag("vi-VN"));
            }
            public void onActivityCreated(Activity a, android.os.Bundle b) { }
            public void onActivityStarted(Activity a) { }
            public void onActivityResumed(Activity a) { }
            public void onActivityPaused(Activity a) { }
            public void onActivityStopped(Activity a) { }
            public void onActivitySaveInstanceState(Activity a, android.os.Bundle b) { }
            public void onActivityDestroyed(Activity a) { }
        };
        application.registerActivityLifecycleCallbacks(callbacks);
        try {
            try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
                scenario.onActivity(activity -> {
                    CheckBox consent = requireCheckBox(activity, R.string.consent_label_vi);
                    Button start = requireButton(activity, R.string.start_preview_vi);
                    assertFalse(consent.isChecked());
                    assertFalse(start.isEnabled());
                    int target = Math.round(48 * activity.getResources().getDisplayMetrics().density);
                    assertTrue(consent.getMinimumHeight() >= target || consent.getMinHeight() >= target);
                    consent.performClick();
                    start.performClick();
                    requireRadio(activity, R.string.service_facebook_vi).performClick();
                    requireRadio(activity, R.string.kind_short_vi).performClick();
                    requireByText(activity, R.string.signal_label_vi).performClick();
                    EditText hour = requireEditText(activity);
                    assertEquals(hour.getId(), requireByText(activity, R.string.hour_label_vi).getLabelFor());
                    hour.setText("12");
                    requireButton(activity, R.string.evaluate_button_vi).performClick();
                    String result = requireResultView(activity).getText().toString();
                    assertTrue(result.startsWith("Kết quả: bị giới hạn"));
                    assertTrue(result.contains("Tiếp theo:"));
                    requireButton(activity, R.string.stop_reset_vi).performClick();
                    assertFalse(consent.isChecked());
                    assertFalse(start.isEnabled());
                });
            }
        } finally {
            application.unregisterActivityLifecycleCallbacks(callbacks);
            java.util.Locale.setDefault(prior);
        }
    }

    @Test
    public void previewFlowValidatesLimitsStaleResultAndReset() {
        try (ActivityScenario<MainActivity> scenario =
                     ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                    assertDefaultState(activity);

                    CheckBox consent = requireCheckBox(activity, R.string.consent_label);
                    Button start = requireButton(activity, R.string.start_preview);
                    Button stop = requireButton(activity, R.string.stop_reset);
                    Button evaluate = requireButton(activity, R.string.evaluate_button);
                    RadioButton facebook = requireRadio(activity, R.string.service_facebook);
                    RadioButton shortKind = requireRadio(activity, R.string.kind_short);
                    RadioButton ordinaryKind = requireRadio(activity, R.string.kind_ordinary);
                    Switch signal = requireSignal(activity);
                    EditText hour = requireEditText(activity);
                    TextView result = requireResultView(activity);
                    TextView status = requirePolicyStatusView(activity);

                    consent.performClick();
                    assertTrue("Consent opt-in must check the consent box", consent.isChecked());
                    assertTrue("Start must enable after explicit consent", start.isEnabled());

                    start.performClick();
                    assertFalse("Start must disable while preview is active", start.isEnabled());
                    assertEquals("Preview controls must be visible", View.VISIBLE,
                            requireControls(activity).getVisibility());
                    assertEquals(activity.getString(R.string.policy_loaded, 1),
                            status.getText().toString());
                    assertPoliteLiveRegions(activity);
                    assertHourLabelFor(activity);

                    facebook.performClick();
                    shortKind.performClick();
                    signal.performClick();
                    assertTrue(facebook.isChecked());
                    assertTrue(shortKind.isChecked());
                    assertTrue(signal.isChecked());

                    hour.setText("24");
                    evaluate.performClick();
                    assertEquals("Hour 24 must be rejected",
                            activity.getString(R.string.validation_hour),
                            result.getText().toString());

                    hour.setText("12");
                    evaluate.performClick();
                    assertEquals("Short content with signal at hour 12 must be limited",
                            activity.getString(R.string.result_format, "limited",
                                    activity.getString(R.string.reason_limited)),
                            result.getText().toString());

                    ordinaryKind.performClick();
                    assertTrue(ordinaryKind.isChecked());
                    assertEquals("Changing kind must clear the stale result",
                            activity.getString(R.string.result_prompt),
                            result.getText().toString());
                    evaluate.performClick();
                    assertEquals("Ordinary content at hour 12 must be allowed",
                            activity.getString(R.string.result_format, "allowed",
                                    activity.getString(R.string.reason_allowed)),
                            result.getText().toString());

                    stop.performClick();
                    assertResetState(activity);

                    consent.performClick();
                    assertTrue(consent.isChecked());
                    assertTrue(start.isEnabled());
                    start.performClick();
                    assertEquals(View.VISIBLE, requireControls(activity).getVisibility());

                    consent.performClick();
                    assertFalse("Revoking consent must uncheck consent", consent.isChecked());
                    assertFalse("Revoking consent must disable start", start.isEnabled());
                    assertEquals("Revoking consent must hide preview controls", View.GONE,
                            requireControls(activity).getVisibility());
                    assertEquals("Revoking consent must clear result", "",
                            result.getText().toString());
                    assertEquals("Revoking consent must clear policy status", "",
                            status.getText().toString());
                    assertEquals("Revoking consent must clear hour", "",
                            hour.getText().toString());
                    assertFalse(signal.isChecked());
                    assertEquals(-1, ((RadioGroup) facebook.getParent()).getCheckedRadioButtonId());
                    assertEquals(-1, ((RadioGroup) shortKind.getParent()).getCheckedRadioButtonId());
            });
        }
    }

    @Test
    public void recreatePreservesSampleStateThenResetSurvivesRecreate() {
        try (ActivityScenario<MainActivity> scenario =
                     ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                    CheckBox consent = requireCheckBox(activity, R.string.consent_label);
                    Button start = requireButton(activity, R.string.start_preview);
                    Button evaluate = requireButton(activity, R.string.evaluate_button);
                    RadioButton facebook = requireRadio(activity, R.string.service_facebook);
                    RadioButton shortKind = requireRadio(activity, R.string.kind_short);
                    Switch signal = requireSignal(activity);
                    EditText hour = requireEditText(activity);

                    consent.performClick();
                    start.performClick();
                    facebook.performClick();
                    shortKind.performClick();
                    signal.performClick();
                    hour.setText("12");
                    evaluate.performClick();
                    assertEquals(activity.getString(R.string.result_format, "limited",
                                    activity.getString(R.string.reason_limited)),
                            requireResultView(activity).getText().toString());
            });

            scenario.recreate();

            scenario.onActivity(activity -> {
                    CheckBox consent = requireCheckBox(activity, R.string.consent_label);
                    Button start = requireButton(activity, R.string.start_preview);
                    RadioButton facebook = requireRadio(activity, R.string.service_facebook);
                    RadioButton shortKind = requireRadio(activity, R.string.kind_short);
                    RadioButton ordinaryKind = requireRadio(activity, R.string.kind_ordinary);
                    Switch signal = requireSignal(activity);
                    EditText hour = requireEditText(activity);
                    TextView result = requireResultView(activity);
                    TextView status = requirePolicyStatusView(activity);

                    assertTrue("Recreated activity must keep consent", consent.isChecked());
                    assertFalse("Recreated activity must keep start disabled in preview", start.isEnabled());
                    assertEquals("Recreated activity must keep controls visible", View.VISIBLE,
                            requireControls(activity).getVisibility());
                    assertTrue("Recreated activity must keep service selection", facebook.isChecked());
                    assertTrue("Recreated activity must keep kind selection", shortKind.isChecked());
                    assertFalse(ordinaryKind.isChecked());
                    assertTrue("Recreated activity must keep signal switch", signal.isChecked());
                    assertEquals("Recreated activity must keep hour", "12", hour.getText().toString());
                    assertEquals("Recreated activity must keep result",
                            activity.getString(R.string.result_format, "limited",
                                    activity.getString(R.string.reason_limited)),
                            result.getText().toString());
                    assertEquals("Recreated activity must keep policy status",
                            activity.getString(R.string.policy_loaded, 1),
                            status.getText().toString());
                    assertPoliteLiveRegions(activity);
                    assertHourLabelFor(activity);

                    requireButton(activity, R.string.stop_reset).performClick();
                    assertResetState(activity);
            });

            scenario.recreate();

            scenario.onActivity(activity -> {
                    assertResetState(activity);
            });
        }
    }

    private static void assertDefaultState(Activity activity) {
        CheckBox consent = requireCheckBox(activity, R.string.consent_label);
        Button start = requireButton(activity, R.string.start_preview);
        Button stop = requireButton(activity, R.string.stop_reset);
        assertFalse("Consent must be unchecked by default", consent.isChecked());
        assertFalse("Start must be disabled by default", start.isEnabled());
        assertTrue("Stop/reset must be available by default", stop.isEnabled());
        assertEquals("Preview controls must be hidden by default", View.GONE,
                requireControls(activity).getVisibility());
        assertEquals("", requireEditText(activity).getText().toString());
        assertFalse(requireSignal(activity).isChecked());
        assertEquals("", requirePolicyStatusView(activity).getText().toString());
        assertEquals(activity.getString(R.string.result_prompt),
                requireResultView(activity).getText().toString());
        assertEquals(-1, ((RadioGroup) requireRadio(activity, R.string.service_facebook).getParent())
                .getCheckedRadioButtonId());
        assertEquals(-1, ((RadioGroup) requireRadio(activity, R.string.kind_short).getParent())
                .getCheckedRadioButtonId());
    }

    private static void assertResetState(Activity activity) {
        CheckBox consent = requireCheckBox(activity, R.string.consent_label);
        Button start = requireButton(activity, R.string.start_preview);
        Button stop = requireButton(activity, R.string.stop_reset);
        assertFalse("Reset must revoke consent", consent.isChecked());
        assertFalse("Reset must disable start", start.isEnabled());
        assertTrue("Stop/reset must remain available", stop.isEnabled());
        assertEquals("Reset must hide preview controls", View.GONE,
                requireControls(activity).getVisibility());
        assertEquals("Reset must clear hour", "",
                requireEditText(activity).getText().toString());
        assertFalse("Reset must turn off signal", requireSignal(activity).isChecked());
        assertEquals("Reset must clear policy status", "",
                requirePolicyStatusView(activity).getText().toString());
        assertEquals("Reset must clear result", "",
                requireResultView(activity).getText().toString());
        assertEquals("Reset must clear service selection", -1,
                ((RadioGroup) requireRadio(activity, R.string.service_facebook).getParent())
                        .getCheckedRadioButtonId());
        assertEquals("Reset must clear kind selection", -1,
                ((RadioGroup) requireRadio(activity, R.string.kind_short).getParent())
                        .getCheckedRadioButtonId());
    }

    private static TextView requireHourLabel(Activity activity) {
        View view = requireByText(activity, R.string.hour_label);
        assertTrue("Expected TextView for hour label", view instanceof TextView);
        return (TextView) view;
    }

    private static void assertHourLabelFor(Activity activity) {
        EditText hour = requireEditText(activity);
        TextView hourLabel = requireHourLabel(activity);
        assertTrue("Hour input must have an assigned id for labelFor",
                hour.getId() != View.NO_ID);
        assertEquals("Hour label must reference the hour input",
                hour.getId(), hourLabel.getLabelFor());
    }

    private static void assertPoliteLiveRegions(Activity activity) {
        assertEquals("Result must be a polite live region",
                View.ACCESSIBILITY_LIVE_REGION_POLITE,
                requireResultView(activity).getAccessibilityLiveRegion());
        assertEquals("Policy status must be a polite live region",
                View.ACCESSIBILITY_LIVE_REGION_POLITE,
                requirePolicyStatusView(activity).getAccessibilityLiveRegion());
    }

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

    private static EditText requireEditText(Activity activity) {
        EditText found = findEditText(activity.findViewById(android.R.id.content));
        assertNotNull("Missing hour EditText in content view", found);
        return found;
    }

    private static EditText findEditText(View root) {
        if (root instanceof EditText) {
            return (EditText) root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int index = 0; index < group.getChildCount(); index++) {
                EditText found = findEditText(group.getChildAt(index));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static LinearLayout requireControls(Activity activity) {
        RadioButton facebook = requireRadio(activity, R.string.service_facebook);
        ViewGroup serviceGroup = (ViewGroup) facebook.getParent();
        ViewParent controls = serviceGroup.getParent();
        assertTrue("Expected controls LinearLayout around service group",
                controls instanceof LinearLayout);
        return (LinearLayout) controls;
    }

    private static TextView requireResultView(Activity activity) {
        LinearLayout controls = requireControls(activity);
        View last = controls.getChildAt(controls.getChildCount() - 1);
        assertTrue("Expected result TextView as last controls child",
                last instanceof TextView);
        return (TextView) last;
    }

    private static TextView requirePolicyStatusView(Activity activity) {
        LinearLayout controls = requireControls(activity);
        ViewGroup root = (ViewGroup) controls.getParent();
        int index = root.indexOfChild(controls);
        assertTrue("Expected policy status TextView before controls", index > 0
                && root.getChildAt(index - 1) instanceof TextView);
        return (TextView) root.getChildAt(index - 1);
    }
}
