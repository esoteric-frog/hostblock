// Checks Cmd+V and the auto-close rule. Shows no window and does not touch the clipboard.
// Run: tests/menubar/run.sh
import Cocoa

func check(_ ok: Bool, _ what: String) {
    if !ok { print("FAIL: \(what)"); exit(1) }
}

/// Pastes a fixed text. macOS turns Paste off when the clipboard is empty, as on
/// a CI machine, so this editor always allows it.
final class Editor: NSTextView {
    override func paste(_ sender: Any?) { string = "https://example.com/page" }
    override func validateUserInterfaceItem(_ item: NSValidatedUserInterfaceItem) -> Bool {
        item.action == #selector(NSText.paste(_:)) || super.validateUserInterfaceItem(item)
    }
}
final class TestApp: NSApplication {
    var window: NSWindow?
    override var keyWindow: NSWindow? { window }
}

let app = TestApp.shared as! TestApp
let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 200, height: 40), styleMask: .titled, backing: .buffered, defer: true)
let editor = Editor(frame: NSRect(x: 0, y: 0, width: 200, height: 40))
window.contentView = editor
window.makeFirstResponder(editor)
app.window = window

func press(_ key: String) {
    let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: .command, timestamp: 0,
                                 windowNumber: window.windowNumber, context: nil, characters: key,
                                 charactersIgnoringModifiers: key, isARepeat: false, keyCode: 0)!
    _ = app.mainMenu?.performKeyEquivalent(with: event)
}

if !CommandLine.arguments.contains("--no-menu") { app.mainMenu = makeMainMenu() }
press("v")
check(editor.string == "https://example.com/page", "Cmd+V did not paste")
press("a")
check(editor.selectedRange().length == editor.string.utf16.count, "Cmd+A did not select all")

func ticks(_ a: inout AutoClose, _ n: Int, over: Bool = false, busy: Bool = false) -> Bool {
    (0..<n).contains { _ in a.tick(mouseOver: over, busy: busy) }
}
let full = Int(AutoClose.limit / AutoClose.interval)

var a = AutoClose()
check(!ticks(&a, full * 5), "closed before the mouse was ever over it")
check(!ticks(&a, full * 5, over: true), "closed with the mouse over it")
check(!ticks(&a, full - 1), "closed too early")
check(ticks(&a, 1), "did not close after the limit")

a = AutoClose()
_ = ticks(&a, 1, over: true)
_ = ticks(&a, full - 1)
_ = ticks(&a, 1, over: true)
check(!ticks(&a, full - 1), "mouse coming back did not restart the count")
a.touched()
check(!ticks(&a, full - 1), "a key press did not restart the count")
check(!ticks(&a, full * 5, busy: true), "closed while saving")
let groups = [
    SetupGroup(id: "porn", label: "Porn", about: "", on: true, sites: []),
    SetupGroup(id: "gambling", label: "Gambling", about: "", on: false, sites: [SetupSite(id: "stake", label: "", blocked: false)]),
    SetupGroup(id: "social", label: "Social", about: "", on: true, sites: [
        SetupSite(id: "x", label: "", blocked: true), SetupSite(id: "whatsapp", label: "", blocked: false)]),
]
var choice = SetupChoice(groups)
check(choice.pending(groups).isEmpty, "a locked group was sent again")
check(choice.leftOut == ["whatsapp"], "a site left out before got a tick")
choice.groups.insert("gambling")
choice.leftOut.insert("stake")
check(choice.arguments(groups) == ["setup", "gambling", "--yes", "--leave-out", "stake"], "wrong setup command")
choice.leftOut.remove("whatsapp")
check(choice.pending(groups).map(\.id) == ["gambling", "social"], "a newly ticked site was not sent")
check(addNotice("already blocked: example.com\n").hasPrefix("Already blocked"), "an old block looks like a new one")
check(addNotice("blocked example.com -> example.com, www.example.com\n\nDNS cache flushed.\n").hasPrefix("Blocked."), "a new block has the wrong message")

print("PASS: Cmd+V, Cmd+A, auto-close, setup choice, add message")
