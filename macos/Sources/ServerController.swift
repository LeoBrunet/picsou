import AppKit
import ServiceManagement

/// Pilote le serveur Docker à travers `scripts/picsou`.
@MainActor
final class ServerController: ObservableObject {
    enum Status {
        case checking, running, stopped

        var label: String {
            switch self {
            case .checking: "Vérification…"
            case .running: "Picsou est en marche"
            case .stopped: "Picsou est arrêté"
            }
        }
    }

    @Published private(set) var status: Status = .checking
    @Published private(set) var url: URL?
    @Published private(set) var busy = false
    @Published private(set) var lastError: String?

    @Published var keepAwake = UserDefaults.standard.bool(forKey: "keepAwake") {
        didSet {
            UserDefaults.standard.set(keepAwake, forKey: "keepAwake")
            applyKeepAwake()
        }
    }

    @Published var launchAtLogin = SMAppService.mainApp.status == .enabled {
        didSet {
            guard launchAtLogin != (SMAppService.mainApp.status == .enabled) else { return }
            do {
                if launchAtLogin { try SMAppService.mainApp.register() }
                else { try SMAppService.mainApp.unregister() }
            } catch {
                lastError = error.localizedDescription
            }
        }
    }

    /// Dossier du projet, inscrit dans Info.plist par build.sh.
    private let root: URL? = (Bundle.main.object(forInfoDictionaryKey: "PicsouRoot") as? String)
        .map { URL(fileURLWithPath: $0, isDirectory: true) }
    private var activity: NSObjectProtocol?
    private var polling: Task<Void, Never>?

    init() {
        applyKeepAwake()
        // Indépendant de la fenêtre : l'icône de la barre des menus doit rester juste.
        polling = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refresh()
                try? await Task.sleep(for: .seconds(15))
            }
        }
    }

    func monitor() async { await refresh() }

    func start() { run("start") }
    func stop() { run("stop") }

    func copyURL() {
        guard let url else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(url.absoluteString, forType: .string)
    }

    private func refresh() async {
        let settings = readSettings()
        let address = settings["PICSOU_URL"].flatMap { $0.isEmpty ? nil : URL(string: $0) }
        if address != url { url = address }

        let port = settings["PICSOU_PORT"] ?? "8080"
        guard let health = URL(string: "http://127.0.0.1:\(port)/actuator/health/readiness") else { return }
        var request = URLRequest(url: health, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 3)
        request.httpShouldHandleCookies = false
        let response = try? await URLSession.shared.data(for: request).1
        let next: Status = (response as? HTTPURLResponse)?.statusCode == 200 ? .running : .stopped
        if next != status { status = next }
    }

    private func readSettings() -> [String: String] {
        guard let file = root?.appending(path: "server/.env"),
              let text = try? String(contentsOf: file, encoding: .utf8) else { return [:] }
        var result: [String: String] = [:]
        for line in text.split(separator: "\n") where !line.hasPrefix("#") {
            let parts = line.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
            if parts.count == 2 { result[String(parts[0])] = String(parts[1]) }
        }
        return result
    }

    private func run(_ command: String) {
        guard !busy, let root else { return }
        busy = true
        lastError = nil
        let script = root.appending(path: "scripts/picsou").path
        Task {
            let failure = await Self.execute(script: script, command: command)
            lastError = failure
            busy = false
            await refresh()
        }
    }

    /// Renvoie nil si tout va bien, sinon la fin du message d'erreur.
    private nonisolated static func execute(script: String, command: String) async -> String? {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                let process = Process()
                process.executableURL = URL(fileURLWithPath: "/bin/bash")
                process.arguments = [script, command]
                let pipe = Pipe()
                process.standardOutput = pipe
                process.standardError = pipe
                do {
                    try process.run()
                    let data = pipe.fileHandleForReading.readDataToEndOfFile()
                    process.waitUntilExit()
                    let output = String(decoding: data, as: UTF8.self)
                    continuation.resume(returning: process.terminationStatus == 0 ? nil : String(output.suffix(400)))
                } catch {
                    continuation.resume(returning: error.localizedDescription)
                }
            }
        }
    }

    private func applyKeepAwake() {
        if keepAwake, activity == nil {
            activity = ProcessInfo.processInfo.beginActivity(
                options: .idleSystemSleepDisabled, reason: "Picsou reste joignable depuis l'iPhone")
        } else if !keepAwake, let current = activity {
            ProcessInfo.processInfo.endActivity(current)
            activity = nil
        }
    }
}
