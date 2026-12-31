import Cocoa

struct SetupSite: Decodable { let id, label: String; let blocked: Bool }
struct SetupGroup: Decodable { let id, label, about: String; let on: Bool; let sites: [SetupSite] }
struct SetupCatalog: Decodable { let groups: [SetupGroup] }

/// What the person chose. `leftOut` holds the big sites with no tick.
struct SetupChoice {
    var groups: Set<String> = []
    var leftOut: Set<String> = []

    init(_ all: [SetupGroup]) {
        for g in all where g.on {
            groups.insert(g.id)
            leftOut.formUnion(g.sites.filter { !$0.blocked }.map(\.id))
        }
    }

    /// The groups that change something when they are locked now.
    func pending(_ all: [SetupGroup]) -> [SetupGroup] {
        all.filter { g in
            groups.contains(g.id) && (!g.on || g.sites.contains { !$0.blocked && !leftOut.contains($0.id) })
        }
    }

    func arguments(_ all: [SetupGroup]) -> [String] {
        let chosen = pending(all)
        let out = chosen.flatMap(\.sites).map(\.id).filter(leftOut.contains)
        return ["setup"] + chosen.map(\.id) + ["--yes"] + (out.isEmpty ? [] : ["--leave-out"] + out)
    }
}

/// A browser that can run the extension: where it looks for the helper, and its extensions page.
struct SetupBrowser {
    let name, bundleID, support, page: String

    static let all = [
        SetupBrowser(name: "Chrome", bundleID: "com.google.Chrome", support: "Google/Chrome", page: "chrome://extensions"),
        SetupBrowser(name: "Helium", bundleID: "net.imput.helium", support: "net.imput.helium", page: "helium://extensions"),
        SetupBrowser(name: "Brave", bundleID: "com.brave.Browser", support: "BraveSoftware/Brave-Browser", page: "brave://extensions"),
        SetupBrowser(name: "Edge", bundleID: "com.microsoft.edgemac", support: "Microsoft Edge", page: "edge://extensions"),
        SetupBrowser(name: "Vivaldi", bundleID: "com.vivaldi.Vivaldi", support: "Vivaldi", page: "vivaldi://extensions"),
    ]
    var app: URL? { NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleID) }
}

final class SetupWindowController: NSWindowController, NSTextFieldDelegate {
    private static let width: CGFloat = 520
    private static let source = "/usr/local/libexec/hostblock/src/browser"

    private var all: [SetupGroup] = []
    private var choice = SetupChoice([])
    private let page = NSStackView()
    private let yesField = NSTextField()
    private var lockButton: NSButton?
    private let message = SetupWindowController.text("", size: 12, color: .systemRed)
    private var problem = "" {
        didSet {
            message.stringValue = problem
            message.isHidden = problem.isEmpty
            fitWindow()
        }
    }

    init() {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: Self.width, height: 300),
                              styleMask: [.titled, .closable], backing: .buffered, defer: true)
        window.title = "Host Block Setup"
        window.isReleasedWhenClosed = false
        super.init(window: window)
        page.orientation = .vertical
        page.alignment = .leading
        page.spacing = 14
        page.edgeInsets = NSEdgeInsets(top: 24, left: 28, bottom: 22, right: 28)
        page.translatesAutoresizingMaskIntoConstraints = false
        let root = NSView()
        root.addSubview(page)
        NSLayoutConstraint.activate([
            page.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            page.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            page.topAnchor.constraint(equalTo: root.topAnchor),
            page.bottomAnchor.constraint(equalTo: root.bottomAnchor),
            page.widthAnchor.constraint(equalToConstant: Self.width),
        ])
        window.contentView = root
        yesField.delegate = self
        yesField.setAccessibilityLabel("Type yes to lock it")
        yesField.widthAnchor.constraint(equalToConstant: 90).isActive = true
    }

    required init?(coder: NSCoder) { nil }

    func open() {
        NSApp.activate(ignoringOtherApps: true)
        if window?.isVisible == true { window?.makeKeyAndOrderFront(nil); return }
        runCLI(["groups", "--json"]) { [weak self] code, out, err in
            guard let self = self else { return }
            if code == 0, let got = try? JSONDecoder().decode(SetupCatalog.self, from: Data(out.utf8)) {
                self.load(got.groups)
            } else {
                self.show([Self.title("Host Block does not answer"),
                           Self.text(err.isEmpty ? "Run ./install.sh again." : err, size: 13, color: .secondaryLabelColor)])
            }
            self.window?.center()
            self.window?.makeKeyAndOrderFront(nil)
        }
    }

    func load(_ groups: [SetupGroup]) {
        all = groups
        choice = SetupChoice(groups)
        showChoose()
    }

    // MARK: step 1

    func showChoose() {
        var views: [NSView] = [Self.title("Choose what to block"),
                               Self.text("Each group you lock is blocked forever, on this whole Mac. Remove the tick from a big site that you need.", size: 13, color: .secondaryLabelColor)]
        for g in all {
            let box = check(g.label, id: g.id, on: choice.groups.contains(g.id), locked: g.on, action: #selector(toggleGroup(_:)))
            box.font = .systemFont(ofSize: 14, weight: .medium)
            let about = Self.text(g.on ? "Locked" : g.about, size: 12, color: .secondaryLabelColor)
            let row = NSStackView(views: [box, about])
            row.spacing = 10
            row.alignment = .firstBaseline
            let block = NSStackView(views: [row])
            block.orientation = .vertical
            block.alignment = .leading
            block.spacing = 8
            if choice.groups.contains(g.id), !g.sites.isEmpty { block.addArrangedSubview(sites(of: g)) }
            views.append(block)
        }
        let next = button("Continue", #selector(goLock), key: "\r")
        next.isEnabled = !choice.pending(all).isEmpty
        views.append(footer([button(all.contains(where: \.on) ? "Browser page" : "Not now", #selector(skip)), next]))
        show(views)
    }

    private func sites(of g: SetupGroup) -> NSView {
        let columns = 4
        let boxes = g.sites.map { s in
            check(s.label, id: s.id, on: s.blocked || !choice.leftOut.contains(s.id), locked: s.blocked, action: #selector(toggleSite(_:)))
        }
        let rows = stride(from: 0, to: boxes.count, by: columns).map { i -> [NSView] in
            let row = Array(boxes[i..<min(i + columns, boxes.count)])
            return row + (row.count..<columns).map { _ in NSGridCell.emptyContentView }
        }
        let grid = NSGridView(views: rows)
        grid.rowSpacing = 6
        grid.columnSpacing = 8
        for c in 0..<columns { grid.column(at: c).width = 104 }
        let stack = NSStackView(views: [grid])
        stack.edgeInsets = NSEdgeInsets(top: 0, left: 20, bottom: 4, right: 0)
        return stack
    }

    @objc private func toggleGroup(_ sender: NSButton) {
        let id = sender.identifier!.rawValue
        if sender.state == .on { choice.groups.insert(id) } else { choice.groups.remove(id) }
        showChoose()
        focus(id)
    }

    @objc private func toggleSite(_ sender: NSButton) {
        let id = sender.identifier!.rawValue
        if sender.state == .on { choice.leftOut.remove(id) } else { choice.leftOut.insert(id) }
        showChoose()
        focus(id)
    }

    // MARK: step 2

    @objc func goLock() {
        let chosen = choice.pending(all)
        let sites = chosen.flatMap(\.sites)
        let kept = sites.filter { !$0.blocked && choice.leftOut.contains($0.id) }.map(\.label)
        let named = sites.filter { $0.blocked || !choice.leftOut.contains($0.id) }.map(\.label)
        var views: [NSView] = [Self.title("Lock it?"),
                               Self.text("Blocked forever: " + chosen.map(\.label).joined(separator: ", ") + ".", size: 14)]
        if !named.isEmpty {
            views.append(Self.text("This includes " + named.joined(separator: ", ") + ".", size: 13, color: .secondaryLabelColor))
        }
        if !kept.isEmpty { views.append(Self.text("Stays open: " + kept.joined(separator: ", ") + ".", size: 14)) }
        views.append(Self.text("There is no undo. You cannot turn a group off or unblock a site in it. New sites from the public lists are added each day.",
                               size: 13, color: .secondaryLabelColor))
        yesField.stringValue = ""
        yesField.isEnabled = true
        problem = ""
        let ask = NSStackView(views: [Self.text("Type yes to lock it:", size: 13, wraps: false), yesField])
        views += [ask, message]
        let lock = button("Lock", #selector(lock), key: "\r")
        lock.isEnabled = false
        lockButton = lock
        views.append(footer([button("Back", #selector(back), key: "\u{1b}"), lock]))
        show(views)
        window?.makeFirstResponder(yesField)
    }

    func controlTextDidChange(_ obj: Notification) {
        lockButton?.isEnabled = yesField.stringValue.trimmingCharacters(in: .whitespaces).lowercased() == "yes"
    }

    @objc private func lock() {
        lockButton?.isEnabled = false
        lockButton?.title = "Waiting for your approval\u{2026}"
        yesField.isEnabled = false
        problem = ""
        runCLI(choice.arguments(all)) { [weak self] code, _, err in
            guard let self = self else { return }
            if code == 0 { self.showBrowser(done: true); return }
            self.lockButton?.title = "Lock"
            self.lockButton?.isEnabled = true
            self.yesField.isEnabled = true
            self.problem = err.trimmingCharacters(in: .whitespacesAndNewlines)
        }
    }

    // MARK: step 3

    func showBrowser(done: Bool) {
        var views: [NSView] = [Self.title(done ? "Locked. Now add the calm page" : "Add the calm page")]
        if done {
            views.append(Self.text("The lists download now. That takes about a minute. Then quit and reopen your browser.", size: 13, color: .secondaryLabelColor))
        }
        views.append(Self.text("This is optional. The block works in every browser without it. The extension shows a calm page in place of an error when you open a big blocked site.",
                               size: 13, color: .secondaryLabelColor))
        let found = SetupBrowser.all.enumerated().filter { $0.element.app != nil }
        if found.isEmpty {
            views.append(Self.text("No supported browser is on this Mac. It works in Chrome, Helium, Brave, Edge and Vivaldi.", size: 13))
        } else {
            let row = NSStackView(views: found.map { i, b in
                let b = button("Open \(b.name)", #selector(openBrowser(_:)))
                b.tag = i
                return b
            })
            views += [Self.text("1.  Open your browser here. Its extensions page and a Finder window open.", size: 13), row,
                      Self.text("2.  Turn on Developer mode on the extensions page.", size: 13),
                      Self.text("3.  Drag the folder named extension from Finder onto that page.", size: 13)]
        }
        problem = ""
        views += [message, footer([button("Done", #selector(finish), key: "\r")])]
        show(views)
    }

    @objc private func openBrowser(_ sender: NSButton) {
        let b = SetupBrowser.all[sender.tag]
        guard let app = b.app, let url = URL(string: b.page) else { return }
        let folder = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/\(b.support)/NativeMessagingHosts").path
        let p = Process()
        p.executableURL = URL(fileURLWithPath: Self.source + "/host/install.sh")
        p.arguments = [folder]
        p.terminationHandler = { p in
            DispatchQueue.main.async {
                guard p.terminationStatus == 0 else { self.problem = "The helper was not installed. Run ./install.sh again."; return }
                self.problem = ""
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: Self.source + "/extension")])
                NSWorkspace.shared.open([url], withApplicationAt: app, configuration: NSWorkspace.OpenConfiguration())
            }
        }
        do { try p.run() } catch { problem = "The helper is missing. Run ./install.sh again." }
    }

    @objc private func back() { showChoose() }
    @objc private func skip() { if all.contains(where: \.on) { showBrowser(done: false) } else { window?.close() } }
    @objc private func finish() { window?.close() }

    // MARK: parts

    private func show(_ views: [NSView]) {
        page.arrangedSubviews.forEach { $0.removeFromSuperview() }
        for v in views {
            page.addArrangedSubview(v)
            v.widthAnchor.constraint(lessThanOrEqualToConstant: Self.width - 56).isActive = true
        }
        if let last = views.last, last.identifier?.rawValue == "footer" {
            last.widthAnchor.constraint(equalToConstant: Self.width - 56).isActive = true
            page.setCustomSpacing(22, after: views[views.count - 2])
        }
        fitWindow()
    }

    private func fitWindow() {
        guard let window = window, let root = window.contentView else { return }
        root.layoutSubtreeIfNeeded()
        let top = window.frame.maxY
        window.setContentSize(root.fittingSize)
        window.setFrameTopLeftPoint(NSPoint(x: window.frame.minX, y: top))
    }

    private func focus(_ id: String) {
        func find(_ v: NSView) -> NSView? {
            v.identifier?.rawValue == id ? v : v.subviews.lazy.compactMap(find).first
        }
        if let v = find(page) { window?.makeFirstResponder(v) }
    }

    private func check(_ label: String, id: String, on: Bool, locked: Bool, action: Selector) -> NSButton {
        let b = NSButton(checkboxWithTitle: label, target: self, action: action)
        b.identifier = NSUserInterfaceItemIdentifier(id)
        b.state = on ? .on : .off
        b.isEnabled = !locked
        return b
    }

    private func button(_ label: String, _ action: Selector, key: String = "") -> NSButton {
        let b = NSButton(title: label, target: self, action: action)
        b.bezelStyle = .rounded
        b.keyEquivalent = key
        return b
    }

    private func footer(_ buttons: [NSButton]) -> NSView {
        let row = NSStackView()
        row.identifier = NSUserInterfaceItemIdentifier("footer")
        buttons.forEach { row.addView($0, in: .trailing) }
        return row
    }

    private static func title(_ s: String) -> NSTextField {
        let t = text(s, size: 20)
        t.font = .systemFont(ofSize: 20, weight: .semibold)
        return t
    }

    private static func text(_ s: String, size: CGFloat, color: NSColor = .labelColor, wraps: Bool = true) -> NSTextField {
        let t = wraps ? NSTextField(wrappingLabelWithString: s) : NSTextField(labelWithString: s)
        t.font = .systemFont(ofSize: size)
        t.textColor = color
        t.isSelectable = false
        return t
    }
}
