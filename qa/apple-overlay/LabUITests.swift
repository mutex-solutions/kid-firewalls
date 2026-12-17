import XCTest

/// Offline UI smoke for the KidFirewallLab app (org.kidfw.lab).
/// Separate UI testing bundle; no product imports or app edits.
final class LabUITests: XCTestCase {

    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    // Set the language and text size for this test process only.
    func testVietnameseLargeText() {
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages", "(vi)", "-AppleLocale", "vi_VN",
                                "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryXXXL"]
        app.launch()
        let consent = switchWithLabel(app, containing: "Tôi hiểu đây là bản mô phỏng")
        let enter = app.buttons["Vào bản mô phỏng"]
        XCTAssertTrue(consent.waitForExistence(timeout: 10))
        XCTAssertTrue(enter.waitForExistence(timeout: 10))
        XCTAssertFalse(isSwitchOn(consent))
        XCTAssertFalse(enter.isEnabled)
        XCTAssertTrue(enableFamilyConsent(in: app, consentSwitch: consent, enterButton: enter))
        XCTAssertTrue(reveal(enter, in: app))
        enter.tap()
        let family = app.staticTexts["Bảng điều khiển gia đình"]
        XCTAssertTrue(family.waitForExistence(timeout: 8))
        XCTAssertTrue(reveal(family, in: app))
        attachScreenshot(app, named: "r10-vi-large-text")
        let reset = app.buttons["Đặt lại"]
        XCTAssertTrue(reset.waitForExistence(timeout: 5))
        reset.tap()
        XCTAssertTrue(enter.waitForExistence(timeout: 5))
        XCTAssertFalse(enter.isEnabled)
    }

    /// Consent gate starts closed, opens explicitly, shows the bundled policy,
    /// and Reset returns to the closed consent gate.
    func testConsentGatePolicyAndReset() {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]

        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(enterButton.waitForExistence(timeout: 10), "Enter button should exist")
        XCTAssertFalse(isSwitchOn(consentSwitch), "Consent switch must start off")
        XCTAssertFalse(enterButton.isEnabled, "Enter must be disabled before consent")
        attachScreenshot(app, named: "01-consent-initial")

        XCTAssertTrue(reveal(consentSwitch, in: app), "Consent switch should be reachable")
        consentSwitch.tap()
        XCTAssertTrue(waitUntil { isSwitchOn(consentSwitch) }, "Consent switch should turn on")
        XCTAssertTrue(waitUntil { enterButton.isEnabled }, "Enter should be enabled after consent")
        attachScreenshot(app, named: "02-consent-acknowledged")

        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()

        let policyTitle = app.staticTexts["Bundled lab policy"]
        XCTAssertTrue(policyTitle.waitForExistence(timeout: 5), "Bundled policy card should appear")
        XCTAssertTrue(reveal(policyTitle, in: app), "Policy card should be reachable")
        for value in ["kidfw.lab/1", "#1", "21:00 - 07:00"] {
            XCTAssertTrue(app.staticTexts[value].exists, "Policy summary should include \(value)")
        }
        let serviceRules = app.staticTexts["Service rules"]
        XCTAssertTrue(reveal(serviceRules, in: app), "Service rules should be reachable by scrolling")
        XCTAssertTrue(app.staticTexts["facebook"].exists, "Service rules should list facebook")
        attachScreenshot(app, named: "03-home-policy")

        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(resetButton.waitForExistence(timeout: 5), "Reset toolbar button should exist")
        resetButton.tap()

        XCTAssertTrue(enterButton.waitForExistence(timeout: 5), "Reset should return to consent")
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 5))
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Reset should turn consent off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Reset should disable Enter")
        XCTAssertTrue(app.staticTexts["What this preview is"].exists, "Consent content should be shown again")
    }

    /// facebook + Short video: mock signal off yields "Limit unavailable",
    /// turning it on yields "Limited", then Reset returns to consent.
    func testFacebookShortVideoSignalOffOnAndReset() {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(reveal(consentSwitch, in: app), "Consent switch should be reachable")
        consentSwitch.tap()
        XCTAssertTrue(waitUntil { isSwitchOn(consentSwitch) }, "Consent switch should turn on")
        XCTAssertTrue(waitUntil { enterButton.isEnabled }, "Enter should be enabled after consent")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()

        XCTAssertTrue(app.staticTexts["Bundled lab policy"].waitForExistence(timeout: 5), "Home should load")
        XCTAssertTrue(app.staticTexts["No result yet"].exists, "Placeholder should show before inputs are chosen")

        chooseMenuOption(app, currentLabel: "Choose a service", option: "facebook")
        chooseMenuOption(app, currentLabel: "Choose a content type", option: "Short video")

        let signalSwitch = switchWithLabel(app, containing: "Mock signal")
        let unavailableTitle = app.staticTexts["Limit unavailable"]
        let limitedTitle = app.staticTexts["Limited"]

        XCTAssertTrue(unavailableTitle.waitForExistence(timeout: 5), "Signal off should show Limit unavailable")
        XCTAssertTrue(reveal(signalSwitch, in: app), "Signal switch should be reachable")
        XCTAssertFalse(isSwitchOn(signalSwitch), "Mock signal must start off")
        XCTAssertTrue(reveal(unavailableTitle, in: app), "Result title should be reachable")
        XCTAssertTrue(unavailableTitle.isHittable, "Result title should be visible")
        attachScreenshot(app, named: "04-signal-off-limit-unavailable")

        XCTAssertTrue(reveal(signalSwitch, in: app), "Signal switch should be reachable again")
        signalSwitch.tap()
        XCTAssertTrue(waitUntil { isSwitchOn(signalSwitch) }, "Mock signal should turn on")
        XCTAssertTrue(limitedTitle.waitForExistence(timeout: 5), "Signal on should show Limited")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Limited title should be reachable")
        XCTAssertTrue(waitUntil { !unavailableTitle.exists }, "Previous result title should disappear")
        attachScreenshot(app, named: "05-signal-on-limited")

        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(resetButton.waitForExistence(timeout: 5), "Reset toolbar button should exist")
        resetButton.tap()

        XCTAssertTrue(enterButton.waitForExistence(timeout: 5), "Reset should return to consent")
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 5))
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Reset should turn consent off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Reset should disable Enter")
    }

    /// zalo + Call: Allowed at the daytime default (12:00), Paused when the
    /// slider moves into the bedtime window (23:00), then Allowed again after
    /// returning to a daytime hour; Reset returns to the closed consent gate.
    func testZaloCallBedtimeAndReset() {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(reveal(consentSwitch, in: app), "Consent switch should be reachable")
        consentSwitch.tap()
        XCTAssertTrue(waitUntil { isSwitchOn(consentSwitch) }, "Consent switch should turn on")
        XCTAssertTrue(waitUntil { enterButton.isEnabled }, "Enter should be enabled after consent")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()

        XCTAssertTrue(app.staticTexts["Bundled lab policy"].waitForExistence(timeout: 5), "Home should load")

        chooseMenuOption(app, currentLabel: "Choose a service", option: "zalo")
        chooseMenuOption(app, currentLabel: "Choose a content type", option: "Call")

        let allowedTitle = app.staticTexts["Allowed"]
        let pausedTitle = app.staticTexts["Paused"]
        let slider = app.sliders.firstMatch

        XCTAssertTrue(allowedTitle.waitForExistence(timeout: 5), "Daytime default should show Allowed")
        XCTAssertTrue(slider.waitForExistence(timeout: 5), "Sample hour slider should exist")
        XCTAssertTrue(waitUntil { (slider.value as? String) == "12:00" }, "Slider should start at the daytime default")
        XCTAssertTrue(reveal(allowedTitle, in: app), "Allowed title should be reachable")
        attachScreenshot(app, named: "06-day-call")

        XCTAssertTrue(reveal(slider, in: app), "Slider should be reachable for bedtime")
        slider.adjust(toNormalizedSliderPosition: 1.0)
        XCTAssertTrue(waitUntil { pausedTitle.exists && !allowedTitle.exists }, "23:00 should show Paused instead of Allowed")
        XCTAssertTrue(waitUntil { (slider.value as? String) == "23:00" }, "Slider should reach 23:00")
        XCTAssertTrue(reveal(pausedTitle, in: app), "Paused title should be reachable")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Allowed should not linger during bedtime")
        attachScreenshot(app, named: "07-bedtime-call")

        XCTAssertTrue(reveal(slider, in: app), "Slider should be reachable for daytime restore")
        slider.adjust(toNormalizedSliderPosition: 0.5)
        XCTAssertTrue(waitUntil { allowedTitle.exists && !pausedTitle.exists }, "Returning to daytime should restore Allowed")
        XCTAssertTrue(reveal(allowedTitle, in: app), "Restored Allowed title should be reachable")
        XCTAssertTrue(waitUntil { (slider.value as? String) != "23:00" }, "Slider should have left bedtime")
        attachScreenshot(app, named: "08-day-restored")

        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(resetButton.waitForExistence(timeout: 5), "Reset toolbar button should exist")
        resetButton.tap()

        XCTAssertTrue(enterButton.waitForExistence(timeout: 5), "Reset should return to consent")
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 5))
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Reset should turn consent off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Reset should disable Enter")
    }

    /// Opens the lab transparency notes from the consent screen before any
    /// consent and verifies the real/simulated split with the explicit
    /// no-blocking wording; then opts in, enters the policy and relaunches
    /// the app without Reset, so the fresh launch must show the closed
    /// consent gate with consent off, Enter disabled and the policy gone.
    func testTransparencyAndFreshLaunch() {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(enterButton.waitForExistence(timeout: 10), "Enter button should exist")
        XCTAssertFalse(isSwitchOn(consentSwitch), "Consent switch must start off")
        XCTAssertFalse(enterButton.isEnabled, "Enter must be disabled before consent")

        let transparencyButton = app.buttons["Read the lab transparency notes"]
        XCTAssertTrue(transparencyButton.waitForExistence(timeout: 5), "Transparency button should exist")
        XCTAssertTrue(reveal(transparencyButton, in: app), "Transparency button should be reachable")
        transparencyButton.tap()

        let realHeading = app.staticTexts["Real in this preview"]
        let simulatedHeading = app.staticTexts["Simulated in this preview"]
        XCTAssertTrue(realHeading.waitForExistence(timeout: 5), "Transparency sheet should show the real heading")
        XCTAssertTrue(reveal(realHeading, in: app), "Real heading should be reachable")
        XCTAssertTrue(reveal(simulatedHeading, in: app), "Simulated heading should be reachable")
        let noBlockingLine = app.staticTexts["No real blocking, filtering, monitoring or device management happens anywhere."]
        XCTAssertTrue(noBlockingLine.waitForExistence(timeout: 5), "Explicit no-blocking statement should exist")
        XCTAssertTrue(reveal(noBlockingLine, in: app), "No-blocking statement should be reachable")
        attachScreenshot(app, named: "09-transparency")

        let closeButton = app.buttons["Close"]
        XCTAssertTrue(closeButton.waitForExistence(timeout: 5), "Close button should exist")
        closeButton.tap()

        XCTAssertTrue(waitUntil { consentSwitch.exists && !isSwitchOn(consentSwitch) }, "Consent must stay off after closing the sheet")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Enter must stay disabled after closing the sheet")

        XCTAssertTrue(reveal(consentSwitch, in: app), "Consent switch should be reachable")
        consentSwitch.tap()
        XCTAssertTrue(waitUntil { isSwitchOn(consentSwitch) }, "Consent switch should turn on")
        XCTAssertTrue(waitUntil { enterButton.isEnabled }, "Enter should be enabled after consent")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()
        XCTAssertTrue(app.staticTexts["Bundled lab policy"].waitForExistence(timeout: 5), "Home should load with the bundled policy")

        // Leave the session active: terminate and relaunch, never Reset.
        app.terminate()
        app.launch()

        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Fresh launch should show the consent gate")
        XCTAssertTrue(enterButton.waitForExistence(timeout: 10), "Enter button should exist after relaunch")
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Fresh launch must reset consent to off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Fresh launch must disable Enter")
        XCTAssertFalse(app.staticTexts["Bundled lab policy"].exists, "Policy must not be visible after relaunch")
        XCTAssertTrue(app.staticTexts["What this preview is"].exists, "Consent content should be shown again")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable on the fresh consent gate")
        attachScreenshot(app, named: "10-fresh-consent")
    }

    // MARK: - Helpers

    private func launchApp() -> XCUIApplication {
        let app = XCUIApplication()
        app.launch()
        return app
    }

    private func switchWithLabel(_ app: XCUIApplication, containing text: String) -> XCUIElement {
        app.switches.matching(NSPredicate(format: "label CONTAINS %@", text)).firstMatch
    }

    private func chooseMenuOption(_ app: XCUIApplication, currentLabel: String, option: String) {
        let picker = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", currentLabel)).firstMatch
        XCTAssertTrue(reveal(picker, in: app), "Picker \(currentLabel) should be reachable")
        picker.tap()
        let item = app.buttons.matching(NSPredicate(format: "label == %@", option)).firstMatch
        XCTAssertTrue(item.waitForExistence(timeout: 5), "Menu option \(option) should appear")
        item.tap()
        XCTAssertTrue(
            waitUntil {
                app.buttons.matching(NSPredicate(format: "label CONTAINS %@", option)).firstMatch.exists
            },
            "Picker should show \(option)"
        )
    }

    private func isSwitchOn(_ element: XCUIElement) -> Bool {
        guard let value = element.value as? String else { return false }
        return value == "1" || value.lowercased() == "on"
    }

    private func waitUntil(timeout: TimeInterval = 5, _ condition: () -> Bool) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        }
        return condition()
    }

    /// Scrolls the app until the element is hittable (handles compact iPhone
    /// layouts where controls and result titles sit below the fold).
    @discardableResult
    private func reveal(_ element: XCUIElement, in app: XCUIApplication, maxSwipes: Int = 12) -> Bool {
        if !element.exists {
            _ = element.waitForExistence(timeout: 5)
        }
        if element.exists && element.isHittable { return true }
        for _ in 0..<maxSwipes {
            if element.exists {
                let screen = app.windows.firstMatch.frame
                let frame = element.frame
                drag(app, up: frame.midY >= screen.midY)
            } else {
                drag(app, up: true)
            }
            if element.exists && element.isHittable { return true }
        }
        return element.exists && element.isHittable
    }

    /// Vertical drag near the left edge so the scroll gesture avoids switches,
    /// pickers and the hour slider.
    private func drag(_ app: XCUIApplication, up: Bool) {
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.08, dy: up ? 0.78 : 0.30))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.08, dy: up ? 0.32 : 0.78))
        start.press(forDuration: 0.05, thenDragTo: end)
    }

    /// App-only synthetic screenshot attached to the test result.
    private func attachScreenshot(_ app: XCUIApplication, named name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    // MARK: - Family Console integration round trip

    /// Full synthetic Family Console round trip against the test-only external
    /// driver on http://127.0.0.1:18746/step. The driver is called only from
    /// the UI test runner process; the app under test never accesses it.
    func testFamilyRoundTrip() throws {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(enterButton.waitForExistence(timeout: 10), "Enter button should exist")
        XCTAssertFalse(isSwitchOn(consentSwitch), "Consent switch must start off")
        XCTAssertFalse(enterButton.isEnabled, "Enter must be disabled before consent")

        XCTAssertTrue(
            enableFamilyConsent(in: app, consentSwitch: consentSwitch, enterButton: enterButton),
            "Consent switch should turn on and enable Enter"
        )
        XCTAssertTrue(isSwitchOn(consentSwitch), "Consent switch should turn on")
        XCTAssertTrue(enterButton.isEnabled, "Enter should be enabled after consent")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()

        let policyTitle = app.staticTexts["Bundled lab policy"]
        XCTAssertTrue(policyTitle.waitForExistence(timeout: 5), "Home should load the bundled policy")
        let familyHeading = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Family Console")).firstMatch
        XCTAssertTrue(reveal(familyHeading, in: app), "Family Console section should be reachable")

        chooseMenuOption(app, currentLabel: "Choose a service", option: "facebook")
        chooseMenuOption(app, currentLabel: "Choose a content type", option: "Short video")
        let hourSlider = app.sliders.firstMatch
        XCTAssertTrue(hourSlider.waitForExistence(timeout: 5), "Sample hour slider should exist")
        XCTAssertTrue(waitUntil { (hourSlider.value as? String) == "12:00" }, "Sample hour should be 12:00")
        let signalSwitch = switchWithLabel(app, containing: "Mock signal")
        XCTAssertTrue(reveal(signalSwitch, in: app), "Mock signal switch should be reachable")
        if !isSwitchOn(signalSwitch) {
            signalSwitch.tap()
        }
        XCTAssertTrue(waitUntil { isSwitchOn(signalSwitch) }, "Mock signal should turn on")

        let limitedTitle = app.staticTexts["Limited"]
        let allowedTitle = app.staticTexts["Allowed"]

        // Step 1: begin (after consent), pair, and expect the exact synced status.
        let begin = try familyDriverStep("begin")
        guard let label = begin.label, let code = begin.code, let revision = begin.revision else {
            throw FamilyDriverError.malformedResponse("begin")
        }
        enterCode(code, in: app)
        let pairButton = familyButton(in: app, identifier: "family.pair")
        XCTAssertTrue(reveal(pairButton, in: app), "Pair button should be reachable")
        XCTAssertTrue(pairButton.isEnabled, "Pair should be enabled after consent and code entry")
        pairButton.tap()

        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(revision)", timeout: 15),
            "Pairing should show the synced label and revision"
        )
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should be cleared after pairing")
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Facebook short video should be limited at the initial revision")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Limited result should be reachable")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Facebook short video must not be allowed at the initial revision")
        _ = reveal(familyStatusElement(in: app), in: app)
        attachScreenshot(app, named: "family-synced")

        // Step 2: publish (allow), sync, and verify the allowed sample.
        let published = try familyDriverStep("publish")
        guard let secondRevision = published.revision else {
            throw FamilyDriverError.malformedResponse("publish")
        }
        XCTAssertEqual(secondRevision, revision + 1, "Publish should advance to the next revision")
        tapFamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(secondRevision)", timeout: 15),
            "Sync should show the published label and revision"
        )
        XCTAssertTrue(waitUntil(timeout: 5) { allowedTitle.exists }, "Published policy should allow facebook short video")
        XCTAssertTrue(reveal(allowedTitle, in: app), "Allowed result should be reachable")
        XCTAssertTrue(waitUntil { !limitedTitle.exists }, "Limited result should disappear after the published change")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared")
        attachScreenshot(app, named: "family-first-allowed")

        // Step 3: rollback, sync, and verify the limit is restored.
        let rolledBack = try familyDriverStep("rollback")
        guard let thirdRevision = rolledBack.revision else {
            throw FamilyDriverError.malformedResponse("rollback")
        }
        XCTAssertEqual(thirdRevision, secondRevision + 1, "Rollback should publish a new revision")
        tapFamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(thirdRevision)", timeout: 15),
            "Sync should show the rolled-back label and revision"
        )
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Rollback should restore the facebook limit")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Restored limited result should be reachable")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Allowed result should disappear after rollback")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared after rollback")
        _ = reveal(familyStatusElement(in: app), in: app)
        attachScreenshot(app, named: "family-restored")

        // Step 4: console revoke, sync reports revoked, bundled preview is restored.
        _ = try familyDriverStep("revoke")
        tapFamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitUntil(timeout: 15) { familyStatusText(in: app).contains("Pairing revoked") },
            "Syncing a revoked pairing should report Pairing revoked"
        )
        XCTAssertTrue(
            waitUntil(timeout: 5) { !isFamilyControlActive(familyButton(in: app, identifier: "family.sync")) },
            "Sync now should be disabled or hidden after revoke"
        )
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Bundled preview should restore the facebook limit")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Bundled limited result should be reachable")
        XCTAssertTrue(waitUntil(timeout: 5) { app.staticTexts["#1"].exists }, "Bundled policy revision should be shown after revoke")
        XCTAssertTrue(waitUntil { !app.staticTexts["#\(thirdRevision)"].exists }, "Revoked policy revision should no longer be shown")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared after revoke")
        _ = reveal(familyStatusElement(in: app), in: app)
        attachScreenshot(app, named: "family-revoked")

        // Step 5: fresh code, re-pair, then unpair locally and on the server.
        let again = try familyDriverStep("again")
        guard let secondLabel = again.label, let secondCode = again.code, let againRevision = again.revision else {
            throw FamilyDriverError.malformedResponse("again")
        }
        XCTAssertEqual(againRevision, thirdRevision, "Re-pairing should use the current revision")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should be empty before re-pairing")
        let rePairButton = familyButton(in: app, identifier: "family.pair")
        XCTAssertTrue(reveal(rePairButton, in: app), "Pair button should be reachable for re-pairing")
        XCTAssertFalse(rePairButton.isEnabled, "Pair should be disabled before fresh code entry")
        enterCode(secondCode, in: app)
        let rePairAfterEntry = familyButton(in: app, identifier: "family.pair")
        XCTAssertTrue(reveal(rePairAfterEntry, in: app), "Pair button should be reachable after code entry")
        XCTAssertTrue(rePairAfterEntry.isEnabled, "Pair should be enabled after fresh code entry")
        rePairAfterEntry.tap()
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(secondLabel) · r\(againRevision)", timeout: 15),
            "Re-pairing should show the synced label and revision"
        )
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should be cleared after re-pairing")
        tapFamilyButton(in: app, identifier: "family.unpair", name: "Unpair")
        XCTAssertTrue(
            waitUntil(timeout: 10) {
                !isFamilyControlActive(familyButton(in: app, identifier: "family.sync"))
                    && !isFamilyControlActive(familyButton(in: app, identifier: "family.unpair"))
            },
            "Local paired controls should be disabled or hidden after unpair"
        )

        // Step 6: driver confirms server unpair, then Reset closes consent.
        let done = try familyDriverStep("done")
        XCTAssertTrue(done.ok == true, "Driver should confirm the server-side unpair")
        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(reveal(resetButton, in: app), "Reset toolbar button should be reachable")
        resetButton.tap()
        XCTAssertTrue(enterButton.waitForExistence(timeout: 5), "Reset should return to consent")
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 5), "Consent switch should be shown after Reset")
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Reset should turn consent off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Reset should disable Enter")
        XCTAssertTrue(app.staticTexts["What this preview is"].exists, "Consent content should be shown after Reset")
    }

    // MARK: - Auto-sync end-to-end

    /// Automatic sync round trip against the isolated test-only driver on
    /// http://127.0.0.1:18746/step. The driver is called only from the UI test
    /// runner process; the app under test never accesses it.
    func testR7AutoSync() throws {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(enterButton.waitForExistence(timeout: 10), "Enter button should exist")
        XCTAssertFalse(isSwitchOn(consentSwitch), "Consent switch must start off")
        XCTAssertFalse(enterButton.isEnabled, "Enter must be disabled before consent")

        XCTAssertTrue(
            enableFamilyConsent(in: app, consentSwitch: consentSwitch, enterButton: enterButton),
            "Consent switch should turn on and enable Enter"
        )
        XCTAssertTrue(isSwitchOn(consentSwitch), "Consent switch should turn on")
        XCTAssertTrue(enterButton.isEnabled, "Enter should be enabled after consent")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()

        XCTAssertTrue(app.staticTexts["Bundled lab policy"].waitForExistence(timeout: 5), "Home should load the bundled policy")
        let familyHeading = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Family Console")).firstMatch
        XCTAssertTrue(reveal(familyHeading, in: app), "Family Console section should be reachable")

        chooseMenuOption(app, currentLabel: "Choose a service", option: "facebook")
        chooseMenuOption(app, currentLabel: "Choose a content type", option: "Short video")
        let hourSlider = app.sliders.firstMatch
        XCTAssertTrue(hourSlider.waitForExistence(timeout: 5), "Sample hour slider should exist")
        XCTAssertTrue(waitUntil { (hourSlider.value as? String) == "12:00" }, "Sample hour should be noon")
        let signalSwitch = switchWithLabel(app, containing: "Mock signal")
        XCTAssertTrue(reveal(signalSwitch, in: app), "Mock signal switch should be reachable")
        if !isSwitchOn(signalSwitch) {
            signalSwitch.tap()
        }
        XCTAssertTrue(waitUntil { isSwitchOn(signalSwitch) }, "Mock signal should turn on")

        let limitedTitle = app.staticTexts["Limited"]
        let allowedTitle = app.staticTexts["Allowed"]
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Facebook short video should be limited before pairing")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Initial limited result should be reachable")
        let prePairAuto = familyAutoSwitch(in: app)
        XCTAssertFalse(prePairAuto.exists && prePairAuto.isEnabled, "Auto-sync should not be available before pairing")

        // Step 1: begin, pair with the code, verify baseline state, then opt in to auto-sync.
        let begin = try familyDriverStep("begin")
        guard let label = begin.label, let code = begin.code, let pairedRevision = begin.revision else {
            throw FamilyDriverError.malformedResponse("begin")
        }
        enterCode(code, in: app)
        let pairButton = familyButton(in: app, identifier: "family.pair")
        XCTAssertTrue(reveal(pairButton, in: app), "Pair button should be reachable")
        XCTAssertTrue(pairButton.isEnabled, "Pair should be enabled after consent and code entry")
        pairButton.tap()

        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(pairedRevision)", timeout: 20),
            "Pairing should show the synced label and revision"
        )
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should be cleared after pairing")
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Initial revision should keep facebook short video limited")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Initial limited result should be reachable after pairing")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Initial revision must not allow facebook short video")

        let autoSwitch = familyAutoSwitch(in: app)
        XCTAssertTrue(autoSwitch.waitForExistence(timeout: 5), "Auto-sync switch should exist after pairing")
        XCTAssertTrue(reveal(autoSwitch, in: app), "Auto-sync switch should be reachable after pairing")
        XCTAssertFalse(isSwitchOn(autoSwitch), "Auto-sync must start off")

        let lastSyncElement = familyLastSyncElement(in: app)
        XCTAssertTrue(lastSyncElement.waitForExistence(timeout: 5), "Last sync text should exist after pairing")
        let initialLastSync = familyLastSyncText(in: app)
        XCTAssertTrue(initialLastSync.hasPrefix("Last sync:"), "Last sync text should start with Last sync:")
        XCTAssertNotEqual(initialLastSync, "Last sync: Never", "Last sync should record the successful pairing ACK")

        setFamilyAuto(in: app, on: true)

        // Step 2: ready barrier, await the released revision, and let auto-sync pick up Allow.
        let ready = try familyDriverStep("ready")
        try requireDriverOK("ready", ready)

        let allowedRevision = try awaitFamilyDriverRevision(timeout: 165)
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(allowedRevision)", timeout: 30),
            "Auto-sync should show the allowed revision without pressing Sync now"
        )
        XCTAssertTrue(waitUntil(timeout: 10) { allowedTitle.exists }, "Auto-sync should apply the allowed policy")
        XCTAssertTrue(reveal(allowedTitle, in: app), "Allowed result should be reachable after auto-sync")
        XCTAssertTrue(waitUntil { !limitedTitle.exists }, "Limited result should disappear after the allowed auto-sync")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before screenshot")
        attachScreenshot(app, named: "r7-01-auto-synced-allowed")

        let allowedMarker = try familyDriverStep("allowed")
        try requireDriverOK("allowed", allowedMarker)

        // Step 3: await the restored revision and let auto-sync restore the limit.
        let restoredRevision = try awaitFamilyDriverRevision(timeout: 165)
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(restoredRevision)", timeout: 35),
            "Auto-sync should show the restored revision without pressing Sync now"
        )
        XCTAssertTrue(waitUntil(timeout: 10) { limitedTitle.exists }, "Auto-sync should restore the limited policy")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Restored limited result should be reachable after auto-sync")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Allowed result should disappear after the restored auto-sync")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before offline")

        let syncBeforeOffline = familyLastSyncText(in: app)
        XCTAssertTrue(syncBeforeOffline.hasPrefix("Last sync:"), "Last sync should remain present before offline")
        XCTAssertNotEqual(syncBeforeOffline, "Last sync: Never", "Last sync should show a successful ACK before offline")

        let restoredMarker = try familyDriverStep("restored")
        try requireDriverOK("restored", restoredMarker)

        // Step 4: console outage must surface Offline while preserving the last sync and policy.
        _ = reveal(familyStatusElement(in: app), in: app)
        XCTAssertTrue(
            waitUntil(timeout: 50) { isFamilyOfflineVisible(in: app) },
            "Auto-sync transport failures should show Offline within 45s"
        )
        let offlineElement = familyOfflineElement(in: app)
        if offlineElement.exists {
            _ = reveal(offlineElement, in: app)
        } else {
            _ = reveal(familyStatusElement(in: app), in: app)
        }
        let offlineLastSync = familyLastSyncText(in: app)
        XCTAssertTrue(offlineLastSync.hasPrefix("Last sync:"), "Offline state should still show last sync")
        XCTAssertNotEqual(offlineLastSync, "Last sync: Never", "Offline state must keep the last successful ACK time")
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Offline state should keep the previous limited policy")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Limited policy should remain visible while offline")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Offline state must not allow facebook short video")
        _ = reveal(familyOfflineElement(in: app), in: app)
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before offline screenshot")
        attachScreenshot(app, named: "r7-02-offline")

        let offlineMarker = try familyDriverStep("offline")
        try requireDriverOK("offline", offlineMarker)

        // Server restarts and publishes Allow; auto-sync should recover without manual sync.
        let recoveredRevision = try awaitFamilyDriverRevision(timeout: 165)
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(recoveredRevision)", timeout: 35),
            "Auto-sync should recover and show the new synced revision"
        )
        XCTAssertTrue(waitUntil(timeout: 10) { allowedTitle.exists }, "Recovered auto-sync should apply the allowed policy")
        XCTAssertTrue(reveal(allowedTitle, in: app), "Recovered allowed result should be reachable")
        XCTAssertTrue(waitUntil { !limitedTitle.exists }, "Limited result should disappear after recovery")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before recovery screenshot")
        attachScreenshot(app, named: "r7-03-recovered")

        setFamilyAuto(in: app, on: false)
        let recoveredMarker = try familyDriverStep("recovered")
        try requireDriverOK("recovered", recoveredMarker)

        // Step 5: with auto off a server change must not sync until Sync now is pressed.
        let optOutRevision = try awaitFamilyDriverRevision(timeout: 165)
        XCTAssertEqual(
            familyStatusText(in: app),
            "Synced: \(label) · r\(recoveredRevision)",
            "Auto-off baseline should still show the recovered revision"
        )
        waitWithRunLoop(7.5)
        XCTAssertEqual(
            familyStatusText(in: app),
            "Synced: \(label) · r\(recoveredRevision)",
            "Auto-off client must not sync or change revision while waiting"
        )
        XCTAssertFalse(isSwitchOn(familyAutoSwitch(in: app)), "Auto-sync should stay off during the quiet window")
        XCTAssertTrue(waitUntil(timeout: 3) { allowedTitle.exists }, "Auto-off client should retain the previous allowed policy before manual sync")
        XCTAssertTrue(waitUntil { !limitedTitle.exists }, "Auto-off client must not apply the pending limit before manual sync")

        tapFamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(optOutRevision)", timeout: 25),
            "Manual sync should apply the new revision after opting out of auto-sync"
        )
        XCTAssertTrue(waitUntil(timeout: 10) { limitedTitle.exists }, "Manual sync should apply the limited policy")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Manually synced limited result should be reachable")
        XCTAssertTrue(waitUntil { !allowedTitle.exists }, "Allowed result should disappear after manual sync")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before manual screenshot")
        XCTAssertFalse(isSwitchOn(familyAutoSwitch(in: app)), "Auto-sync should remain off after manual sync")
        attachScreenshot(app, named: "r7-04-manual-after-opt-out")

        let unpair = familyButton(in: app, identifier: "family.unpair")
        XCTAssertTrue(positionR7Unpair(unpair, in: app), "Unpair should be positioned safely before tapping")
        XCTAssertTrue(unpair.isEnabled, "Unpair should be enabled")
        unpair.tap()
        let unpairFirstAttemptInactive = waitUntil(timeout: 6) {
            !isFamilyControlActive(familyButton(in: app, identifier: "family.sync"))
                && !isFamilyControlActive(familyButton(in: app, identifier: "family.unpair"))
        }
        if !unpairFirstAttemptInactive {
            let retryUnpair = familyButton(in: app, identifier: "family.unpair")
            if isFamilyControlActive(retryUnpair) {
                XCTAssertTrue(positionR7Unpair(retryUnpair, in: app), "Unpair should be positioned safely for retry")
                retryUnpair.tap()
            }
        }
        XCTAssertTrue(
            waitUntil(timeout: 10) {
                !isFamilyControlActive(familyButton(in: app, identifier: "family.sync"))
                    && !isFamilyControlActive(familyButton(in: app, identifier: "family.unpair"))
            },
            "Local paired controls should be disabled or hidden after unpair"
        )
        XCTAssertTrue(
            waitUntil(timeout: 10) {
                let auto = familyAutoSwitch(in: app)
                return !auto.exists || !auto.isEnabled
            },
            "Auto-sync switch should be disabled or hidden after unpair"
        )

        let doneMarker = try familyDriverStep("done")
        try requireDriverOK("done", doneMarker)

        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(reveal(resetButton, in: app), "Reset toolbar button should be reachable")
        resetButton.tap()
        XCTAssertTrue(enterButton.waitForExistence(timeout: 5), "Reset should return to consent")
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 5), "Consent switch should be shown after Reset")
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Reset should turn consent off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Reset should disable Enter")
    }

    // MARK: - Extension end-to-end

    /// Extension round trip against the isolated test-only driver on
    /// http://127.0.0.1:18746/step. Assignment, request, approval and
    /// cancellation come from the driver; the app only talks to its own
    /// device API. Auto-sync stays off so every revision is applied manually.
    func testR8Extension() throws {
        let app = launchApp()

        let consentSwitch = switchWithLabel(app, containing: "I understand this is an offline lab demonstration")
        let enterButton = app.buttons["Enter the lab"]
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 10), "Consent switch should exist")
        XCTAssertTrue(enterButton.waitForExistence(timeout: 10), "Enter button should exist")
        XCTAssertFalse(isSwitchOn(consentSwitch), "Consent switch must start off")
        XCTAssertFalse(enterButton.isEnabled, "Enter must be disabled before consent")

        XCTAssertTrue(
            enableFamilyConsent(in: app, consentSwitch: consentSwitch, enterButton: enterButton),
            "Consent switch should turn on and enable Enter"
        )
        XCTAssertTrue(isSwitchOn(consentSwitch), "Consent switch should turn on")
        XCTAssertTrue(enterButton.isEnabled, "Enter should be enabled after consent")
        XCTAssertTrue(reveal(enterButton, in: app), "Enter button should be reachable")
        enterButton.tap()

        XCTAssertTrue(app.staticTexts["Bundled lab policy"].waitForExistence(timeout: 5), "Home should load the bundled policy")
        let familyHeading = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Family Console")).firstMatch
        XCTAssertTrue(reveal(familyHeading, in: app), "Family Console section should be reachable")

        chooseMenuOption(app, currentLabel: "Choose a service", option: "facebook")
        chooseMenuOption(app, currentLabel: "Choose a content type", option: "Short video")
        let hourSlider = app.sliders.firstMatch
        XCTAssertTrue(hourSlider.waitForExistence(timeout: 5), "Sample hour slider should exist")
        XCTAssertTrue(waitUntil { (hourSlider.value as? String) == "12:00" }, "Sample hour should be noon")
        let signalSwitch = switchWithLabel(app, containing: "Mock signal")
        XCTAssertTrue(reveal(signalSwitch, in: app), "Mock signal switch should be reachable")
        if !isSwitchOn(signalSwitch) {
            signalSwitch.tap()
        }
        XCTAssertTrue(waitUntil { isSwitchOn(signalSwitch) }, "Mock signal should turn on")

        let limitedTitle = app.staticTexts["Limited"]
        let allowedTitle = app.staticTexts["Allowed"]
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Facebook short video should be limited before pairing")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Initial limited result should be reachable")

        // Step 1: pair at r1, verify the synced baseline and auto-sync OFF.
        let begin = try familyDriverStep("begin")
        guard let label = begin.label, let code = begin.code, let initialRevision = begin.revision else {
            throw FamilyDriverError.malformedResponse("begin")
        }
        enterCode(code, in: app)
        let pairButton = familyButton(in: app, identifier: "family.pair")
        XCTAssertTrue(reveal(pairButton, in: app), "Pair button should be reachable")
        XCTAssertTrue(pairButton.isEnabled, "Pair should be enabled after consent and code entry")
        pairButton.tap()

        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(initialRevision)", timeout: 20),
            "Pairing should show the synced label and initial revision"
        )
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should be cleared after pairing")
        XCTAssertTrue(waitUntil(timeout: 5) { limitedTitle.exists }, "Initial revision should keep facebook short video limited")
        XCTAssertTrue(reveal(limitedTitle, in: app), "Initial limited result should be reachable after pairing")

        let autoSwitch = familyAutoSwitch(in: app)
        XCTAssertTrue(autoSwitch.waitForExistence(timeout: 5), "Auto-sync switch should exist after pairing")
        XCTAssertTrue(reveal(autoSwitch, in: app), "Auto-sync switch should be reachable after pairing")
        XCTAssertFalse(isSwitchOn(autoSwitch), "Auto-sync must start and stay off during the extension flow")

        let ready = try familyDriverStep("ready")
        try requireDriverOK("ready", ready)

        // Driver assigns this label and publishes a higher revision.
        let assignedRevision = try awaitFamilyDriverRevision(after: initialRevision, timeout: 165)
        let originalOutcome = r8AssignedOutcome(for: label)
        tapR8FamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(assignedRevision)", timeout: 25),
            "Manual sync should show the assigned revision"
        )
        assertR8Outcome(originalOutcome, in: app)
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before assigned screenshot")
        XCTAssertFalse(isSwitchOn(familyAutoSwitch(in: app)), "Auto-sync should stay off after the assigned sync")
        attachScreenshot(app, named: "r8-01-assigned")

        // Step 2: request 15 minutes; the prior outcome remains until manual sync.
        let requestButton = familyButton(in: app, identifier: "family.request")
        XCTAssertTrue(requestButton.waitForExistence(timeout: 10), "Request button should exist while paired")
        XCTAssertTrue(positionR8Control(requestButton, in: app), "Request button should be positioned safely")
        XCTAssertTrue(requestButton.isEnabled, "Request button should be enabled with facebook selected")
        coordinateTapR8Control(requestButton)
        if !waitUntil(timeout: 4, { r8RequestStatusText(in: app).contains("Request sent") })
            && r8RequestStatusText(in: app).contains("Ready to request") {
            // Only an untouched idle control may be retried once after repositioning.
            let retryRequest = familyButton(in: app, identifier: "family.request")
            XCTAssertTrue(positionR8Control(retryRequest, in: app), "Request button should be repositioned safely for retry")
            XCTAssertTrue(retryRequest.isEnabled, "Request button should still be enabled for retry")
            coordinateTapR8Control(retryRequest)
        }
        XCTAssertTrue(
            waitUntil(timeout: 10) { r8RequestStatusText(in: app).contains("Request sent") },
            "Request status should show Request sent"
        )
        let requestStatus = r8RequestStatusText(in: app)
        XCTAssertFalse(requestStatus.isEmpty, "Request status should be visible")
        XCTAssertFalse(requestStatus.lowercased().contains("error"), "Request status should not be an error")
        XCTAssertTrue(waitUntil(timeout: 3) { app.staticTexts[originalOutcome].exists }, "Request must not change the prior outcome before sync")
        XCTAssertTrue(waitUntil(timeout: 3) { !allowedTitle.exists }, "Request must not prematurely allow the service")

        assertR9Decision("Pending", in: app)
        let requested = try familyDriverStep("requested")
        try requireDriverOK("requested", requested)

        let approvedRevision = try awaitFamilyDriverRevision(after: assignedRevision, timeout: 165)
        tapR8FamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(approvedRevision)", timeout: 25),
            "Manual sync should show the approved revision"
        )
        assertR9Decision("Approved", in: app)
        assertR8Outcome("Allowed", in: app)
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before approved screenshot")
        XCTAssertFalse(isSwitchOn(familyAutoSwitch(in: app)), "Auto-sync should remain off after the approved sync")
        attachScreenshot(app, named: "r8-02-approved")

        // Step 3: the driver cancels the exception; manual sync restores the profile outcome.
        let allowedMarker = try familyDriverStep("allowed")
        try requireDriverOK("allowed", allowedMarker)

        let revertedRevision = try awaitFamilyDriverRevision(after: approvedRevision, timeout: 165)
        tapR8FamilyButton(in: app, identifier: "family.sync", name: "Sync now")
        XCTAssertTrue(
            waitForFamilyStatus(in: app, equals: "Synced: \(label) · r\(revertedRevision)", timeout: 25),
            "Manual sync should show the reverted revision"
        )
        assertR9Decision("Ended", in: app)
        assertR8Outcome(originalOutcome, in: app)
        XCTAssertTrue(waitUntil(timeout: 5) { !allowedTitle.exists }, "Cancelled exception must not leave a stale Allowed result")
        XCTAssertTrue(waitUntil { codeFieldIsEmpty(familyCodeField(in: app)) }, "Code field should stay cleared before reverted screenshot")
        XCTAssertFalse(isSwitchOn(familyAutoSwitch(in: app)), "Auto-sync should remain off after the reverted sync")
        attachScreenshot(app, named: "r8-03-reverted")

        // Step 4: explicit unpair, then done marker and Reset back to consent off.
        let unpair = familyButton(in: app, identifier: "family.unpair")
        XCTAssertTrue(positionR8Control(unpair, in: app), "Unpair should be positioned safely before tapping")
        XCTAssertTrue(unpair.isEnabled, "Unpair should be enabled")
        coordinateTapR8Control(unpair)
        let unpairFirstAttemptInactive = waitUntil(timeout: 6) {
            !isFamilyControlActive(familyButton(in: app, identifier: "family.sync"))
                && !isFamilyControlActive(familyButton(in: app, identifier: "family.unpair"))
        }
        if !unpairFirstAttemptInactive {
            let retryUnpair = familyButton(in: app, identifier: "family.unpair")
            if isFamilyControlActive(retryUnpair) {
                XCTAssertTrue(positionR8Control(retryUnpair, in: app), "Unpair should be positioned safely for retry")
                coordinateTapR8Control(retryUnpair)
            }
        }
        XCTAssertTrue(
            waitUntil(timeout: 10) {
                !isFamilyControlActive(familyButton(in: app, identifier: "family.sync"))
                    && !isFamilyControlActive(familyButton(in: app, identifier: "family.unpair"))
            },
            "Local paired controls should be disabled or hidden after unpair"
        )
        XCTAssertTrue(
            waitUntil(timeout: 10) {
                let request = familyButton(in: app, identifier: "family.request")
                return !request.exists || !request.isEnabled
            },
            "Request button should be hidden or disabled after unpair"
        )
        XCTAssertTrue(
            waitUntil(timeout: 10) {
                let auto = familyAutoSwitch(in: app)
                return !auto.exists || !auto.isEnabled
            },
            "Auto-sync switch should be disabled or hidden after unpair"
        )
        XCTAssertTrue(
            waitUntil(timeout: 5) { !r8RequestStatusText(in: app).contains("Request sent") },
            "Request status should clear after unpair"
        )

        let doneMarker = try familyDriverStep("done")
        try requireDriverOK("done", doneMarker)

        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(reveal(resetButton, in: app), "Reset toolbar button should be reachable")
        resetButton.tap()
        XCTAssertTrue(enterButton.waitForExistence(timeout: 5), "Reset should return to consent")
        XCTAssertTrue(consentSwitch.waitForExistence(timeout: 5), "Consent switch should be shown after Reset")
        XCTAssertTrue(waitUntil { !isSwitchOn(consentSwitch) }, "Reset should turn consent off")
        XCTAssertTrue(waitUntil { !enterButton.isEnabled }, "Reset should disable Enter")
        XCTAssertTrue(app.staticTexts["What this preview is"].exists, "Consent content should be shown after Reset")
    }

    /// Positions the Unpair button so its center sits in the safe band
    /// (above the home bar and below the navigation bar) using reveal() plus
    /// bounded small vertical drags, then reports whether it is safe to tap.
    private func positionR7Unpair(_ button: XCUIElement, in app: XCUIApplication) -> Bool {
        guard reveal(button, in: app) else { return false }
        for _ in 0..<10 {
            guard button.exists else { return false }
            let screen = app.windows.firstMatch.frame
            let midY = button.frame.midY
            let minY = screen.minY + 115
            let maxY = screen.maxY - 100
            if midY > minY && midY < maxY { return true }
            smallDragForR7(app, up: midY >= maxY)
            RunLoop.current.run(until: Date().addingTimeInterval(0.15))
        }
        guard button.exists else { return false }
        let screen = app.windows.firstMatch.frame
        let midY = button.frame.midY
        return midY > screen.minY + 115 && midY < screen.maxY - 100
    }

    private func smallDragForR7(_ app: XCUIApplication, up: Bool) {
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.08, dy: up ? 0.62 : 0.38))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.08, dy: up ? 0.46 : 0.54))
        start.press(forDuration: 0.05, thenDragTo: end)
    }

    /// Polls the test-only driver about once per second until it returns a
    /// revision greater than the last revision already applied by the app.
    private func awaitFamilyDriverRevision(after previous: Int, timeout: TimeInterval) throws -> Int {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            let reply = try familyDriverStep("await")
            if let revision = reply.revision, revision > previous {
                return revision
            }
            waitWithRunLoop(min(1.0, max(0.0, deadline.timeIntervalSinceNow)))
        }
        throw FamilyDriverError.transport("await", "timed out waiting for a revision newer than the last applied one")
    }

    /// Safe-band positioning for extension controls on compact and large devices.
    private func tapR8FamilyButton(in app: XCUIApplication, identifier: String, name: String) {
        let button = familyButton(in: app, identifier: identifier)
        XCTAssertTrue(positionR8Control(button, in: app), "\(name) should be positioned safely")
        XCTAssertTrue(button.isEnabled, "\(name) should be enabled")
        coordinateTapR8Control(button)
    }

    /// Waits until the control's frame has been stable and hittable for a
    /// short interval, so taps never land during a scroll animation.
    private func waitForR8StableFrame(_ element: XCUIElement, timeout: TimeInterval = 3.0) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        var lastMidX: CGFloat?
        var lastMidY: CGFloat?
        var lastWidth: CGFloat?
        var lastHeight: CGFloat?
        var stableSince = Date()
        while Date() < deadline {
            if element.exists && element.isHittable {
                let frame = element.frame
                if let pmx = lastMidX, let pmy = lastMidY, let pw = lastWidth, let ph = lastHeight,
                   abs(pmx - frame.midX) < 0.5,
                   abs(pmy - frame.midY) < 0.5,
                   abs(pw - frame.width) < 0.5,
                   abs(ph - frame.height) < 0.5 {
                    if Date().timeIntervalSince(stableSince) >= 0.35 { return true }
                } else {
                    lastMidX = frame.midX
                    lastMidY = frame.midY
                    lastWidth = frame.width
                    lastHeight = frame.height
                    stableSince = Date()
                }
            } else {
                lastMidX = nil
                lastMidY = nil
                lastWidth = nil
                lastHeight = nil
            }
            RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        }
        return element.exists && element.isHittable
    }

    /// Positions a control in the safe band with reveal() plus bounded
    /// drags, then waits for the scroll animation to settle before tapping.
    private func positionR8Control(_ button: XCUIElement, in app: XCUIApplication) -> Bool {
        guard reveal(button, in: app) else { return false }
        for _ in 0..<12 {
            guard button.exists else { return false }
            _ = waitForR8StableFrame(button)
            guard button.exists else { return false }
            let screen = app.windows.firstMatch.frame
            let midY = button.frame.midY
            let minY = screen.minY + 115
            let maxY = screen.maxY - 100
            if midY > minY && midY < maxY && button.isHittable {
                return waitForR8StableFrame(button)
            }
            smallDragForR7(app, up: midY >= maxY || !button.isHittable)
            waitWithRunLoop(0.25)
        }
        guard button.exists else { return false }
        _ = waitForR8StableFrame(button)
        let screen = app.windows.firstMatch.frame
        let midY = button.frame.midY
        return midY > screen.minY + 115 && midY < screen.maxY - 100 && waitForR8StableFrame(button)
    }

    /// Taps the stable center of an already positioned control.
    private func coordinateTapR8Control(_ button: XCUIElement) {
        button.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
    }

    /// Assignment: Pixel 6, iPad Air and iPad Pro use Study (limit);
    /// every other label uses Focus (block).
    private func r8AssignedOutcome(for label: String) -> String {
        if label.contains("Pixel 6") || label.contains("iPad Air") || label.contains("iPad Pro") {
            return "Limited"
        }
        return "Blocked"
    }

    private func assertR8Outcome(_ expected: String, in app: XCUIApplication, timeout: TimeInterval = 10) {
        let expectedTitle = app.staticTexts[expected]
        XCTAssertTrue(waitUntil(timeout: timeout) { expectedTitle.exists }, "Result should show \(expected)")
        for other in ["Blocked", "Limited", "Allowed"] where other != expected {
            XCTAssertTrue(
                waitUntil(timeout: timeout) { !app.staticTexts[other].exists },
                "Result should not show stale \(other)"
            )
        }
        XCTAssertTrue(reveal(expectedTitle, in: app), "\(expected) result should be reachable")
    }

    private func assertR9Decision(_ expected: String, in app: XCUIApplication) {
        let decision = app.staticTexts["family.decision"]
        let timer = app.staticTexts["family.remaining"]
        XCTAssertTrue(waitUntil(timeout: 10) { decision.exists && decision.label.contains(expected) },
                      "Expected request decision: \(expected)")
        func seconds() -> Int? {
            guard timer.exists else { return nil }
            let value = timer.label
            guard let span = value.range(of: #"[0-9]{1,2}:[0-5][0-9]"#, options: .regularExpression) else { return nil }
            let parts = value[span].split(separator: ":").compactMap { Int($0) }
            return parts.count == 2 ? parts[0] * 60 + parts[1] : nil
        }
        if expected == "Approved" {
            XCTAssertTrue(waitUntil { seconds() != nil }, "Expected a countdown")
            guard let initial = seconds() else { return }
            XCTAssertTrue(initial > 0 && initial <= 900)
            XCTAssertTrue(waitUntil(timeout: 6) {
                guard let next = seconds() else { return false }
                return next > 0 && next < initial
            }, "Remaining time must decrease while open")
            if reveal(timer, in: app) { attachScreenshot(app, named: "r9-04-countdown") }
        } else {
            XCTAssertTrue(waitUntil { seconds() == nil }, "Unexpected stale countdown")
        }
    }

    private func r8RequestStatusText(in app: XCUIApplication) -> String {
        let direct = app.staticTexts.matching(identifier: "family.requestStatus").firstMatch
        if direct.exists {
            if !direct.label.isEmpty && direct.label != "family.requestStatus" { return direct.label }
            if let value = direct.value as? String, !value.isEmpty { return value }
        }
        let any = app.descendants(matching: .any).matching(identifier: "family.requestStatus").firstMatch
        if any.exists {
            if !any.label.isEmpty && any.label != "family.requestStatus" { return any.label }
            if let value = any.value as? String, !value.isEmpty { return value }
        }
        for marker in ["Request sent", "Ready to request"] {
            let fallback = app.staticTexts.matching(
                NSPredicate(format: "label CONTAINS %@", marker)
            ).firstMatch
            if fallback.exists { return fallback.label }
        }
        return ""
    }

    private func requireDriverOK(_ step: String, _ reply: FamilyDriverReply) throws {
        guard reply.ok == true else {
            throw FamilyDriverError.malformedResponse(step)
        }
    }

    /// Polls the test-only driver about once per second until it returns a
    /// released target revision (greater than zero). The app under test is
    /// never called here and stays in the foreground.
    private func awaitFamilyDriverRevision(timeout: TimeInterval) throws -> Int {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            let reply = try familyDriverStep("await")
            if let revision = reply.revision, revision > 0 {
                return revision
            }
            waitWithRunLoop(min(1.0, max(0.0, deadline.timeIntervalSinceNow)))
        }
        throw FamilyDriverError.transport("await", "timed out waiting for a released revision")
    }

    private func waitWithRunLoop(_ seconds: TimeInterval) {
        guard seconds > 0 else { return }
        let deadline = Date().addingTimeInterval(seconds)
        while Date() < deadline {
            RunLoop.current.run(until: min(deadline, Date().addingTimeInterval(0.1)))
        }
    }

    private func familyAutoSwitch(in app: XCUIApplication) -> XCUIElement {
        let switchMatch = app.switches.matching(
            NSPredicate(format: "identifier == %@ OR label CONTAINS %@", "family.auto", "Auto-sync while open")
        ).firstMatch
        if switchMatch.exists { return switchMatch }
        let anyMatch = app.descendants(matching: .any).matching(identifier: "family.auto").firstMatch
        if anyMatch.exists { return anyMatch }
        return switchMatch
    }

    private func setFamilyAuto(in app: XCUIApplication, on: Bool) {
        let auto = familyAutoSwitch(in: app)
        XCTAssertTrue(auto.waitForExistence(timeout: 10), "Auto-sync switch should exist")
        if isSwitchOn(auto) != on {
            XCTAssertTrue(reveal(auto, in: app), "Auto-sync switch should be reachable")
            auto.tap()
            if !(waitUntil(timeout: 3) { isSwitchOn(auto) == on }) {
                let refreshed = familyAutoSwitch(in: app)
                XCTAssertTrue(reveal(refreshed, in: app), "Auto-sync switch should be reachable for retry")
                refreshed.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
            }
        }
        XCTAssertTrue(
            waitUntil(timeout: 5) { isSwitchOn(familyAutoSwitch(in: app)) == on },
            on ? "Auto-sync should turn on" : "Auto-sync should turn off"
        )
    }

    private func familyLastSyncElement(in app: XCUIApplication) -> XCUIElement {
        let staticMatch = app.staticTexts.matching(
            NSPredicate(format: "identifier == %@ OR label BEGINSWITH %@", "family.lastSync", "Last sync:")
        ).firstMatch
        if staticMatch.exists { return staticMatch }
        let anyMatch = app.descendants(matching: .any).matching(identifier: "family.lastSync").firstMatch
        if anyMatch.exists { return anyMatch }
        return staticMatch
    }

    private func familyLastSyncText(in app: XCUIApplication) -> String {
        let staticMatch = app.staticTexts.matching(
            NSPredicate(format: "identifier == %@ OR label BEGINSWITH %@", "family.lastSync", "Last sync:")
        ).firstMatch
        if staticMatch.exists {
            if !staticMatch.label.isEmpty && staticMatch.label != "family.lastSync" { return staticMatch.label }
            if let value = staticMatch.value as? String, !value.isEmpty { return value }
        }
        let anyMatch = app.descendants(matching: .any).matching(identifier: "family.lastSync").firstMatch
        if anyMatch.exists {
            if !anyMatch.label.isEmpty && anyMatch.label != "family.lastSync" { return anyMatch.label }
            if let value = anyMatch.value as? String, !value.isEmpty { return value }
        }
        let byLabel = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Last sync:")).firstMatch
        if byLabel.exists && !byLabel.label.isEmpty { return byLabel.label }
        return ""
    }

    private func familyOfflineElement(in app: XCUIApplication) -> XCUIElement {
        let status = familyStatusElement(in: app)
        if status.exists && familyStatusText(in: app).contains("Offline") { return status }
        let byLabel = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Offline")).firstMatch
        if byLabel.exists { return byLabel }
        let anyMatch = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", "Offline")).firstMatch
        if anyMatch.exists { return anyMatch }
        return byLabel
    }

    private func isFamilyOfflineVisible(in app: XCUIApplication) -> Bool {
        if familyStatusText(in: app).contains("Offline") { return true }
        if app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Offline")).firstMatch.exists { return true }
        let anyMatch = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", "Offline")).firstMatch
        return anyMatch.exists
    }

    // MARK: - Family Console test helpers

    private struct FamilyDriverReply {
        let label: String?
        let code: String?
        let revision: Int?
        let ok: Bool?
    }

    private enum FamilyDriverError: LocalizedError {
        case transport(String, String)
        case badStatus(String, Int)
        case malformedResponse(String)

        var errorDescription: String? {
            switch self {
            case .transport(let step, let reason):
                return "Family driver \(step) transport failed: \(reason)"
            case .badStatus(let step, let status):
                return "Family driver \(step) returned HTTP \(status)"
            case .malformedResponse(let step):
                return "Family driver \(step) returned an unexpected response"
            }
        }
    }

    /// Calls the test-only driver from the UI test runner process using an
    /// ephemeral URLSession with explicit timeouts and no retries. Response
    /// bodies are parsed only; they are never logged or attached.
    private func familyDriverStep(_ step: String) throws -> FamilyDriverReply {
        guard let url = URL(string: "http://127.0.0.1:18746/step") else {
            throw FamilyDriverError.malformedResponse(step)
        }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 8
        configuration.timeoutIntervalForResource = 12
        configuration.waitsForConnectivity = false
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.connectionProxyDictionary = [:]
        configuration.httpMaximumConnectionsPerHost = 1
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }

        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 8)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["step": step], options: [])

        let semaphore = DispatchSemaphore(value: 0)
        var replyData: Data?
        var replyResponse: URLResponse?
        var replyError: Error?
        let task = session.dataTask(with: request) { data, response, error in
            replyData = data
            replyResponse = response
            replyError = error
            semaphore.signal()
        }
        task.resume()
        if semaphore.wait(timeout: .now() + 13) == .timedOut {
            task.cancel()
            throw FamilyDriverError.transport(step, "timed out")
        }
        if let error = replyError {
            throw FamilyDriverError.transport(step, error.localizedDescription)
        }
        guard let http = replyResponse as? HTTPURLResponse else {
            throw FamilyDriverError.malformedResponse(step)
        }
        guard http.statusCode == 200 else {
            throw FamilyDriverError.badStatus(step, http.statusCode)
        }
        guard let data = replyData,
              let object = try JSONSerialization.jsonObject(with: data, options: []) as? [String: Any] else {
            throw FamilyDriverError.malformedResponse(step)
        }
        return FamilyDriverReply(
            label: object["label"] as? String,
            code: object["code"] as? String,
            revision: (object["revision"] as? NSNumber)?.intValue,
            ok: object["ok"] as? Bool
        )
    }

    private func familyButton(in app: XCUIApplication, identifier: String) -> XCUIElement {
        let button = app.buttons.matching(identifier: identifier).firstMatch
        if button.exists { return button }
        return app.descendants(matching: .any).matching(identifier: identifier).firstMatch
    }

    private func tapFamilyButton(in app: XCUIApplication, identifier: String, name: String) {
        let button = familyButton(in: app, identifier: identifier)
        XCTAssertTrue(reveal(button, in: app), "\(name) should be reachable")
        XCTAssertTrue(button.isEnabled, "\(name) should be enabled")
        button.tap()
    }

    private func isFamilyControlActive(_ element: XCUIElement) -> Bool {
        element.exists && element.isEnabled
    }

    private func familyStatusElement(in app: XCUIApplication) -> XCUIElement {
        let text = app.staticTexts.matching(identifier: "family.status").firstMatch
        if text.exists { return text }
        return app.descendants(matching: .any).matching(identifier: "family.status").firstMatch
    }

    private func familyStatusText(in app: XCUIApplication) -> String {
        let text = app.staticTexts.matching(identifier: "family.status").firstMatch
        if text.exists {
            if !text.label.isEmpty && text.label != "family.status" { return text.label }
            if let value = text.value as? String, !value.isEmpty { return value }
        }
        let any = app.descendants(matching: .any).matching(identifier: "family.status").firstMatch
        if any.exists {
            if !any.label.isEmpty && any.label != "family.status" { return any.label }
            if let value = any.value as? String, !value.isEmpty { return value }
        }
        return ""
    }

    private func waitForFamilyStatus(in app: XCUIApplication, equals expected: String, timeout: TimeInterval) -> Bool {
        let reached = waitUntil(timeout: timeout) {
            familyStatusText(in: app) == expected
        }
        if reached { return true }
        _ = reveal(familyStatusElement(in: app), in: app)
        return waitUntil(timeout: 2) {
            familyStatusText(in: app) == expected
        }
    }

    private func familyCodeField(in app: XCUIApplication) -> XCUIElement {
        let normal = app.textFields.matching(identifier: "family.code").firstMatch
        if normal.exists { return normal }
        let secure = app.secureTextFields.matching(identifier: "family.code").firstMatch
        if secure.exists { return secure }
        return app.descendants(matching: .any).matching(identifier: "family.code").firstMatch
    }

    private func waitForFamilyCodeField(in app: XCUIApplication, timeout: TimeInterval = 10) -> XCUIElement {
        let normal = app.textFields.matching(identifier: "family.code").firstMatch
        let secure = app.secureTextFields.matching(identifier: "family.code").firstMatch
        _ = waitUntil(timeout: timeout) { normal.exists || secure.exists }
        if normal.exists { return normal }
        if secure.exists { return secure }
        return app.descendants(matching: .any).matching(identifier: "family.code").firstMatch
    }

    private func codeFieldIsEmpty(_ field: XCUIElement) -> Bool {
        guard field.exists else { return true }
        let value = (field.value as? String) ?? ""
        if value.isEmpty { return true }
        if let placeholder = field.placeholderValue, !placeholder.isEmpty, value == placeholder { return true }
        if value == field.label { return true }
        return value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func enterCode(_ code: String, in app: XCUIApplication) {
        let field = waitForFamilyCodeField(in: app)
        XCTAssertTrue(reveal(field, in: app), "Family code field should be reachable")
        field.tap()
        field.typeText(code)
        dismissKeyboard(app)
    }

    /// Reliably turns on the consent switch on compact and tall screens: the
    /// switch center must sit inside the safe viewport (top+100 to bottom-110)
    /// and the tap targets the right-side switch thumb via a coordinate.
    /// A single retry with a swipe-up is allowed only while consent is off
    /// and Enter is still disabled.
    private func enableFamilyConsent(
        in app: XCUIApplication,
        consentSwitch: XCUIElement,
        enterButton: XCUIElement
    ) -> Bool {
        if tapFamilyConsentOnce(in: app, consentSwitch: consentSwitch, enterButton: enterButton, swipeUpFirst: false) {
            return true
        }
        guard consentSwitch.exists, !isSwitchOn(consentSwitch), !enterButton.isEnabled else {
            return isSwitchOn(consentSwitch) && enterButton.isEnabled
        }
        return tapFamilyConsentOnce(in: app, consentSwitch: consentSwitch, enterButton: enterButton, swipeUpFirst: true)
    }

    private func tapFamilyConsentOnce(
        in app: XCUIApplication,
        consentSwitch: XCUIElement,
        enterButton: XCUIElement,
        swipeUpFirst: Bool
    ) -> Bool {
        if !consentSwitch.exists {
            _ = consentSwitch.waitForExistence(timeout: 5)
        }
        guard consentSwitch.exists else { return false }
        if swipeUpFirst {
            drag(app, up: true)
            RunLoop.current.run(until: Date().addingTimeInterval(0.15))
        }
        let screen = app.windows.firstMatch.frame
        let minMidY = screen.minY + 100
        let maxMidY = screen.maxY - 110
        var swipes = 0
        while consentSwitch.exists && swipes < 12 {
            let midY = consentSwitch.frame.midY
            if midY >= minMidY && midY <= maxMidY { break }
            drag(app, up: midY > maxMidY)
            swipes += 1
            RunLoop.current.run(until: Date().addingTimeInterval(0.15))
        }
        guard consentSwitch.exists else { return false }
        let midY = consentSwitch.frame.midY
        guard midY >= minMidY && midY <= maxMidY else { return false }
        let dx = min(max(CGFloat(0.9), CGFloat(0.05)), CGFloat(0.95))
        consentSwitch.coordinate(withNormalizedOffset: CGVector(dx: dx, dy: 0.5)).tap()
        return waitUntil(timeout: 5) {
            isSwitchOn(consentSwitch) && enterButton.isEnabled
        }
    }

    private func dismissKeyboard(_ app: XCUIApplication) {
        let heading = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Family Console")).firstMatch
        if heading.exists && heading.isHittable {
            heading.tap()
        } else {
            let policyTitle = app.staticTexts["Bundled lab policy"]
            if policyTitle.exists && policyTitle.isHittable {
                policyTitle.tap()
            } else {
                app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.08)).tap()
            }
        }
        if app.keyboards.firstMatch.exists {
            _ = waitUntil(timeout: 2) { !app.keyboards.firstMatch.exists }
        }
    }
}
