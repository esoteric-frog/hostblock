import Foundation

let cliPath = ProcessInfo.processInfo.environment["HOSTBLOCK_CLI"] ?? "/usr/local/bin/hostblock"

func runCLI(_ args: [String], _ completion: @escaping (Int32, String, String) -> Void) {
    DispatchQueue.global(qos: .userInitiated).async {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: cliPath)
        p.arguments = args
        let out = Pipe(), err = Pipe()
        p.standardOutput = out
        p.standardError = err
        do {
            try p.run()
        } catch {
            DispatchQueue.main.async { completion(-1, "", "Could not run \(cliPath)") }
            return
        }
        let o = out.fileHandleForReading.readDataToEndOfFile()
        let e = err.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        let so = String(data: o, encoding: .utf8) ?? ""
        let se = String(data: e, encoding: .utf8) ?? ""
        DispatchQueue.main.async { completion(p.terminationStatus, so, se) }
    }
}

/// What the panel says after `hostblock add` worked.
func addNotice(_ out: String) -> String {
    out.hasPrefix("already blocked")
        ? "Already blocked. Nothing changed, so there was nothing to approve."
        : "Blocked. Quit and reopen your browser - Chrome, Brave and Safari cache DNS internally and may ignore /etc/hosts until restarted."
}
