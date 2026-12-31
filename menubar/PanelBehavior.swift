import Cocoa

/// Closes the panel after the mouse has been away from it for `limit` seconds.
struct AutoClose {
    static let interval = 0.25
    static let limit = 2.0
    private var armed = false
    private var away = 0.0

    /// A key press counts as use, so typing with the mouse elsewhere keeps the panel open.
    mutating func touched() { away = 0 }

    /// Call once per `interval`. Returns true when the panel should close.
    /// It starts to count only after the mouse has been over the panel once, so
    /// a person who opens it with the keyboard or VoiceOver does not lose it.
    mutating func tick(mouseOver: Bool, busy: Bool) -> Bool {
        if mouseOver { armed = true }
        if mouseOver || busy || !armed { away = 0; return false }
        away += Self.interval
        return away >= Self.limit
    }
}

/// macOS sends Cmd+V, Cmd+C, Cmd+X, Cmd+A and Cmd+Z through the main menu. The
/// menu is never visible in a menu bar app, but the shortcuts need it.
func makeMainMenu() -> NSMenu {
    let edit = NSMenu(title: "Edit")
    edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
    edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
    edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
    edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
    edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
    let main = NSMenu()
    let item = NSMenuItem()
    item.submenu = edit
    main.addItem(item)
    return main
}
