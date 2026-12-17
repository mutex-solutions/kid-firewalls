package org.kidfw.lab;

import android.app.Activity;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.Editable;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.View;
import android.view.WindowInsets;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;

/**
 * Visible, opted-in lab client for Android.
 * Reads the bundled assets/family-policy.json, previews local policy decisions,
 * and, only inside the opted-in preview, offers optional manual pairing with a
 * synthetic local Family Console lab over loopback 127.0.0.1:18744.
 * Pairing credentials live in memory only; the app performs no OS control,
 * real traffic filtering, background sync, or data collection.
 */
public class MainActivity extends Activity {
    private static final String POLICY_ASSET = "family-policy.json";
    private static final String[] SERVICE_IDS = {
            "facebook", "instagram", "youtube", "zalo", "tiktok"
    };
    private static final String[] KIND_IDS = {"short", "ordinary", "chat", "call"};

    private static final int COLOR_BACKGROUND = 0xFFF4F8F8;
    private static final int COLOR_SURFACE = 0xFFFFFFFF;
    private static final int COLOR_BORDER = 0xFFD5E1E2;
    private static final int COLOR_TEXT_PRIMARY = 0xFF162427;
    private static final int COLOR_TEXT_SECONDARY = 0xFF3F5458;
    private static final int COLOR_ACCENT = 0xFF0D625E;
    private static final int COLOR_RESULT_OK_FILL = 0xFFE8F5EC;
    private static final int COLOR_RESULT_OK_STROKE = 0xFF2E7D4F;
    private static final int COLOR_RESULT_WARN_FILL = 0xFFFDF3DC;
    private static final int COLOR_RESULT_WARN_STROKE = 0xFF8A5A00;
    private static final int COLOR_RESULT_STOP_FILL = 0xFFFCEAE8;
    private static final int COLOR_RESULT_STOP_STROKE = 0xFFB3261E;
    private static final int COLOR_RESULT_NEUTRAL_FILL = 0xFFEFF5F5;
    private static final int COLOR_RESULT_NEUTRAL_STROKE = 0xFF9AB2B2;

    private static final int TONE_NEUTRAL = 0;
    private static final int TONE_OK = 1;
    private static final int TONE_WARN = 2;
    private static final int TONE_STOP = 3;

    private static final String KEY_CONSENT = "lab.consent";
    private static final String KEY_PREVIEW_ACTIVE = "lab.previewActive";
    private static final String KEY_SERVICE = "lab.service";
    private static final String KEY_KIND = "lab.kind";
    private static final String KEY_HOUR = "lab.hour";
    private static final String KEY_SIGNAL = "lab.signal";
    private static final String KEY_RESULT = "lab.result";
    private static final String KEY_POLICY_STATUS = "lab.policyStatus";

    private static final String TAG_FAMILY_CODE = "family.code";
    private static final String TAG_FAMILY_PAIR = "family.pair";
    private static final String TAG_FAMILY_STATUS = "family.status";
    private static final String TAG_FAMILY_SYNC = "family.sync";
    private static final String TAG_FAMILY_UNPAIR = "family.unpair";
    private static final String TAG_FAMILY_AUTO = "family.auto";
    private static final String TAG_FAMILY_LAST_SYNC = "family.lastSync";
    private static final String TAG_FAMILY_REQUEST = "family.request";
    private static final String TAG_FAMILY_REQUEST_STATUS = "family.requestStatus";
    private static final String TAG_FAMILY_DECISION = "family.decision";
    private static final String TAG_FAMILY_REMAINING = "family.remaining";

    private static final String FAMILY_PLATFORM = "android";
    private static final long AUTO_SYNC_INTERVAL_MS = 5000L;
    private static final int REQUEST_MINUTES = 15;

    private static final int RESULT_SYNCED = 1;
    private static final int RESULT_PAIRED_PENDING = 2;
    private static final int RESULT_REVOKED = 3;
    private static final int RESULT_ERROR = 4;

    private static final int REQUEST_SENT = 1;
    private static final int REQUEST_DUPLICATE = 2;
    private static final int REQUEST_REVOKED = 3;
    private static final int REQUEST_ERROR = 4;

    private CheckBox consentCheck;
    private Button startButton;
    private LinearLayout controls;
    private RadioGroup serviceGroup;
    private RadioGroup kindGroup;
    private EditText hourInput;
    private Switch signalSwitch;
    private EditText familyCodeInput;
    private Button familyPairButton;
    private TextView familyStatusView;
    private Button familySyncButton;
    private Button familyUnpairButton;
    private Switch familyAutoSwitch;
    private TextView familyLastSyncView;
    private Button familyRequestButton;
    private TextView familyRequestStatusView;
    private TextView familyDecisionView;
    private TextView familyStatusDetailView;
    private LinearLayout familyRemainingRow;
    private TextView familyRemainingLabelView;
    private TextView familyRemainingView;
    private TextView resultView;
    private TextView policyStatusView;

    private FamilyPolicy policy;
    private boolean previewActive;
    private boolean suppressCallbacks;
    private boolean suppressAutoCallback;
    private boolean familyBusy;
    private boolean requestBusy;
    private boolean activityResumed;
    private TextView sessionNoticeView;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final FamilyTransport familyTransport = new FamilyTransport();

    private final Runnable autoSyncRunnable = new Runnable() {
        @Override
        public void run() {
            if (!canAutoSync()) {
                return;
            }
            if (familyBusy || requestBusy) {
                scheduleAutoSync(AUTO_SYNC_INTERVAL_MS);
                return;
            }
            startSync();
        }
    };

    private final Runnable countdownRunnable = new Runnable() {
        @Override
        public void run() {
            if (!previewActive || !activityResumed || session.token == null) {
                return;
            }
            updateStatusUi();
            scheduleCountdownIfNeeded();
        }
    };

    private static final class StatusRequest {
        final String service;
        final int minutes;
        final String status;

        StatusRequest(String service, int minutes, String status) {
            this.service = service;
            this.minutes = minutes;
            this.status = status;
        }
    }

    private static final class StatusException {
        final String service;
        final long expiresAtMillis;

        StatusException(String service, long expiresAtMillis) {
            this.service = service;
            this.expiresAtMillis = expiresAtMillis;
        }
    }

    private static final class StatusSnapshot {
        final long receivedElapsedMs;
        final long serverNowMillis;
        final List<StatusRequest> requests;
        final List<StatusException> exceptions;

        StatusSnapshot(long receivedElapsedMs, long serverNowMillis,
                       List<StatusRequest> requests, List<StatusException> exceptions) {
            this.receivedElapsedMs = receivedElapsedMs;
            this.serverNowMillis = serverNowMillis;
            this.requests = requests;
            this.exceptions = exceptions;
        }
    }

    private static final class StatusFetch {
        final StatusSnapshot snapshot;
        final boolean unsupported;

        private StatusFetch(StatusSnapshot snapshot, boolean unsupported) {
            this.snapshot = snapshot;
            this.unsupported = unsupported;
        }

        static StatusFetch ok(StatusSnapshot snapshot) {
            return new StatusFetch(snapshot, false);
        }

        static StatusFetch error() {
            return new StatusFetch(null, false);
        }

        static StatusFetch unsupported() {
            return new StatusFetch(null, true);
        }
    }

    /**
     * In-memory session retained across configuration changes only.
     * Never written to disk; cleared on Reset, finish, and fresh launch.
     * The token/code/label are never placed in a saved-state Bundle or UI status.
     */
    private static final class Session {
        FamilyPolicy policy;
        boolean policyFromLab;
        String token;
        String label;
        boolean synced;
        boolean autoSync;
        long lastSyncMillis;
        String familyStatus;
        String requestStatus;
        int actionId;
        int requestId;
        String cleanupNotice;
        int cleanupId;
        StatusSnapshot statusSnapshot;
        boolean statusStale;
        boolean statusUnavailable;
        final Map<String, Integer> localPending = new HashMap<>();

        void clearStatus() {
            statusSnapshot = null;
            statusStale = false;
            statusUnavailable = false;
            localPending.clear();
        }

        void clearAll() {
            actionId++;
            requestId++;
            requestStatus = null;
            policy = null;
            policyFromLab = false;
            token = null;
            label = null;
            synced = false;
            autoSync = false;
            lastSyncMillis = 0;
            familyStatus = null;
            cleanupNotice = null;
            clearStatus();
        }
    }

    private static final Session session = new Session();

    private static final class FamilyResult {
        final int kind;
        final String token;
        final String label;
        final FamilyPolicy newPolicy;
        final String message;
        final StatusFetch statusFetch;

        private FamilyResult(int kind, String token, String label,
                             FamilyPolicy newPolicy, String message,
                             StatusFetch statusFetch) {
            this.kind = kind;
            this.token = token;
            this.label = label;
            this.newPolicy = newPolicy;
            this.message = message;
            this.statusFetch = statusFetch;
        }

        static FamilyResult synced(String token, String label, FamilyPolicy newPolicy,
                                   StatusFetch statusFetch) {
            return new FamilyResult(RESULT_SYNCED, token, label, newPolicy, null,
                    statusFetch);
        }

        static FamilyResult pairedPending(String token, String label, String message) {
            return new FamilyResult(RESULT_PAIRED_PENDING, token, label, null, message,
                    null);
        }

        static FamilyResult revoked() {
            return new FamilyResult(RESULT_REVOKED, null, null, null, null, null);
        }

        static FamilyResult error(String message) {
            return new FamilyResult(RESULT_ERROR, null, null, null, message, null);
        }
    }

    private static final class RequestResult {
        final int kind;
        final String message;
        final String service;
        final int minutes;

        private RequestResult(int kind, String message, String service, int minutes) {
            this.kind = kind;
            this.message = message;
            this.service = service;
            this.minutes = minutes;
        }

        static RequestResult sent(String service, int minutes, String message) {
            return new RequestResult(REQUEST_SENT, message, service, minutes);
        }

        static RequestResult duplicate(String message) {
            return new RequestResult(REQUEST_DUPLICATE, message, null, 0);
        }

        static RequestResult revoked() {
            return new RequestResult(REQUEST_REVOKED, null, null, 0);
        }

        static RequestResult error(String message) {
            return new RequestResult(REQUEST_ERROR, message, null, 0);
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        String staleToken = null;
        if (savedInstanceState == null) {
            staleToken = session.token;
            session.clearAll();
            session.cleanupId++;
        }
        buildUi();
        wireListeners();
        if (savedInstanceState != null) {
            restoreState(savedInstanceState);
        } else {
            updateFamilyUi();
            updateNoticeUi();
        }
        if (staleToken != null) {
            retireTokenAsync(staleToken);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        activityResumed = true;
        if (previewActive) {
            updateFamilyUi();
        }
        if (previewActive && session.token != null && session.autoSync) {
            scheduleAutoSync(AUTO_SYNC_INTERVAL_MS);
        }
    }

    @Override
    protected void onPause() {
        activityResumed = false;
        cancelAutoSync();
        cancelCountdown();
        if (previewActive && session.token != null && session.statusSnapshot != null
                && !isChangingConfigurations()) {
            session.statusStale = true;
            updateStatusUi();
        }
        super.onPause();
    }

    @Override
    protected void onStop() {
        cancelAutoSync();
        cancelCountdown();
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        cancelAutoSync();
        cancelCountdown();
        activityResumed = false;
        String token = null;
        if (isFinishing() && !isChangingConfigurations()) {
            token = session.token;
            session.clearAll();
        }
        super.onDestroy();
        if (token != null) {
            retireTokenDetached(token);
        }
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(COLOR_BACKGROUND);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int padding = dp(16);
        root.setPadding(padding, padding, padding, padding);
        scroll.addView(root, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView title = new TextView(this);
        title.setText(loc(R.string.title_lab));
        title.setTextSize(24f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(COLOR_TEXT_PRIMARY);
        title.setLineSpacing(0f, 1.12f);
        title.setAccessibilityHeading(true);
        title.setPadding(0, 0, 0, dp(8));
        root.addView(title);

        TextView disclosure = new TextView(this);
        disclosure.setText(loc(R.string.lab_disclosure));
        disclosure.setTextSize(15f);
        disclosure.setTextColor(COLOR_TEXT_SECONDARY);
        disclosure.setLineSpacing(0f, 1.2f);
        disclosure.setPadding(0, 0, 0, dp(12));
        root.addView(disclosure);

        consentCheck = new CheckBox(this);
        consentCheck.setText(loc(R.string.consent_label));
        consentCheck.setTextSize(15f);
        consentCheck.setTextColor(COLOR_TEXT_PRIMARY);
        consentCheck.setLineSpacing(0f, 1.15f);
        consentCheck.setMinHeight(dp(48));
        consentCheck.setChecked(false);
        consentCheck.setPadding(0, dp(4), 0, dp(8));
        root.addView(consentCheck);

        startButton = new Button(this);
        styleButton(startButton);
        startButton.setText(loc(R.string.start_preview));
        startButton.setEnabled(false);
        root.addView(startButton);

        Button stopButton = new Button(this);
        styleButton(stopButton);
        stopButton.setText(loc(R.string.stop_reset));
        stopButton.setEnabled(true);
        stopButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                stopAndReset();
            }
        });
        root.addView(stopButton);

        policyStatusView = new TextView(this);
        policyStatusView.setTextSize(15f);
        policyStatusView.setTextColor(COLOR_TEXT_SECONDARY);
        policyStatusView.setLineSpacing(0f, 1.15f);
        policyStatusView.setPadding(0, dp(8), 0, dp(8));
        policyStatusView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        root.addView(policyStatusView);

        controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.VERTICAL);
        controls.setPadding(dp(14), dp(14), dp(14), dp(14));
        controls.setBackground(roundedRect(COLOR_SURFACE, COLOR_BORDER, 14));
        controls.setVisibility(View.GONE);
        root.addView(controls, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));

        sessionNoticeView = new TextView(this);
        sessionNoticeView.setTextSize(14f);
        sessionNoticeView.setTextColor(COLOR_TEXT_PRIMARY);
        sessionNoticeView.setLineSpacing(0f, 1.15f);
        sessionNoticeView.setPadding(dp(12), dp(10), dp(12), dp(10));
        sessionNoticeView.setBackground(
                roundedRect(COLOR_RESULT_WARN_FILL, COLOR_RESULT_WARN_STROKE, 10));
        sessionNoticeView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        sessionNoticeView.setVisibility(View.GONE);
        root.addView(sessionNoticeView);

        controls.addView(sectionLabel(R.string.section_service));
        serviceGroup = new RadioGroup(this);
        serviceGroup.setOrientation(RadioGroup.VERTICAL);
        for (String serviceId : SERVICE_IDS) {
            serviceGroup.addView(radioOption(serviceId, serviceLabel(serviceId)));
        }
        controls.addView(serviceGroup);

        controls.addView(sectionLabel(R.string.section_content));
        kindGroup = new RadioGroup(this);
        kindGroup.setOrientation(RadioGroup.VERTICAL);
        for (String kindId : KIND_IDS) {
            kindGroup.addView(radioOption(kindId, kindLabel(kindId)));
        }
        controls.addView(kindGroup);

        TextView hourLabel = sectionLabel(R.string.hour_label);
        controls.addView(hourLabel);

        hourInput = new EditText(this);
        hourInput.setId(View.generateViewId());
        hourLabel.setLabelFor(hourInput.getId());
        hourInput.setHint(loc(R.string.hour_hint));
        hourInput.setInputType(InputType.TYPE_CLASS_NUMBER);
        hourInput.setSingleLine(true);
        hourInput.setTextSize(16f);
        hourInput.setTextColor(COLOR_TEXT_PRIMARY);
        hourInput.setMinHeight(dp(48));
        hourInput.setText("");
        controls.addView(hourInput);

        signalSwitch = new Switch(this);
        signalSwitch.setText(loc(R.string.signal_label));
        signalSwitch.setTextSize(16f);
        signalSwitch.setTextColor(COLOR_TEXT_PRIMARY);
        signalSwitch.setMinHeight(dp(48));
        signalSwitch.setChecked(false);
        signalSwitch.setPadding(0, dp(8), 0, 0);
        controls.addView(signalSwitch);

        TextView signalNote = new TextView(this);
        signalNote.setText(loc(R.string.signal_note));
        styleNote(signalNote);
        signalNote.setPadding(0, 0, 0, dp(8));
        controls.addView(signalNote);

        controls.addView(sectionLabel(R.string.section_family));

        TextView familyNote = new TextView(this);
        familyNote.setText(loc(R.string.family_note));
        styleNote(familyNote);
        familyNote.setPadding(0, 0, 0, dp(6));
        controls.addView(familyNote);

        TextView familyCodeLabel = sectionLabel(R.string.family_code_label);
        controls.addView(familyCodeLabel);

        familyCodeInput = new EditText(this);
        familyCodeInput.setId(View.generateViewId());
        familyCodeLabel.setLabelFor(familyCodeInput.getId());
        familyCodeInput.setTag(TAG_FAMILY_CODE);
        familyCodeInput.setHint(loc(R.string.family_code_hint));
        familyCodeInput.setInputType(InputType.TYPE_CLASS_NUMBER
                | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        familyCodeInput.setSingleLine(true);
        familyCodeInput.setFilters(new InputFilter[]{new InputFilter.LengthFilter(6)});
        familyCodeInput.setSaveEnabled(false);
        familyCodeInput.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        familyCodeInput.setTextSize(16f);
        familyCodeInput.setTextColor(COLOR_TEXT_PRIMARY);
        familyCodeInput.setMinHeight(dp(48));
        familyCodeInput.setText("");
        controls.addView(familyCodeInput);

        familyPairButton = new Button(this);
        styleButton(familyPairButton);
        familyPairButton.setTag(TAG_FAMILY_PAIR);
        familyPairButton.setText(loc(R.string.family_pair));
        familyPairButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                pairWithCode();
            }
        });
        controls.addView(familyPairButton);

        familyStatusView = new TextView(this);
        familyStatusView.setTag(TAG_FAMILY_STATUS);
        familyStatusView.setTextSize(15f);
        familyStatusView.setTextColor(COLOR_TEXT_PRIMARY);
        familyStatusView.setLineSpacing(0f, 1.15f);
        familyStatusView.setPadding(0, dp(6), 0, dp(6));
        familyStatusView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        controls.addView(familyStatusView);

        familyLastSyncView = new TextView(this);
        familyLastSyncView.setTag(TAG_FAMILY_LAST_SYNC);
        familyLastSyncView.setTextSize(14f);
        familyLastSyncView.setTextColor(COLOR_TEXT_SECONDARY);
        familyLastSyncView.setLineSpacing(0f, 1.15f);
        familyLastSyncView.setPadding(0, 0, 0, dp(6));
        familyLastSyncView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        controls.addView(familyLastSyncView);

        familyAutoSwitch = new Switch(this);
        familyAutoSwitch.setTag(TAG_FAMILY_AUTO);
        familyAutoSwitch.setText(loc(R.string.family_auto_label));
        familyAutoSwitch.setTextSize(16f);
        familyAutoSwitch.setTextColor(COLOR_TEXT_PRIMARY);
        familyAutoSwitch.setMinHeight(dp(48));
        familyAutoSwitch.setChecked(false);
        familyAutoSwitch.setPadding(0, dp(4), 0, 0);
        familyAutoSwitch.setVisibility(View.GONE);
        controls.addView(familyAutoSwitch);

        TextView autoNote = new TextView(this);
        autoNote.setText(loc(R.string.family_auto_note));
        styleNote(autoNote);
        autoNote.setPadding(0, 0, 0, dp(6));
        controls.addView(autoNote);

        familySyncButton = new Button(this);
        styleButton(familySyncButton);
        familySyncButton.setTag(TAG_FAMILY_SYNC);
        familySyncButton.setText(loc(R.string.family_sync));
        familySyncButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                syncNow();
            }
        });
        controls.addView(familySyncButton);

        familyUnpairButton = new Button(this);
        styleButton(familyUnpairButton);
        familyUnpairButton.setTag(TAG_FAMILY_UNPAIR);
        familyUnpairButton.setText(loc(R.string.family_unpair));
        familyUnpairButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                unpair();
            }
        });
        controls.addView(familyUnpairButton);

        controls.addView(sectionLabel(R.string.section_request));

        familyDecisionView = new TextView(this);
        familyDecisionView.setTag(TAG_FAMILY_DECISION);
        familyDecisionView.setTextSize(17f);
        familyDecisionView.setTextColor(COLOR_TEXT_PRIMARY);
        familyDecisionView.setTypeface(Typeface.DEFAULT_BOLD);
        familyDecisionView.setLineSpacing(0f, 1.15f);
        familyDecisionView.setPadding(0, dp(4), 0, 0);
        familyDecisionView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        familyDecisionView.setVisibility(View.GONE);
        controls.addView(familyDecisionView);

        familyStatusDetailView = new TextView(this);
        familyStatusDetailView.setTextSize(14f);
        familyStatusDetailView.setTextColor(COLOR_TEXT_SECONDARY);
        familyStatusDetailView.setLineSpacing(0f, 1.15f);
        familyStatusDetailView.setPadding(0, 0, 0, dp(2));
        familyStatusDetailView.setVisibility(View.GONE);
        controls.addView(familyStatusDetailView);

        familyRemainingRow = new LinearLayout(this);
        familyRemainingRow.setOrientation(LinearLayout.VERTICAL);
        familyRemainingRow.setPadding(0, 0, 0, dp(4));
        familyRemainingRow.setVisibility(View.GONE);
        familyRemainingLabelView = new TextView(this);
        familyRemainingLabelView.setTextSize(14f);
        familyRemainingLabelView.setTextColor(COLOR_TEXT_SECONDARY);
        familyRemainingLabelView.setLineSpacing(0f, 1.15f);
        familyRemainingLabelView.setVisibility(View.GONE);
        familyRemainingRow.addView(familyRemainingLabelView);
        familyRemainingView = new TextView(this);
        familyRemainingView.setTag(TAG_FAMILY_REMAINING);
        familyRemainingView.setTextSize(16f);
        familyRemainingView.setTextColor(COLOR_TEXT_PRIMARY);
        familyRemainingView.setVisibility(View.GONE);
        familyRemainingRow.addView(familyRemainingView);
        controls.addView(familyRemainingRow);

        TextView familyRequestNote = new TextView(this);
        familyRequestNote.setText(loc(R.string.family_request_note));
        styleNote(familyRequestNote);
        familyRequestNote.setPadding(0, 0, 0, dp(6));
        controls.addView(familyRequestNote);

        familyRequestButton = new Button(this);
        styleButton(familyRequestButton);
        familyRequestButton.setTag(TAG_FAMILY_REQUEST);
        familyRequestButton.setText(loc(R.string.family_request_button));
        familyRequestButton.setVisibility(View.GONE);
        familyRequestButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                requestExtension();
            }
        });
        controls.addView(familyRequestButton);

        familyRequestStatusView = new TextView(this);
        familyRequestStatusView.setTag(TAG_FAMILY_REQUEST_STATUS);
        familyRequestStatusView.setTextSize(15f);
        familyRequestStatusView.setTextColor(COLOR_TEXT_PRIMARY);
        familyRequestStatusView.setLineSpacing(0f, 1.15f);
        familyRequestStatusView.setPadding(0, dp(6), 0, dp(6));
        familyRequestStatusView.setAccessibilityLiveRegion(
                View.ACCESSIBILITY_LIVE_REGION_POLITE);
        familyRequestStatusView.setVisibility(View.GONE);
        controls.addView(familyRequestStatusView);

        Button evaluateButton = new Button(this);
        styleButton(evaluateButton);
        evaluateButton.setText(loc(R.string.evaluate_button));
        evaluateButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                evaluateCurrentSample();
            }
        });
        controls.addView(evaluateButton);

        controls.addView(sectionLabel(R.string.section_result));

        resultView = new TextView(this);
        resultView.setTextSize(16f);
        resultView.setTextColor(COLOR_TEXT_PRIMARY);
        resultView.setLineSpacing(0f, 1.18f);
        resultView.setPadding(dp(12), dp(12), dp(12), dp(12));
        resultView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        controls.addView(resultView);
        setResultText(loc(R.string.result_prompt), TONE_NEUTRAL);

        setContentView(scroll);
        applySystemBarInsets(scroll, root, padding);
    }

    private void applySystemBarInsets(ScrollView scroll, final LinearLayout root, final int basePadding) {
        scroll.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override
            public WindowInsets onApplyWindowInsets(View view, WindowInsets insets) {
                int left = basePadding;
                int top = basePadding;
                int right = basePadding;
                int bottom = basePadding;
                if (Build.VERSION.SDK_INT >= 30) {
                    android.graphics.Insets bars = insets.getInsets(
                            WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                    left += bars.left;
                    top += bars.top;
                    right += bars.right;
                    bottom += bars.bottom;
                } else {
                    left += insets.getSystemWindowInsetLeft();
                    top += insets.getSystemWindowInsetTop();
                    right += insets.getSystemWindowInsetRight();
                    bottom += insets.getSystemWindowInsetBottom();
                }
                root.setPadding(left, top, right, bottom);
                return insets;
            }
        });
        scroll.requestApplyInsets();
    }

    private void wireListeners() {
        consentCheck.setOnCheckedChangeListener(new android.widget.CompoundButton.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(android.widget.CompoundButton buttonView,
                                         boolean isChecked) {
                if (suppressCallbacks) {
                    return;
                }
                if (!isChecked && previewActive) {
                    String previousToken = clearPreviewState();
                    if (previousToken != null) {
                        retireTokenAsync(previousToken);
                    }
                }
                updateStartEnabled();
            }
        });

        startButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                startPreview();
            }
        });

        serviceGroup.setOnCheckedChangeListener(new RadioGroup.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(RadioGroup group, int checkedId) {
                invalidateResult();
                updateRequestUi();
                updateStatusUi();
                scheduleCountdownIfNeeded();
            }
        });

        kindGroup.setOnCheckedChangeListener(new RadioGroup.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(RadioGroup group, int checkedId) {
                invalidateResult();
            }
        });

        hourInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable text) {
                invalidateResult();
            }
        });

        signalSwitch.setOnCheckedChangeListener(
                new android.widget.CompoundButton.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(android.widget.CompoundButton buttonView,
                                         boolean isChecked) {
                invalidateResult();
            }
        });

        familyAutoSwitch.setOnCheckedChangeListener(
                new android.widget.CompoundButton.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(android.widget.CompoundButton buttonView,
                                         boolean isChecked) {
                onAutoSyncToggled(isChecked);
            }
        });
    }

    private void startPreview() {
        if (!consentCheck.isChecked()) {
            return;
        }
        try {
            FamilyPolicy bundled = loadPolicy();
            cancelAutoSync();
            cancelCountdown();
            session.actionId++;
            session.requestId++;
            session.requestStatus = null;
            session.clearStatus();
            session.cleanupId++;
            session.cleanupNotice = null;
            session.policy = bundled;
            session.policyFromLab = false;
            session.token = null;
            session.label = null;
            session.synced = false;
            session.autoSync = false;
            session.lastSyncMillis = 0;
            session.familyStatus = loc(R.string.family_status_unpaired);
            policy = bundled;
            previewActive = true;
            familyBusy = false;
            requestBusy = false;
            controls.setVisibility(View.VISIBLE);
            policyStatusView.setText(loc(R.string.policy_loaded, policy.revision));
            setResultText(loc(R.string.result_prompt), TONE_NEUTRAL);
            familyCodeInput.setText("");
            updateFamilyUi();
            updateNoticeUi();
            updateStartEnabled();
        } catch (Exception error) {
            handlePolicyError(error);
        }
    }

    private void handlePolicyError(Exception error) {
        cancelAutoSync();
        cancelCountdown();
        session.clearAll();
        policy = null;
        previewActive = false;
        familyBusy = false;
        requestBusy = false;
        controls.setVisibility(View.GONE);
        setResultText("", TONE_NEUTRAL);
        policyStatusView.setText(loc(R.string.policy_load_error, safeMessage(error)));
        updateFamilyUi();
        updateNoticeUi();
        updateStartEnabled();
    }

    private void evaluateCurrentSample() {
        if (!previewActive || policy == null) {
            return;
        }
        String service = selectedTag(serviceGroup);
        String kind = selectedTag(kindGroup);
        String hourText = hourInput.getText().toString().trim();
        if (service == null || kind == null || hourText.length() == 0) {
            setResultText(loc(R.string.validation_required), TONE_WARN);
            return;
        }
        int hour;
        try {
            hour = Integer.parseInt(hourText);
        } catch (NumberFormatException error) {
            setResultText(loc(R.string.validation_hour), TONE_WARN);
            return;
        }
        if (hour < 0 || hour > 23) {
            setResultText(loc(R.string.validation_hour), TONE_WARN);
            return;
        }

        String status;
        try {
            status = policy.evaluate(service, kind, signalSwitch.isChecked(), hour);
        } catch (IllegalArgumentException error) {
            setResultText(loc(R.string.validation_required), TONE_WARN);
            return;
        }
        int statusResource;
        int reasonResource;
        int tone = TONE_NEUTRAL;
        if ("paused".equals(status)) {
            statusResource = R.string.result_status_paused;
            reasonResource = R.string.reason_paused;
            tone = TONE_WARN;
        } else if ("blocked".equals(status)) {
            statusResource = R.string.result_status_blocked;
            reasonResource = R.string.reason_blocked;
            tone = TONE_STOP;
        } else if ("limited".equals(status)) {
            statusResource = R.string.result_status_limited;
            reasonResource = R.string.reason_limited;
            tone = TONE_WARN;
        } else if ("unavailable".equals(status)) {
            statusResource = R.string.result_status_unavailable;
            reasonResource = R.string.reason_unavailable;
            tone = TONE_WARN;
        } else if ("allowed".equals(status)) {
            statusResource = R.string.result_status_allowed;
            reasonResource = R.string.reason_allowed;
            tone = TONE_OK;
        } else {
            statusResource = R.string.result_status_unknown;
            reasonResource = R.string.unknown_status;
        }
        setResultText(loc(R.string.result_format,
                loc(statusResource), loc(reasonResource)), tone);
    }

    // ------------------------------------------------------------ Family Console

    private void pairWithCode() {
        if (!previewActive || session.token != null || familyBusy) {
            return;
        }
        String code = familyCodeInput.getText().toString().trim();
        if (!isSixAsciiDigits(code)) {
            session.familyStatus = loc(R.string.family_code_required);
            updateFamilyUi();
            return;
        }
        familyCodeInput.setText("");
        familyBusy = true;
        updateFamilyUi();
        final int action = ++session.actionId;
        final String submittedCode = code;
        startWorker(new Runnable() {
            @Override
            public void run() {
                FamilyResult result = doPair(submittedCode);
                postFamilyResult(action, result, false);
            }
        });
    }

    private FamilyResult doPair(String code) {
        FamilyTransport.Response pairResponse;
        try {
            JSONObject request = new JSONObject();
            request.put("code", code);
            request.put("platform", FAMILY_PLATFORM);
            pairResponse = familyTransport.post("/v1/pair", request.toString(), null);
        } catch (Exception error) {
            return FamilyResult.error(loc(R.string.family_pair_offline));
        }
        if (pairResponse.status == 429) {
            return FamilyResult.error(loc(R.string.family_pair_rate_limited));
        }
        if (pairResponse.status == 400 || pairResponse.status == 401
                || pairResponse.status == 403 || pairResponse.status == 404
                || pairResponse.status == 422) {
            return FamilyResult.error(loc(R.string.family_pair_rejected));
        }
        if (pairResponse.status != 200) {
            return FamilyResult.error(loc(R.string.family_pair_http, pairResponse.status));
        }
        final String token;
        final String label;
        final FamilyPolicy pairedPolicy;
        try {
            JSONObject root = new JSONObject(pairResponse.body);
            Object tokenValue = root.opt("token");
            Object labelValue = root.opt("label");
            Object policyValue = root.opt("policy");
            if (!(tokenValue instanceof String) || !(labelValue instanceof String)
                    || !(policyValue instanceof JSONObject)) {
                throw new Exception("Missing pairing response field");
            }
            token = (String) tokenValue;
            label = (String) labelValue;
            pairedPolicy = FamilyPolicy.parseEnvelope(pairResponse.body);
            if (token.trim().length() == 0 || token.length() > 4096
                    || token.indexOf('\r') >= 0 || token.indexOf('\n') >= 0
                    || label.trim().length() == 0 || label.length() > 128
                    || containsControlCharacter(label)) {
                throw new Exception("Invalid pairing response field");
            }
        } catch (Exception error) {
            return FamilyResult.error(loc(R.string.family_pair_invalid_response));
        }

        FamilyTransport.Response ackResponse;
        try {
            JSONObject ackRequest = new JSONObject();
            ackRequest.put("revision", pairedPolicy.revision);
            ackResponse = familyTransport.post("/v1/ack", ackRequest.toString(), token);
        } catch (Exception error) {
            return FamilyResult.pairedPending(token, label,
                    loc(R.string.family_paired_not_acked_offline,
                            label, pairedPolicy.revision));
        }
        if (ackResponse.status == 401) {
            return FamilyResult.revoked();
        }
        if (ackResponse.status == 409) {
            return FamilyResult.pairedPending(token, label,
                    loc(R.string.family_ack_conflict));
        }
        if (ackResponse.status != 200) {
            return FamilyResult.pairedPending(token, label,
                    loc(R.string.family_paired_not_acked_http,
                            label, pairedPolicy.revision, ackResponse.status));
        }
        if (!isOkTrue(ackResponse.body)) {
            return FamilyResult.pairedPending(token, label,
                    loc(R.string.family_paired_not_acked_invalid,
                            label, pairedPolicy.revision));
        }
        return FamilyResult.synced(token, label, pairedPolicy, fetchStatus(token));
    }

    private void syncNow() {
        startSync();
    }

    private void startSync() {
        if (!previewActive || session.token == null || familyBusy || requestBusy) {
            return;
        }
        cancelAutoSync();
        familyBusy = true;
        updateFamilyUi();
        final String token = session.token;
        final int currentRevision = session.policy != null ? session.policy.revision : 0;
        final int action = ++session.actionId;
        startWorker(new Runnable() {
            @Override
            public void run() {
                FamilyResult result = doSync(token, currentRevision);
                postFamilyResult(action, result, false);
            }
        });
    }

    private FamilyResult doSync(String token, int currentRevision) {
        FamilyTransport.Response syncResponse;
        try {
            syncResponse = familyTransport.post("/v1/sync", "{}", token);
        } catch (Exception error) {
            return FamilyResult.error(loc(R.string.family_sync_offline, currentRevision));
        }
        if (syncResponse.status == 401) {
            return FamilyResult.revoked();
        }
        if (syncResponse.status != 200) {
            return FamilyResult.error(
                    loc(R.string.family_sync_http, syncResponse.status, currentRevision));
        }
        final FamilyPolicy newPolicy;
        try {
            JSONObject root = new JSONObject(syncResponse.body);
            Object policyValue = root.opt("policy");
            if (!(policyValue instanceof JSONObject)) {
                throw new Exception("Missing policy");
            }
            newPolicy = FamilyPolicy.parseEnvelope(syncResponse.body);
        } catch (Exception error) {
            return FamilyResult.error(loc(R.string.family_sync_invalid, currentRevision));
        }

        FamilyTransport.Response ackResponse;
        try {
            JSONObject ackRequest = new JSONObject();
            ackRequest.put("revision", newPolicy.revision);
            ackResponse = familyTransport.post("/v1/ack", ackRequest.toString(), token);
        } catch (Exception error) {
            return FamilyResult.error(loc(R.string.family_sync_ack_offline,
                    newPolicy.revision, currentRevision));
        }
        if (ackResponse.status == 401) {
            return FamilyResult.revoked();
        }
        if (ackResponse.status == 409) {
            return FamilyResult.error(loc(R.string.family_ack_conflict));
        }
        if (ackResponse.status != 200) {
            return FamilyResult.error(loc(R.string.family_sync_ack_http,
                    ackResponse.status, currentRevision));
        }
        if (!isOkTrue(ackResponse.body)) {
            return FamilyResult.error(loc(R.string.family_sync_ack_invalid));
        }
        return FamilyResult.synced(null, null, newPolicy, fetchStatus(token));
    }

    private StatusFetch fetchStatus(String token) {
        FamilyTransport.Response response;
        try {
            response = familyTransport.post("/v1/status", "{}", token);
        } catch (Exception error) {
            return StatusFetch.error();
        }
        if (response.status == 200) {
            try {
                return StatusFetch.ok(parseStatus(response.body));
            } catch (Exception error) {
                return StatusFetch.error();
            }
        }
        if (response.status == 404 || response.status == 405 || response.status == 501) {
            return StatusFetch.unsupported();
        }
        return StatusFetch.error();
    }

    private StatusSnapshot parseStatus(String body) throws Exception {
        JSONObject root = new JSONObject(body);
        Object nowValue = root.opt("now");
        if (!(nowValue instanceof String)) {
            throw new Exception("Missing status time");
        }
        long serverNowMillis = parseIsoMillis((String) nowValue);
        Object requestsValue = root.opt("requests");
        if (!(requestsValue instanceof JSONArray)) {
            throw new Exception("Missing status requests");
        }
        JSONArray requestArray = (JSONArray) requestsValue;
        if (requestArray.length() > 5) {
            throw new Exception("Too many status requests");
        }
        List<StatusRequest> requests = new ArrayList<>();
        for (int index = 0; index < requestArray.length(); index++) {
            Object itemValue = requestArray.opt(index);
            if (!(itemValue instanceof JSONObject)) {
                throw new Exception("Invalid status request");
            }
            JSONObject item = (JSONObject) itemValue;
            Object serviceValue = item.opt("service");
            Object minutesValue = item.opt("minutes");
            Object statusValue = item.opt("status");
            Object createdValue = item.opt("createdAt");
            if (!(serviceValue instanceof String)
                    || !isKnownService((String) serviceValue)
                    || !(minutesValue instanceof Number)
                    || !(statusValue instanceof String)
                    || !(createdValue instanceof String)) {
                throw new Exception("Invalid status request field");
            }
            if (!("pending".equals(statusValue) || "approved".equals(statusValue)
                    || "denied".equals(statusValue) || "cancelled".equals(statusValue))) {
                throw new Exception("Invalid status request state");
            }
            int minutes = ((Number) minutesValue).intValue();
            if (((Number) minutesValue).doubleValue() != minutes
                    || minutes < 1 || minutes > 120) {
                throw new Exception("Invalid status request minutes");
            }
            parseIsoMillis((String) createdValue);
            Object decidedValue = item.opt("decidedAt");
            if (decidedValue != null) {
                if (!(decidedValue instanceof String)) {
                    throw new Exception("Invalid decided time");
                }
                parseIsoMillis((String) decidedValue);
            }
            requests.add(new StatusRequest((String) serviceValue, minutes,
                    (String) statusValue));
        }
        Object exceptionsValue = root.opt("exceptions");
        if (!(exceptionsValue instanceof JSONArray)) {
            throw new Exception("Missing status exceptions");
        }
        JSONArray exceptionArray = (JSONArray) exceptionsValue;
        if (exceptionArray.length() > 100) {
            throw new Exception("Too many status exceptions");
        }
        List<StatusException> exceptions = new ArrayList<>();
        for (int index = 0; index < exceptionArray.length(); index++) {
            Object itemValue = exceptionArray.opt(index);
            if (!(itemValue instanceof JSONObject)) {
                throw new Exception("Invalid status exception");
            }
            JSONObject item = (JSONObject) itemValue;
            Object serviceValue = item.opt("service");
            Object expiresValue = item.opt("expiresAt");
            Object sourceValue = item.opt("source");
            if (!(serviceValue instanceof String)
                    || !isKnownService((String) serviceValue)
                    || !(expiresValue instanceof String)
                    || !(sourceValue instanceof String)
                    || ((String) sourceValue).trim().length() == 0) {
                throw new Exception("Invalid status exception field");
            }
            exceptions.add(new StatusException((String) serviceValue,
                    parseIsoMillis((String) expiresValue)));
        }
        return new StatusSnapshot(SystemClock.elapsedRealtime(), serverNowMillis,
                requests, exceptions);
    }

    private long parseIsoMillis(String value) throws Exception {
        try {
            return Instant.parse(value).toEpochMilli();
        } catch (Exception first) {
            try {
                return OffsetDateTime.parse(value).toInstant().toEpochMilli();
            } catch (Exception second) {
                throw new Exception("Invalid timestamp");
            }
        }
    }

    private boolean isKnownService(String service) {
        for (String known : SERVICE_IDS) {
            if (known.equals(service)) {
                return true;
            }
        }
        return false;
    }

    private void requestExtension() {
        if (!previewActive || session.token == null || requestBusy || familyBusy) {
            return;
        }
        String service = selectedTag(serviceGroup);
        if (service == null) {
            session.requestStatus = loc(R.string.family_request_select_service);
            updateRequestUi();
            return;
        }
        requestBusy = true;
        session.requestStatus = null;
        final String token = session.token;
        final String requestedService = service;
        final int action = ++session.requestId;
        updateFamilyUi();
        startWorker(new Runnable() {
            @Override
            public void run() {
                RequestResult result = doRequest(requestedService, token);
                postRequestResult(action, result);
            }
        });
    }

    private RequestResult doRequest(String service, String token) {
        final FamilyTransport.Response response;
        try {
            JSONObject request = new JSONObject();
            request.put("service", service);
            request.put("minutes", REQUEST_MINUTES);
            response = familyTransport.post("/v1/request", request.toString(), token);
        } catch (Exception error) {
            return RequestResult.error(loc(R.string.family_request_offline));
        }
        if (response.status == 401) {
            return RequestResult.revoked();
        }
        if (response.status == 409) {
            return RequestResult.duplicate(loc(R.string.family_request_duplicate));
        }
        if (response.status != 200) {
            return RequestResult.error(loc(R.string.family_request_http, response.status));
        }
        try {
            JSONObject root = new JSONObject(response.body);
            Object ok = root.opt("ok");
            Object status = root.opt("status");
            if (!Boolean.TRUE.equals(ok) || !"pending".equals(status)) {
                throw new Exception("Invalid request response");
            }
        } catch (Exception error) {
            return RequestResult.error(loc(R.string.family_request_invalid));
        }
        return RequestResult.sent(service, REQUEST_MINUTES,
                loc(R.string.family_request_sent,
                        loc(serviceLabel(service))));
    }

    private void postRequestResult(final int action, final RequestResult result) {
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                boolean accepted = !isDestroyed() && !isFinishing()
                        && action == session.requestId && previewActive
                        && session.token != null;
                if (!accepted) {
                    return;
                }
                applyRequestResult(result);
            }
        });
    }

    private void applyRequestResult(RequestResult result) {
        requestBusy = false;
        if (result == null) {
            updateFamilyUi();
            return;
        }
        if (result.kind == REQUEST_REVOKED) {
            applyRevoked();
            return;
        }
        if (result.kind == REQUEST_SENT && result.service != null) {
            session.localPending.put(result.service, result.minutes);
        }
        session.requestStatus = result.message;
        updateFamilyUi();
        rescheduleAutoIfNeeded();
    }

    private void unpair() {
        if (!previewActive) {
            return;
        }
        final String token = session.token;
        final boolean wasPaired = token != null;
        final int action = ++session.actionId;
        session.requestId++;
        session.requestStatus = null;
        session.clearStatus();
        familyBusy = false;
        requestBusy = false;
        cancelAutoSync();
        cancelCountdown();

        // Local withdrawal never waits for the network and clears volatile credentials now.
        session.token = null;
        session.label = null;
        session.synced = false;
        session.autoSync = false;
        session.lastSyncMillis = 0;
        revertToBundledPolicy();
        familyCodeInput.setText("");
        if (!wasPaired) {
            session.familyStatus = loc(R.string.family_status_unpaired);
            updateFamilyUi();
            return;
        }
        session.familyStatus = loc(R.string.family_unpaired_local);
        updateFamilyUi();

        startWorker(new Runnable() {
            @Override
            public void run() {
                FamilyResult result;
                try {
                    FamilyTransport.Response response =
                            familyTransport.post("/v1/unpair", "{}", token);
                    if (response.status == 200 && isOkTrue(response.body)) {
                        result = FamilyResult.error(loc(R.string.family_unpaired_ok));
                    } else if (response.status == 401) {
                        result = FamilyResult.error(loc(R.string.family_revoked));
                    } else {
                        result = FamilyResult.error(loc(R.string.family_unpaired_http));
                    }
                } catch (Exception error) {
                    result = FamilyResult.error(loc(R.string.family_unpaired_offline));
                }
                postFamilyResult(action, result, true);
            }
        });
    }

    private void revertToBundledPolicy() {
        try {
            policy = loadPolicy();
            session.policy = policy;
            session.policyFromLab = false;
            policyStatusView.setText(loc(R.string.policy_loaded, policy.revision));
        } catch (Exception error) {
            policy = null;
            session.policy = null;
            session.policyFromLab = false;
            policyStatusView.setText(
                    loc(R.string.policy_load_error, safeMessage(error)));
        }
        setResultText(loc(R.string.result_prompt), TONE_NEUTRAL);
    }

    private void applyRevoked() {
        cancelAutoSync();
        cancelCountdown();
        session.actionId++;
        session.requestId++;
        session.requestStatus = null;
        session.clearStatus();
        familyBusy = false;
        requestBusy = false;
        session.token = null;
        session.label = null;
        session.synced = false;
        session.autoSync = false;
        session.lastSyncMillis = 0;
        session.familyStatus = loc(R.string.family_revoked);
        familyCodeInput.setText("");
        revertToBundledPolicy();
        updateFamilyUi();
    }

    private void startWorker(Runnable task) {
        Thread worker = new Thread(task, "kidfw-family-lab");
        worker.setDaemon(true);
        worker.start();
    }

    private void postFamilyResult(final int action, final FamilyResult result,
                                  final boolean unpairCallback) {
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                boolean accepted = !isDestroyed() && !isFinishing()
                        && action == session.actionId && previewActive;
                if (!accepted) {
                    if (result != null && result.token != null
                            && !result.token.equals(session.token)) {
                        retireTokenDetached(result.token);
                    }
                    return;
                }
                applyFamilyResult(result, unpairCallback);
            }
        });
    }

    private void applyFamilyResult(FamilyResult result, boolean unpairCallback) {
        if (unpairCallback) {
            if (result != null && result.message != null) {
                session.familyStatus = result.message;
                updateFamilyUi();
            }
            return;
        }
        familyBusy = false;
        if (result == null) {
            updateFamilyUi();
            rescheduleAutoIfNeeded();
            return;
        }
        if (result.kind == RESULT_REVOKED) {
            applyRevoked();
            return;
        }
        if (result.kind == RESULT_ERROR) {
            session.synced = false;
            session.familyStatus = result.message;
            markStatusStale();
            updateFamilyUi();
            rescheduleAutoIfNeeded();
            return;
        }
        if (result.kind == RESULT_PAIRED_PENDING) {
            session.token = result.token;
            session.label = result.label;
            session.synced = false;
            if (session.statusSnapshot == null) {
                session.statusUnavailable = true;
            }
            session.familyStatus = result.message;
            updateFamilyUi();
            rescheduleAutoIfNeeded();
            return;
        }
        if (result.kind == RESULT_SYNCED && result.newPolicy != null) {
            FamilyPolicy previousPolicy = session.policy;
            boolean sameRevision = previousPolicy != null
                    && previousPolicy.revision == result.newPolicy.revision;
            if (result.token != null) {
                session.token = result.token;
                session.label = result.label;
            }
            session.policy = result.newPolicy;
            session.policyFromLab = true;
            session.synced = true;
            policy = result.newPolicy;
            policyStatusView.setText(
                    loc(R.string.policy_lab_loaded, result.newPolicy.revision));
            if (!sameRevision) {
                setResultText(loc(R.string.result_prompt), TONE_NEUTRAL);
            }
            session.lastSyncMillis = System.currentTimeMillis();
            session.familyStatus = loc(R.string.family_synced,
                    session.label == null ? "" : session.label, result.newPolicy.revision);
            applyStatusFetch(result.statusFetch);
            updateFamilyUi();
            rescheduleAutoIfNeeded();
        }
    }

    private void markStatusStale() {
        if (session.statusSnapshot != null) {
            session.statusStale = true;
        } else {
            session.statusUnavailable = true;
        }
    }

    private void applyStatusFetch(StatusFetch fetch) {
        if (fetch == null) {
            return;
        }
        if (fetch.snapshot != null) {
            session.statusSnapshot = fetch.snapshot;
            session.statusStale = false;
            session.statusUnavailable = false;
            session.localPending.clear();
        } else if (fetch.unsupported) {
            if (session.statusSnapshot == null) {
                session.statusUnavailable = true;
            } else {
                session.statusStale = true;
            }
        } else {
            markStatusStale();
        }
    }

    private String joinDetail(String first, String second) {
        if (first == null || first.length() == 0) {
            return second == null ? "" : second;
        }
        if (second == null || second.length() == 0) {
            return first;
        }
        return first + " · " + second;
    }

    private void updateStatusUi() {
        if (familyDecisionView == null) {
            return;
        }
        boolean paired = previewActive && session.token != null;
        if (!paired) {
            familyDecisionView.setText("");
            familyDecisionView.setVisibility(View.GONE);
            familyStatusDetailView.setText("");
            familyStatusDetailView.setVisibility(View.GONE);
            familyRemainingLabelView.setText("");
            familyRemainingLabelView.setVisibility(View.GONE);
            familyRemainingView.setText("");
            familyRemainingView.setVisibility(View.GONE);
            familyRemainingRow.setVisibility(View.GONE);
            return;
        }
        String service = selectedTag(serviceGroup);
        String decision;
        String detail = "";
        boolean showRemaining = false;
        String remainingText = "";
        if (service == null) {
            decision = loc(R.string.family_decision_select_service);
        } else if (session.localPending.containsKey(service)) {
            Integer pendingMinutes = session.localPending.get(service);
            int minutes = pendingMinutes == null ? 0 : pendingMinutes;
            decision = loc(R.string.family_decision_pending);
            detail = minutes > 0 ? loc(R.string.family_detail_minutes, minutes) : "";
            if (session.statusStale) {
                detail = joinDetail(detail, loc(R.string.family_detail_stale_hint));
            }
        } else if (session.statusSnapshot == null) {
            if (session.statusUnavailable) {
                decision = loc(R.string.family_decision_unavailable);
                detail = loc(R.string.family_detail_sync_hint);
            } else {
                decision = loc(R.string.family_decision_no_request);
            }
        } else {
            StatusSnapshot snapshot = session.statusSnapshot;
            long elapsed = Math.max(0L,
                    SystemClock.elapsedRealtime() - snapshot.receivedElapsedMs);
            StatusException active = null;
            boolean hasException = false;
            for (StatusException exception : snapshot.exceptions) {
                if (service.equals(exception.service)) {
                    hasException = true;
                    long remaining = exception.expiresAtMillis
                            - snapshot.serverNowMillis - elapsed;
                    if (remaining > 0) {
                        active = exception;
                    }
                    break;
                }
            }
            StatusRequest latest = null;
            for (StatusRequest request : snapshot.requests) {
                if (service.equals(request.service)) {
                    latest = request;
                    break;
                }
            }
            if (active != null) {
                long remainingMs = active.expiresAtMillis
                        - snapshot.serverNowMillis - elapsed;
                decision = loc(R.string.family_decision_approved);
                if (session.statusStale) {
                    detail = loc(R.string.family_detail_stale_hint);
                } else if (remainingMs > 0) {
                    int minutes = latest != null ? latest.minutes : 0;
                    detail = minutes > 0
                            ? loc(R.string.family_detail_minutes_remaining, minutes)
                            : loc(R.string.family_detail_remaining);
                    showRemaining = true;
                    long seconds = (remainingMs + 999L) / 1000L;
                    remainingText = String.format(Locale.US, "%02d:%02d",
                            seconds / 60L, seconds % 60L);
                } else {
                    decision = loc(R.string.family_decision_ended);
                    detail = loc(R.string.family_detail_sync_hint);
                }
            } else if (latest == null) {
                if (hasException) {
                    decision = loc(R.string.family_decision_ended);
                    detail = loc(R.string.family_detail_sync_hint);
                } else {
                    decision = loc(R.string.family_decision_no_request);
                    if (session.statusStale) {
                        detail = loc(R.string.family_detail_stale_hint);
                    }
                }
            } else if ("pending".equals(latest.status)) {
                decision = loc(R.string.family_decision_pending);
                detail = latest.minutes > 0
                        ? loc(R.string.family_detail_minutes, latest.minutes) : "";
                if (session.statusStale) {
                    detail = joinDetail(detail, loc(R.string.family_detail_stale_hint));
                }
            } else if ("denied".equals(latest.status)) {
                decision = loc(R.string.family_decision_denied);
                if (session.statusStale) {
                    detail = loc(R.string.family_detail_stale_hint);
                }
            } else {
                decision = loc(R.string.family_decision_ended);
                detail = loc(R.string.family_detail_sync_hint);
            }
        }
        familyDecisionView.setText(decision);
        familyDecisionView.setVisibility(View.VISIBLE);
        if (detail != null && detail.length() > 0) {
            familyStatusDetailView.setText(detail);
            familyStatusDetailView.setVisibility(View.VISIBLE);
        } else {
            familyStatusDetailView.setText("");
            familyStatusDetailView.setVisibility(View.GONE);
        }
        if (showRemaining) {
            familyRemainingLabelView.setText(loc(R.string.family_detail_remaining));
            familyRemainingLabelView.setVisibility(View.VISIBLE);
            familyRemainingView.setText(remainingText);
            familyRemainingView.setVisibility(View.VISIBLE);
            familyRemainingRow.setVisibility(View.VISIBLE);
        } else {
            familyRemainingLabelView.setText("");
            familyRemainingLabelView.setVisibility(View.GONE);
            familyRemainingView.setText("");
            familyRemainingView.setVisibility(View.GONE);
            familyRemainingRow.setVisibility(View.GONE);
        }
    }

    private boolean isApprovedCountdownActive() {
        if (!previewActive || !activityResumed || session.token == null
                || session.statusStale || session.statusSnapshot == null) {
            return false;
        }
        String service = selectedTag(serviceGroup);
        if (service == null || session.localPending.containsKey(service)) {
            return false;
        }
        StatusSnapshot snapshot = session.statusSnapshot;
        long elapsed = Math.max(0L,
                SystemClock.elapsedRealtime() - snapshot.receivedElapsedMs);
        for (StatusException exception : snapshot.exceptions) {
            if (service.equals(exception.service)) {
                return exception.expiresAtMillis - snapshot.serverNowMillis - elapsed > 0;
            }
        }
        return false;
    }

    private void scheduleCountdownIfNeeded() {
        mainHandler.removeCallbacks(countdownRunnable);
        if (isApprovedCountdownActive()) {
            mainHandler.postDelayed(countdownRunnable, 1000L);
        }
    }

    private void cancelCountdown() {
        mainHandler.removeCallbacks(countdownRunnable);
    }

    private void updateFamilyUi() {
        if (familyStatusView == null) {
            return;
        }
        boolean paired = session.token != null;
        if (!paired && session.autoSync) {
            session.autoSync = false;
            cancelAutoSync();
        }
        familyCodeInput.setEnabled(!paired && !familyBusy);
        familyPairButton.setEnabled(!paired && !familyBusy);
        familySyncButton.setEnabled(paired && !familyBusy && !requestBusy);
        familyUnpairButton.setEnabled(paired);
        if (familyAutoSwitch != null) {
            suppressAutoCallback = true;
            try {
                familyAutoSwitch.setChecked(paired && session.autoSync);
                familyAutoSwitch.setEnabled(paired);
                familyAutoSwitch.setVisibility(paired ? View.VISIBLE : View.GONE);
            } finally {
                suppressAutoCallback = false;
            }
        }
        updateLastSyncUi();
        familyStatusView.setText(session.familyStatus != null
                ? session.familyStatus
                : loc(R.string.family_status_unpaired));
        updateRequestUi();
        updateStatusUi();
        scheduleCountdownIfNeeded();
    }

    private void updateRequestUi() {
        if (familyRequestButton == null) {
            return;
        }
        boolean paired = session.token != null;
        familyRequestButton.setVisibility(paired ? View.VISIBLE : View.GONE);
        familyRequestButton.setEnabled(paired && !requestBusy && !familyBusy
                && selectedTag(serviceGroup) != null);
        if (familyRequestStatusView != null) {
            String status = session.requestStatus;
            if (status == null || status.length() == 0) {
                familyRequestStatusView.setText("");
                familyRequestStatusView.setVisibility(View.GONE);
            } else {
                familyRequestStatusView.setText(status);
                familyRequestStatusView.setVisibility(View.VISIBLE);
            }
        }
    }

    private void onAutoSyncToggled(boolean enabled) {
        if (suppressAutoCallback || suppressCallbacks) {
            return;
        }
        if (session.token == null) {
            session.autoSync = false;
            cancelAutoSync();
            updateFamilyUi();
            return;
        }
        session.autoSync = enabled;
        if (enabled) {
            scheduleAutoSync(AUTO_SYNC_INTERVAL_MS);
        } else {
            cancelAutoSync();
        }
        updateFamilyUi();
    }

    private boolean canAutoSync() {
        return previewActive && activityResumed && !isFinishing() && !isDestroyed()
                && session.token != null && session.autoSync;
    }

    private void scheduleAutoSync(long delayMs) {
        cancelAutoSync();
        if (!canAutoSync()) {
            return;
        }
        mainHandler.postDelayed(autoSyncRunnable, delayMs);
    }

    private void cancelAutoSync() {
        mainHandler.removeCallbacks(autoSyncRunnable);
    }

    private void rescheduleAutoIfNeeded() {
        if (canAutoSync()) {
            scheduleAutoSync(AUTO_SYNC_INTERVAL_MS);
        }
    }

    private void updateLastSyncUi() {
        if (familyLastSyncView == null) {
            return;
        }
        if (session.lastSyncMillis <= 0) {
            familyLastSyncView.setText(loc(R.string.family_last_sync_never));
        } else {
            familyLastSyncView.setText(loc(R.string.family_last_sync,
                    formatLastSyncTime(session.lastSyncMillis)));
        }
    }

    private String formatLastSyncTime(long millis) {
        SimpleDateFormat format = new SimpleDateFormat(
                "yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
        format.setTimeZone(TimeZone.getTimeZone("UTC"));
        return format.format(new Date(millis));
    }

    private void retireTokenAsync(final String token) {
        if (token == null) {
            return;
        }
        final int cleanupTicket = ++session.cleanupId;
        session.cleanupNotice = loc(R.string.family_cleanup_pending);
        updateNoticeUi();
        startWorker(new Runnable() {
            @Override
            public void run() {
                boolean failed;
                try {
                    FamilyTransport.Response response =
                            familyTransport.post("/v1/unpair", "{}", token);
                    if (response.status == 200 && isOkTrue(response.body)) {
                        failed = false;
                    } else if (response.status == 401) {
                        failed = false;
                    } else {
                        failed = true;
                    }
                } catch (Exception error) {
                    failed = true;
                }
                final boolean cleanupFailed = failed;
                mainHandler.post(new Runnable() {
                    @Override
                    public void run() {
                        if (cleanupTicket != session.cleanupId) {
                            return;
                        }
                        session.cleanupNotice = cleanupFailed
                                ? loc(R.string.family_cleanup_failed) : null;
                        if (!isDestroyed() && !isFinishing()) {
                            updateNoticeUi();
                        }
                    }
                });
            }
        });
    }

    private void retireTokenDetached(final String token) {
        if (token == null) {
            return;
        }
        startWorker(new Runnable() {
            @Override
            public void run() {
                try {
                    familyTransport.post("/v1/unpair", "{}", token);
                } catch (Exception ignored) {
                    // Best-effort cleanup only; local credentials are already cleared.
                }
            }
        });
    }

    private void updateNoticeUi() {
        if (sessionNoticeView == null) {
            return;
        }
        String notice = session.cleanupNotice;
        if (notice == null || notice.length() == 0) {
            sessionNoticeView.setText("");
            sessionNoticeView.setVisibility(View.GONE);
        } else {
            sessionNoticeView.setText(notice);
            sessionNoticeView.setVisibility(View.VISIBLE);
        }
    }

    private boolean isOkTrue(String body) {
        try {
            JSONObject root = new JSONObject(body);
            Object ok = root.opt("ok");
            return Boolean.TRUE.equals(ok);
        } catch (Exception error) {
            return false;
        }
    }

    private boolean isSixAsciiDigits(String value) {
        if (value == null || value.length() != 6) {
            return false;
        }
        for (int index = 0; index < value.length(); index++) {
            char c = value.charAt(index);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private boolean containsControlCharacter(String value) {
        for (int index = 0; index < value.length(); index++) {
            char c = value.charAt(index);
            if (c < 0x20 || c == 0x7f) {
                return true;
            }
        }
        return false;
    }

    // ------------------------------------------------------------ Preview state

    private void stopAndReset() {
        suppressCallbacks = true;
        try {
            consentCheck.setChecked(false);
            String previousToken = clearPreviewState();
            updateStartEnabled();
            if (previousToken != null) {
                retireTokenAsync(previousToken);
            }
        } finally {
            suppressCallbacks = false;
        }
    }

    private String clearPreviewState() {
        String previousToken = session.token;
        cancelAutoSync();
        cancelCountdown();
        session.clearAll();
        session.cleanupId++;
        session.cleanupNotice = null;
        policy = null;
        previewActive = false;
        familyBusy = false;
        requestBusy = false;
        serviceGroup.clearCheck();
        kindGroup.clearCheck();
        hourInput.setText("");
        signalSwitch.setChecked(false);
        setResultText("", TONE_NEUTRAL);
        policyStatusView.setText("");
        if (familyCodeInput != null) {
            familyCodeInput.setText("");
        }
        controls.setVisibility(View.GONE);
        updateFamilyUi();
        updateNoticeUi();
        return previousToken;
    }

    private void updateStartEnabled() {
        startButton.setEnabled(consentCheck.isChecked() && !previewActive);
    }

    private void invalidateResult() {
        if (suppressCallbacks || !previewActive || resultView == null) {
            return;
        }
        setResultText(loc(R.string.result_prompt), TONE_NEUTRAL);
    }

    private FamilyPolicy loadPolicy() throws Exception {
        StringBuilder text = new StringBuilder();
        try (InputStream input = getAssets().open(POLICY_ASSET);
             BufferedReader reader = new BufferedReader(
                     new InputStreamReader(input, StandardCharsets.UTF_8))) {
            char[] buffer = new char[4096];
            int read;
            while ((read = reader.read(buffer)) != -1) {
                text.append(buffer, 0, read);
            }
        }
        return FamilyPolicy.parse(text.toString());
    }

    private RadioButton radioOption(String value, int labelResource) {
        RadioButton option = new RadioButton(this);
        option.setId(View.generateViewId());
        option.setText(loc(labelResource));
        option.setTextSize(16f);
        option.setTextColor(COLOR_TEXT_PRIMARY);
        option.setLineSpacing(0f, 1.15f);
        option.setMinHeight(dp(48));
        option.setPadding(dp(4), dp(8), dp(4), dp(8));
        option.setTag(value);
        return option;
    }

    private TextView sectionLabel(int textResource) {
        TextView label = new TextView(this);
        label.setText(loc(textResource));
        label.setTextSize(17f);
        label.setTextColor(COLOR_ACCENT);
        label.setTypeface(Typeface.DEFAULT_BOLD);
        label.setLineSpacing(0f, 1.15f);
        label.setAccessibilityHeading(true);
        label.setPadding(0, dp(16), 0, dp(4));
        return label;
    }

    private void styleButton(Button button) {
        button.setAllCaps(false);
        button.setTextSize(16f);
        button.setMinHeight(dp(48));
    }

    private void styleNote(TextView view) {
        view.setTextSize(14f);
        view.setTextColor(COLOR_TEXT_SECONDARY);
        view.setLineSpacing(0f, 1.18f);
    }

    private GradientDrawable roundedRect(int fillColor, int strokeColor, int radiusDp) {
        GradientDrawable shape = new GradientDrawable();
        shape.setShape(GradientDrawable.RECTANGLE);
        shape.setColor(fillColor);
        shape.setCornerRadius(dp(radiusDp));
        shape.setStroke(dp(1), strokeColor);
        return shape;
    }

    private void setResultText(String text, int tone) {
        if (resultView == null) {
            return;
        }
        int fillColor = COLOR_RESULT_NEUTRAL_FILL;
        int strokeColor = COLOR_RESULT_NEUTRAL_STROKE;
        if (tone == TONE_OK) {
            fillColor = COLOR_RESULT_OK_FILL;
            strokeColor = COLOR_RESULT_OK_STROKE;
        } else if (tone == TONE_WARN) {
            fillColor = COLOR_RESULT_WARN_FILL;
            strokeColor = COLOR_RESULT_WARN_STROKE;
        } else if (tone == TONE_STOP) {
            fillColor = COLOR_RESULT_STOP_FILL;
            strokeColor = COLOR_RESULT_STOP_STROKE;
        }
        resultView.setText(text);
        resultView.setBackground(roundedRect(fillColor, strokeColor, 12));
        resultView.setTextColor(COLOR_TEXT_PRIMARY);
    }

    private int serviceLabel(String serviceId) {
        if ("facebook".equals(serviceId)) {
            return R.string.service_facebook;
        }
        if ("instagram".equals(serviceId)) {
            return R.string.service_instagram;
        }
        if ("youtube".equals(serviceId)) {
            return R.string.service_youtube;
        }
        if ("zalo".equals(serviceId)) {
            return R.string.service_zalo;
        }
        return R.string.service_tiktok;
    }

    private int kindLabel(String kindId) {
        if ("short".equals(kindId)) {
            return R.string.kind_short;
        }
        if ("ordinary".equals(kindId)) {
            return R.string.kind_ordinary;
        }
        if ("chat".equals(kindId)) {
            return R.string.kind_chat;
        }
        return R.string.kind_call;
    }

    private String selectedTag(RadioGroup group) {
        int checkedId = group.getCheckedRadioButtonId();
        if (checkedId == -1) {
            return null;
        }
        View selected = group.findViewById(checkedId);
        if (selected == null) {
            return null;
        }
        Object tag = selected.getTag();
        return tag instanceof String ? (String) tag : null;
    }

    private void selectRadioWithTag(RadioGroup group, String tagValue) {
        if (tagValue == null) {
            return;
        }
        for (int index = 0; index < group.getChildCount(); index++) {
            View child = group.getChildAt(index);
            if (tagValue.equals(child.getTag())) {
                group.check(child.getId());
                return;
            }
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putBoolean(KEY_CONSENT, consentCheck.isChecked());
        outState.putBoolean(KEY_PREVIEW_ACTIVE, previewActive);
        outState.putString(KEY_SERVICE, selectedTag(serviceGroup));
        outState.putString(KEY_KIND, selectedTag(kindGroup));
        outState.putString(KEY_HOUR, hourInput.getText().toString());
        outState.putBoolean(KEY_SIGNAL, signalSwitch.isChecked());
        outState.putString(KEY_RESULT, resultView.getText().toString());
        outState.putString(KEY_POLICY_STATUS, policyStatusView.getText().toString());
        // Never save pairing code, token, or label to disk or saved state.
    }

    private void restoreState(Bundle savedState) {
        suppressCallbacks = true;
        try {
            consentCheck.setChecked(savedState.getBoolean(KEY_CONSENT, false));
            previewActive = savedState.getBoolean(KEY_PREVIEW_ACTIVE, false);
            selectRadioWithTag(serviceGroup, savedState.getString(KEY_SERVICE));
            selectRadioWithTag(kindGroup, savedState.getString(KEY_KIND));
            hourInput.setText(savedState.getString(KEY_HOUR, ""));
            signalSwitch.setChecked(savedState.getBoolean(KEY_SIGNAL, false));
            setResultText(savedState.getString(KEY_RESULT, ""), TONE_NEUTRAL);
            policyStatusView.setText(savedState.getString(KEY_POLICY_STATUS, ""));
            familyCodeInput.setText("");
            if (previewActive) {
                controls.setVisibility(View.VISIBLE);
                if (session.policy != null) {
                    policy = session.policy;
                    policyStatusView.setText(session.policyFromLab
                            ? loc(R.string.policy_lab_loaded, policy.revision)
                            : loc(R.string.policy_loaded, policy.revision));
                } else {
                    cancelAutoSync();
                    session.clearAll();
                    try {
                        policy = loadPolicy();
                        session.policy = policy;
                        session.policyFromLab = false;
                        session.familyStatus = loc(R.string.family_status_unpaired);
                        policyStatusView.setText(
                                loc(R.string.policy_loaded, policy.revision));
                        setResultText(loc(R.string.result_prompt), TONE_NEUTRAL);
                    } catch (Exception error) {
                        handlePolicyError(error);
                    }
                }
                if (session.familyStatus == null) {
                    session.familyStatus = loc(R.string.family_status_unpaired);
                }
                updateFamilyUi();
            } else {
                controls.setVisibility(View.GONE);
                updateFamilyUi();
            }
            updateNoticeUi();
            updateStartEnabled();
        } finally {
            suppressCallbacks = false;
        }
    }

    private String safeMessage(Exception error) {
        String message = error.getMessage();
        if (message == null || message.trim().length() == 0) {
            return error.getClass().getSimpleName();
        }
        return message;
    }

    private boolean isVietnamese() {
        Locale locale = Locale.getDefault();
        return locale != null && "vi".equalsIgnoreCase(locale.getLanguage());
    }

    private String loc(int enRes, Object... args) {
        int res = isVietnamese() ? viResourceFor(enRes) : enRes;
        if (args == null || args.length == 0) {
            return getResources().getString(res);
        }
        return getResources().getString(res, args);
    }

    private int viResourceFor(int enRes) {
        if (enRes == R.string.title_lab) {
            return R.string.title_lab_vi;
        }
        if (enRes == R.string.lab_disclosure) {
            return R.string.lab_disclosure_vi;
        }
        if (enRes == R.string.consent_label) {
            return R.string.consent_label_vi;
        }
        if (enRes == R.string.start_preview) {
            return R.string.start_preview_vi;
        }
        if (enRes == R.string.stop_reset) {
            return R.string.stop_reset_vi;
        }
        if (enRes == R.string.policy_loaded) {
            return R.string.policy_loaded_vi;
        }
        if (enRes == R.string.policy_lab_loaded) {
            return R.string.policy_lab_loaded_vi;
        }
        if (enRes == R.string.policy_load_error) {
            return R.string.policy_load_error_vi;
        }
        if (enRes == R.string.section_service) {
            return R.string.section_service_vi;
        }
        if (enRes == R.string.section_content) {
            return R.string.section_content_vi;
        }
        if (enRes == R.string.kind_short) {
            return R.string.kind_short_vi;
        }
        if (enRes == R.string.kind_ordinary) {
            return R.string.kind_ordinary_vi;
        }
        if (enRes == R.string.kind_chat) {
            return R.string.kind_chat_vi;
        }
        if (enRes == R.string.kind_call) {
            return R.string.kind_call_vi;
        }
        if (enRes == R.string.hour_label) {
            return R.string.hour_label_vi;
        }
        if (enRes == R.string.hour_hint) {
            return R.string.hour_hint_vi;
        }
        if (enRes == R.string.signal_label) {
            return R.string.signal_label_vi;
        }
        if (enRes == R.string.signal_note) {
            return R.string.signal_note_vi;
        }
        if (enRes == R.string.section_family) {
            return R.string.section_family_vi;
        }
        if (enRes == R.string.family_note) {
            return R.string.family_note_vi;
        }
        if (enRes == R.string.family_code_hint) {
            return R.string.family_code_hint_vi;
        }
        if (enRes == R.string.family_pair) {
            return R.string.family_pair_vi;
        }
        if (enRes == R.string.family_sync) {
            return R.string.family_sync_vi;
        }
        if (enRes == R.string.family_unpair) {
            return R.string.family_unpair_vi;
        }
        if (enRes == R.string.family_auto_label) {
            return R.string.family_auto_label_vi;
        }
        if (enRes == R.string.family_auto_note) {
            return R.string.family_auto_note_vi;
        }
        if (enRes == R.string.family_last_sync) {
            return R.string.family_last_sync_vi;
        }
        if (enRes == R.string.family_last_sync_never) {
            return R.string.family_last_sync_never_vi;
        }
        if (enRes == R.string.family_status_unpaired) {
            return R.string.family_status_unpaired_vi;
        }
        if (enRes == R.string.family_synced) {
            return R.string.family_synced_vi;
        }
        if (enRes == R.string.family_revoked) {
            return R.string.family_revoked_vi;
        }
        if (enRes == R.string.family_code_required) {
            return R.string.family_code_required_vi;
        }
        if (enRes == R.string.family_pair_offline) {
            return R.string.family_pair_offline_vi;
        }
        if (enRes == R.string.family_pair_rejected) {
            return R.string.family_pair_rejected_vi;
        }
        if (enRes == R.string.family_pair_rate_limited) {
            return R.string.family_pair_rate_limited_vi;
        }
        if (enRes == R.string.family_pair_http) {
            return R.string.family_pair_http_vi;
        }
        if (enRes == R.string.family_pair_invalid_response) {
            return R.string.family_pair_invalid_response_vi;
        }
        if (enRes == R.string.family_paired_not_acked_offline) {
            return R.string.family_paired_not_acked_offline_vi;
        }
        if (enRes == R.string.family_paired_not_acked_http) {
            return R.string.family_paired_not_acked_http_vi;
        }
        if (enRes == R.string.family_paired_not_acked_invalid) {
            return R.string.family_paired_not_acked_invalid_vi;
        }
        if (enRes == R.string.family_sync_offline) {
            return R.string.family_sync_offline_vi;
        }
        if (enRes == R.string.family_sync_http) {
            return R.string.family_sync_http_vi;
        }
        if (enRes == R.string.family_sync_invalid) {
            return R.string.family_sync_invalid_vi;
        }
        if (enRes == R.string.family_sync_ack_offline) {
            return R.string.family_sync_ack_offline_vi;
        }
        if (enRes == R.string.family_sync_ack_http) {
            return R.string.family_sync_ack_http_vi;
        }
        if (enRes == R.string.family_sync_ack_invalid) {
            return R.string.family_sync_ack_invalid_vi;
        }
        if (enRes == R.string.family_ack_conflict) {
            return R.string.family_ack_conflict_vi;
        }
        if (enRes == R.string.family_unpaired_local) {
            return R.string.family_unpaired_local_vi;
        }
        if (enRes == R.string.family_unpaired_offline) {
            return R.string.family_unpaired_offline_vi;
        }
        if (enRes == R.string.family_unpaired_ok) {
            return R.string.family_unpaired_ok_vi;
        }
        if (enRes == R.string.family_unpaired_http) {
            return R.string.family_unpaired_http_vi;
        }
        if (enRes == R.string.family_cleanup_pending) {
            return R.string.family_cleanup_pending_vi;
        }
        if (enRes == R.string.family_cleanup_failed) {
            return R.string.family_cleanup_failed_vi;
        }
        if (enRes == R.string.section_request) {
            return R.string.section_request_vi;
        }
        if (enRes == R.string.family_request_note) {
            return R.string.family_request_note_vi;
        }
        if (enRes == R.string.family_request_button) {
            return R.string.family_request_button_vi;
        }
        if (enRes == R.string.family_request_select_service) {
            return R.string.family_request_select_service_vi;
        }
        if (enRes == R.string.family_request_sent) {
            return R.string.family_request_sent_vi;
        }
        if (enRes == R.string.family_request_duplicate) {
            return R.string.family_request_duplicate_vi;
        }
        if (enRes == R.string.family_request_offline) {
            return R.string.family_request_offline_vi;
        }
        if (enRes == R.string.family_request_http) {
            return R.string.family_request_http_vi;
        }
        if (enRes == R.string.family_request_invalid) {
            return R.string.family_request_invalid_vi;
        }
        if (enRes == R.string.evaluate_button) {
            return R.string.evaluate_button_vi;
        }
        if (enRes == R.string.result_prompt) {
            return R.string.result_prompt_vi;
        }
        if (enRes == R.string.validation_required) {
            return R.string.validation_required_vi;
        }
        if (enRes == R.string.validation_hour) {
            return R.string.validation_hour_vi;
        }
        if (enRes == R.string.reason_paused) {
            return R.string.reason_paused_vi;
        }
        if (enRes == R.string.reason_blocked) {
            return R.string.reason_blocked_vi;
        }
        if (enRes == R.string.reason_limited) {
            return R.string.reason_limited_vi;
        }
        if (enRes == R.string.reason_unavailable) {
            return R.string.reason_unavailable_vi;
        }
        if (enRes == R.string.reason_allowed) {
            return R.string.reason_allowed_vi;
        }
        if (enRes == R.string.result_format) {
            return R.string.result_format_vi;
        }
        if (enRes == R.string.unknown_status) {
            return R.string.unknown_status_vi;
        }
        if (enRes == R.string.family_decision_approved) {
            return R.string.family_decision_approved_vi;
        }
        if (enRes == R.string.family_decision_pending) {
            return R.string.family_decision_pending_vi;
        }
        if (enRes == R.string.family_decision_denied) {
            return R.string.family_decision_denied_vi;
        }
        if (enRes == R.string.family_decision_ended) {
            return R.string.family_decision_ended_vi;
        }
        if (enRes == R.string.family_decision_no_request) {
            return R.string.family_decision_no_request_vi;
        }
        if (enRes == R.string.family_decision_unavailable) {
            return R.string.family_decision_unavailable_vi;
        }
        if (enRes == R.string.family_decision_select_service) {
            return R.string.family_decision_select_service_vi;
        }
        if (enRes == R.string.family_detail_minutes_remaining) {
            return R.string.family_detail_minutes_remaining_vi;
        }
        if (enRes == R.string.family_detail_remaining) {
            return R.string.family_detail_remaining_vi;
        }
        if (enRes == R.string.family_detail_minutes) {
            return R.string.family_detail_minutes_vi;
        }
        if (enRes == R.string.family_detail_sync_hint) {
            return R.string.family_detail_sync_hint_vi;
        }
        if (enRes == R.string.family_detail_stale_hint) {
            return R.string.family_detail_stale_hint_vi;
        }
        if (enRes == R.string.service_facebook) {
            return R.string.service_facebook_vi;
        }
        if (enRes == R.string.service_instagram) {
            return R.string.service_instagram_vi;
        }
        if (enRes == R.string.service_youtube) {
            return R.string.service_youtube_vi;
        }
        if (enRes == R.string.service_zalo) {
            return R.string.service_zalo_vi;
        }
        if (enRes == R.string.service_tiktok) {
            return R.string.service_tiktok_vi;
        }
        if (enRes == R.string.family_code_label) {
            return R.string.family_code_label_vi;
        }
        if (enRes == R.string.section_result) {
            return R.string.section_result_vi;
        }
        if (enRes == R.string.result_status_paused) {
            return R.string.result_status_paused_vi;
        }
        if (enRes == R.string.result_status_blocked) {
            return R.string.result_status_blocked_vi;
        }
        if (enRes == R.string.result_status_limited) {
            return R.string.result_status_limited_vi;
        }
        if (enRes == R.string.result_status_unavailable) {
            return R.string.result_status_unavailable_vi;
        }
        if (enRes == R.string.result_status_allowed) {
            return R.string.result_status_allowed_vi;
        }
        if (enRes == R.string.result_status_unknown) {
            return R.string.result_status_unknown_vi;
        }
        return enRes;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
