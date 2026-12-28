// hostblock-menubar - macOS menu bar front end for hostblockd.
//
// A plain shield in the menu bar. Click it, type a site, confirm, and the
// site is routed to 127.0.0.1 permanently. Deliberately:
//   - no badge, no count, a tooltip that never names a site
//   - no list, no remove button, and the blocklist is never requested
//   - a confirm step that shows the exact /etc/hosts lines before writing
// All privileged work happens in the daemon; this app only shells out to the
// unprivileged CLI (`status`, `groups`, `add`, `schedule`, `setup`).

import Cocoa

let launchdLabel = "io.github.esoteric-frog.hostblockd"

// MARK: - Model (mirror of the daemon's normalize/expand, preview only)

enum Model {
    static func normalize(_ raw: String) -> String {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if s.isEmpty { return "" }
        if let r = s.range(of: "://") { s = String(s[r.upperBound...]) }
        s = s.components(separatedBy: "/")[0]
        s = s.components(separatedBy: "?")[0]
        s = s.components(separatedBy: "#")[0]
        if let at = s.lastIndex(of: "@") { s = String(s[s.index(after: at)...]) }
        if s.hasPrefix("[") { return "" }
        if s.components(separatedBy: ":").count > 2 { return "" }
        if s.contains(":") { s = s.components(separatedBy: ":")[0] }
        s = s.trimmingCharacters(in: CharacterSet(charactersIn: "."))
        return s.lowercased()
    }

    static func expand(_ domain: String) -> [String] {
        if domain.isEmpty { return [] }
        if domain.hasPrefix("www.") {
            let apex = String(domain.dropFirst(4))
            return apex.contains(".") ? [domain, apex] : [domain]
        }
        return [domain, "www." + domain]
    }

    static func localReason(_ domain: String) -> String {
        if domain.isEmpty { return "Enter a website address." }
        if domain.range(of: "^[0-9.]+$", options: .regularExpression) != nil {
            return "That is an IP address, not a hostname."
        }
        if !domain.contains(".") { return "Needs at least two parts, e.g. example.com" }
        if domain.hasSuffix(".local") { return ".local names are Bonjour names and cannot be blocked via /etc/hosts." }
        if domain.hasSuffix(".arpa") { return "Reverse-DNS names cannot be blocked this way." }
        if domain == "localhost" { return "Refusing to block this machine's own name." }
        if domain.range(of: "[^a-z0-9.-]", options: .regularExpression) != nil {
            return "Contains characters that are not valid in a hostname."
        }
        return ""
    }

    static func previewLines(_ domain: String, _ addresses: [String]) -> [String] {
        let names = expand(domain)
        let addrs = addresses.isEmpty ? ["127.0.0.1", "::1"] : addresses
        var out: [String] = []
        for a in addrs { for n in names { out.append("\(a)  \(n)") } }
        return out
    }

    static let dayKeys = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

    static func hhmm(_ d: Date) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "HH:mm"
        return f.string(from: d)
    }

    static func at(_ hour: Int) -> Date {
        Calendar.current.date(bySettingHour: hour, minute: 0, second: 0, of: Date()) ?? Date()
    }

    static func shortDate(_ iso: String) -> String {
        let f = ISO8601DateFormatter()
        guard let d = f.date(from: iso) else { return iso }
        let out = DateFormatter()
        out.dateFormat = "d MMM yyyy"
        return out.string(from: d)
    }
}

// MARK: - Panel

final class PanelViewController: NSViewController, NSTextFieldDelegate {
    var onStateChange: ((Bool) -> Void)?
    var onBusy: ((Bool) -> Void)?
    var onSetup: (() -> Void)?
    var onRefresh: (() -> Void)?

    private(set) var daemonUp = false { didSet { onStateChange?(daemonUp) } }
    private var blockAddresses = ["127.0.0.1", "::1"]
    private var lastRevert = ""
    private var pendingDomain = ""
    private(set) var busy = false { didSet { onBusy?(busy) } }
    private(set) var groups: [String]?
    private var statusRunning = false

    private let heroIcon = NSImageView()
    private let heroTitle = NSTextField(labelWithString: "Host Block")
    private let subtitle = NSTextField(labelWithString: "Blocks are permanent")

    private let downStack = NSStackView()
    private let downTitle = NSTextField(labelWithString: "hostblockd is not running")
    private let downHint = NSTextField(wrappingLabelWithString: "sudo launchctl kickstart -k system/\(launchdLabel)")

    private let inputRow = NSStackView()
    private let inputField = NSTextField()
    private let blockButton = NSButton(title: "Block", target: nil, action: nil)

    private let confirmStack = NSStackView()
    private let confirmQuestion = NSTextField(wrappingLabelWithString: "")
    private let previewBox = NSTextField(wrappingLabelWithString: "")
    private let confirmWarning = NSTextField(wrappingLabelWithString: "This cannot be undone from here.")
    private let confirmButton = NSButton(title: "Block permanently", target: nil, action: nil)
    private let cancelButton = NSButton(title: "Cancel", target: nil, action: nil)

    private let modeSwitch = NSSegmentedControl(labels: ["Always", "Timed"], trackingMode: .selectOne, target: nil, action: nil)
    private let timedStack = NSStackView()
    private let dayPicker = NSSegmentedControl(labels: ["M", "T", "W", "T", "F", "S", "S"], trackingMode: .selectAny, target: nil, action: nil)
    private let fromPicker = NSDatePicker()
    private let toPicker = NSDatePicker()
    private let blockMode = NSSegmentedControl(labels: ["Block during", "Block outside"], trackingMode: .selectOne, target: nil, action: nil)
    private var isTimed: Bool { modeSwitch.selectedSegment == 1 }
    private var pickedDays: [String] { (0..<7).filter { dayPicker.isSelected(forSegment: $0) }.map { Model.dayKeys[$0] } }

    private let errorLabel = NSTextField(wrappingLabelWithString: "")
    private let noticeLabel = NSTextField(wrappingLabelWithString: "")
    private let setupButton = NSButton(title: "Block whole groups\u{2026}", target: nil, action: nil)

    override func loadView() {
        let root = NSStackView()
        root.orientation = .vertical
        root.alignment = .leading
        root.spacing = 9
        root.edgeInsets = NSEdgeInsets(top: 14, left: 14, bottom: 14, right: 14)
        root.translatesAutoresizingMaskIntoConstraints = false

        // hero
        heroIcon.image = NSImage(systemSymbolName: "shield.fill", accessibilityDescription: "Host Block")
        heroIcon.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 28, weight: .regular)
        heroIcon.contentTintColor = .labelColor
        heroTitle.font = NSFont.boldSystemFont(ofSize: 15)
        subtitle.font = NSFont.systemFont(ofSize: 11)
        subtitle.textColor = .secondaryLabelColor
        let heroText = NSStackView(views: [heroTitle, subtitle])
        heroText.orientation = .vertical
        heroText.alignment = .leading
        heroText.spacing = 1
        let hero = NSStackView(views: [heroIcon, heroText])
        hero.orientation = .horizontal
        hero.spacing = 12
        root.addArrangedSubview(hero)

        // daemon down
        downTitle.font = NSFont.boldSystemFont(ofSize: 12)
        downTitle.textColor = .systemRed
        downHint.font = NSFont.monospacedSystemFont(ofSize: 11, weight: .regular)
        downHint.textColor = .secondaryLabelColor
        downHint.isSelectable = true
        downStack.orientation = .vertical
        downStack.alignment = .leading
        downStack.spacing = 3
        downStack.addArrangedSubview(downTitle)
        downStack.addArrangedSubview(downHint)
        root.addArrangedSubview(downStack)

        // always / timed
        modeSwitch.selectedSegment = 0
        modeSwitch.segmentDistribution = .fillEqually
        modeSwitch.target = self
        modeSwitch.action = #selector(modeChanged)
        root.addArrangedSubview(modeSwitch)

        // timed controls (native controls, system spacing)
        let dayNames = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        for i in 0..<7 {
            dayPicker.setToolTip(dayNames[i], forSegment: i)
            dayPicker.setSelected(i < 5, forSegment: i)        // Mon-Fri
        }
        dayPicker.segmentDistribution = .fillEqually
        for p in [fromPicker, toPicker] {
            p.datePickerElements = .hourMinute
            p.datePickerStyle = .textFieldAndStepper
            p.font = NSFont.systemFont(ofSize: 12)
        }
        fromPicker.dateValue = Model.at(9)
        toPicker.dateValue = Model.at(17)
        let toLabel = NSTextField(labelWithString: "to")
        toLabel.textColor = .secondaryLabelColor
        toLabel.font = NSFont.systemFont(ofSize: 12)
        let times = NSStackView(views: [fromPicker, toLabel, toPicker])
        times.orientation = .horizontal
        times.spacing = 6
        blockMode.selectedSegment = 0
        blockMode.segmentDistribution = .fillEqually
        timedStack.orientation = .vertical
        timedStack.alignment = .leading
        timedStack.spacing = 8
        timedStack.addArrangedSubview(dayPicker)
        timedStack.addArrangedSubview(times)
        timedStack.addArrangedSubview(blockMode)
        root.addArrangedSubview(timedStack)

        // input
        inputField.placeholderString = ""
        inputField.delegate = self
        inputField.target = self
        inputField.action = #selector(submit)
        inputField.font = NSFont.systemFont(ofSize: 13)
        blockButton.target = self
        blockButton.action = #selector(submit)
        blockButton.bezelStyle = .rounded
        inputRow.orientation = .horizontal
        inputRow.spacing = 6
        inputRow.addArrangedSubview(inputField)
        inputRow.addArrangedSubview(blockButton)
        root.addArrangedSubview(inputRow)

        // confirm
        confirmQuestion.font = NSFont.boldSystemFont(ofSize: 12)
        previewBox.font = NSFont.monospacedSystemFont(ofSize: 11, weight: .regular)
        previewBox.textColor = .secondaryLabelColor
        previewBox.wantsLayer = true
        previewBox.layer?.borderWidth = 1
        previewBox.layer?.borderColor = NSColor.separatorColor.cgColor
        previewBox.layer?.cornerRadius = 6
        previewBox.isBordered = false
        previewBox.drawsBackground = false
        confirmWarning.font = NSFont.systemFont(ofSize: 11)
        confirmWarning.textColor = .secondaryLabelColor
        confirmButton.target = self
        confirmButton.action = #selector(confirmPending)
        confirmButton.bezelStyle = .rounded
        confirmButton.keyEquivalent = "\r"
        cancelButton.target = self
        cancelButton.action = #selector(cancelPending)
        cancelButton.bezelStyle = .rounded
        cancelButton.keyEquivalent = "\u{1b}"
        let buttons = NSStackView(views: [confirmButton, cancelButton])
        buttons.orientation = .horizontal
        buttons.spacing = 6
        confirmStack.orientation = .vertical
        confirmStack.alignment = .leading
        confirmStack.spacing = 6
        confirmStack.addArrangedSubview(confirmQuestion)
        confirmStack.addArrangedSubview(previewBox)
        confirmStack.addArrangedSubview(confirmWarning)
        confirmStack.addArrangedSubview(buttons)
        root.addArrangedSubview(confirmStack)

        // messages
        errorLabel.font = NSFont.systemFont(ofSize: 11)
        errorLabel.textColor = .systemRed
        noticeLabel.font = NSFont.systemFont(ofSize: 11)
        noticeLabel.textColor = .secondaryLabelColor
        root.addArrangedSubview(errorLabel)
        root.addArrangedSubview(noticeLabel)

        // footer
        setupButton.target = self
        setupButton.action = #selector(openSetup)
        setupButton.isBordered = false
        setupButton.contentTintColor = .secondaryLabelColor
        setupButton.font = NSFont.systemFont(ofSize: 11)
        root.addArrangedSubview(setupButton)

        let container = NSView()
        container.addSubview(root)
        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            root.trailingAnchor.constraint(equalTo: container.trailingAnchor),
            root.topAnchor.constraint(equalTo: container.topAnchor),
            root.bottomAnchor.constraint(equalTo: container.bottomAnchor),
            container.widthAnchor.constraint(equalToConstant: 360),
        ])
        for v in [hero, downStack, modeSwitch, timedStack, inputRow, confirmStack, errorLabel, noticeLabel] as [NSView] {
            v.widthAnchor.constraint(equalTo: root.widthAnchor, constant: -28).isActive = true
        }
        dayPicker.widthAnchor.constraint(equalTo: timedStack.widthAnchor).isActive = true
        blockMode.widthAnchor.constraint(equalTo: timedStack.widthAnchor).isActive = true
        previewBox.widthAnchor.constraint(equalTo: confirmStack.widthAnchor).isActive = true
        view = container
        render()
    }

    // MARK: state

    @objc func openSetup() { onSetup?() }

    func opened() {
        if busy { return }
        errorLabel.stringValue = ""
        noticeLabel.stringValue = ""
        pendingDomain = ""
        inputField.stringValue = ""
        render()
        refresh()
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            self.view.window?.makeFirstResponder(self.inputField)
        }
    }

    // Only `status` is ever requested. The panel never asks for the blocklist,
    // so nothing in this process could render a site name.
    func refresh() {
        if statusRunning { return }
        statusRunning = true
        runCLI(["status", "--json"]) { [weak self] code, out, _ in
            guard let self = self else { return }
            self.statusRunning = false
            if code == 0,
               let data = out.data(using: .utf8),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                self.daemonUp = (obj["ok"] as? Bool) ?? true
                if let a = obj["blockAddresses"] as? [String], !a.isEmpty { self.blockAddresses = a }
                self.lastRevert = (obj["lastRevert"] as? String) ?? ""
                self.groups = obj["groups"] as? [String]
            } else {
                self.daemonUp = false
            }
            self.onRefresh?()
            self.render()
        }
    }

    @objc func submit() {
        errorLabel.stringValue = ""
        noticeLabel.stringValue = ""
        let domain = Model.normalize(inputField.stringValue)
        let reason = Model.localReason(domain)
        if !reason.isEmpty {
            errorLabel.stringValue = reason
            render()
            return
        }
        if isTimed {
            if pickedDays.isEmpty { errorLabel.stringValue = "Pick at least one day."; render(); return }
            if Model.hhmm(fromPicker.dateValue) == Model.hhmm(toPicker.dateValue) {
                errorLabel.stringValue = "Start and end are the same time."; render(); return
            }
        }
        pendingDomain = domain
        render()
        view.window?.makeFirstResponder(confirmButton)
    }

    @objc func cancelPending() {
        pendingDomain = ""
        render()
        view.window?.makeFirstResponder(inputField)
    }

    @objc func confirmPending() {
        if pendingDomain.isEmpty || busy { return }
        busy = true
        errorLabel.stringValue = ""
        render()
        let args = isTimed
            ? ["schedule", pendingDomain, "--days", pickedDays.joined(separator: ","),
               "--from", Model.hhmm(fromPicker.dateValue), "--to", Model.hhmm(toPicker.dateValue),
               "--block", blockMode.selectedSegment == 0 ? "during" : "outside", "--yes"]
            : ["add", pendingDomain]
        let timed = isTimed
        runCLI(args) { [weak self] code, out, err in
            guard let self = self else { return }
            self.busy = false
            if code == 0 {
                self.pendingDomain = ""
                self.inputField.stringValue = ""
                let last = out.trimmingCharacters(in: .whitespacesAndNewlines).components(separatedBy: "\n").last ?? ""
                self.noticeLabel.stringValue = timed
                    ? (last.isEmpty ? "Timed rule added." : last) + " This rule cannot be removed."
                    : "Blocked. Quit and reopen your browser - Chrome, Brave and Safari cache DNS internally and may ignore /etc/hosts until restarted."
                self.refresh()
            } else {
                let msg = err.trimmingCharacters(in: .whitespacesAndNewlines)
                self.errorLabel.stringValue = msg.isEmpty ? "hostblock refused that address." : msg
            }
            self.render()
            self.view.window?.makeFirstResponder(self.inputField)
        }
    }

    @objc func modeChanged() {
        errorLabel.stringValue = ""
        render()
    }

    private var timedSummary: String {
        let f = Model.hhmm(fromPicker.dateValue), t = Model.hhmm(toPicker.dateValue)
        let days = pickedDays.count == 7 ? "every day" : pickedDays.map { $0.capitalized }.joined(separator: ", ")
        return blockMode.selectedSegment == 0
            ? "Block \(pendingDomain) \(days) \(f)-\(t)?"
            : "Open \(pendingDomain) only \(days) \(f)-\(t)?"
    }

    func controlTextDidChange(_ obj: Notification) {
        errorLabel.stringValue = ""
        noticeLabel.stringValue = ""
        render()
    }

    private func render() {
        heroIcon.alphaValue = daemonUp ? 1.0 : 0.42
        downStack.isHidden = daemonUp
        inputRow.isHidden = !(daemonUp && pendingDomain.isEmpty)
        confirmStack.isHidden = pendingDomain.isEmpty
        inputField.isEnabled = !busy
        blockButton.isEnabled = !busy
        confirmButton.isEnabled = !busy
        cancelButton.isEnabled = !busy
        modeSwitch.isHidden = !(daemonUp && pendingDomain.isEmpty)
        timedStack.isHidden = !(daemonUp && pendingDomain.isEmpty && isTimed)
        confirmButton.title = busy ? "Waiting for your approval…" : (isTimed ? "Add timed rule" : "Block permanently")
        confirmQuestion.stringValue = isTimed ? timedSummary : "Block \(pendingDomain) permanently?"
        previewBox.stringValue = "  " + Model.previewLines(pendingDomain, blockAddresses).joined(separator: "\n  ")
        errorLabel.isHidden = errorLabel.stringValue.isEmpty
        noticeLabel.isHidden = noticeLabel.stringValue.isEmpty
        setupButton.isHidden = !(daemonUp && pendingDomain.isEmpty && !busy)
        view.layoutSubtreeIfNeeded()
    }
}

// MARK: - App

final class AppDelegate: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    private var statusItem: NSStatusItem!
    private let popover = NSPopover()
    private let panel = PanelViewController()
    private var timer: Timer?
    private var autoClose = AutoClose()
    private var closeTimer: Timer?
    private var setup: SetupWindowController?
    private var keyMonitor: Any?
    var mouseLocation: () -> NSPoint = { NSEvent.mouseLocation }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = makeMainMenu()
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if let button = statusItem.button {
            let img = NSImage(systemSymbolName: "shield.fill", accessibilityDescription: "Block a website")
            img?.isTemplate = true
            button.image = img
            button.target = self
            button.action = #selector(toggle(_:))
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }
        // Tooltip never names a site or a count: the bar is visible to anyone
        // glancing at the screen.
        panel.onStateChange = { [weak self] up in
            guard let b = self?.statusItem.button else { return }
            b.toolTip = up ? "Block a website" : "hostblockd is not running"
            b.appearsDisabled = !up
        }
        // The macOS approval dialog takes the focus. A transient panel would close then.
        panel.onBusy = { [weak self] busy in self?.popover.behavior = busy ? .applicationDefined : .transient }
        panel.onSetup = { [weak self] in
            self?.popover.performClose(nil)
            self?.showSetup()
        }
        panel.onRefresh = { [weak self] in self?.offerSetupOnce() }
        popover.contentViewController = panel
        popover.behavior = .transient
        popover.delegate = self
        panel.refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in
            self?.panel.refresh()
        }
    }

    /// Opens the setup window by itself one time, on a Mac with no group on yet.
    private func offerSetupOnce() {
        let key = "setupOffered"
        guard panel.groups != nil, !UserDefaults.standard.bool(forKey: key) else { return }
        UserDefaults.standard.set(true, forKey: key)
        if panel.groups?.isEmpty == true { showSetup() }
    }

    private func showSetup() {
        if setup == nil { setup = SetupWindowController() }
        setup?.open()
    }

    @objc func toggle(_ sender: Any?) {
        if popover.isShown {
            popover.performClose(sender)
        } else if let button = statusItem.button {
            NSApp.activate(ignoringOtherApps: true)
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            panel.opened()
        }
    }

    private var mouseOver: Bool {
        [panel.view.window, statusItem.button?.window].contains { $0?.frame.contains(mouseLocation()) == true }
    }

    func popoverDidShow(_ notification: Notification) {
        stopWatching()
        autoClose = AutoClose()
        keyMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            self?.autoClose.touched()
            return event
        }
        closeTimer = Timer.scheduledTimer(withTimeInterval: AutoClose.interval, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            if self.autoClose.tick(mouseOver: self.mouseOver, busy: self.panel.busy) {
                self.stopWatching()
                self.popover.performClose(nil)
                NSApp.hide(nil)         // gives the keyboard back to the app used before
            }
        }
    }

    func popoverDidClose(_ notification: Notification) { stopWatching() }

    private func stopWatching() {
        closeTimer?.invalidate()
        closeTimer = nil
        if let m = keyMonitor { NSEvent.removeMonitor(m) }
        keyMonitor = nil
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
