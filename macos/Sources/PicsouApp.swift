import SwiftUI

@main
struct PicsouApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var server = ServerController()
    @StateObject private var browser = BrowserModel()

    var body: some Scene {
        Window("Picsou", id: "main") {
            MainView()
                .environmentObject(server)
                .environmentObject(browser)
                .frame(minWidth: 900, minHeight: 600)
        }
        .defaultSize(width: 1280, height: 820)
        .commands {
            CommandGroup(after: .toolbar) {
                Button("Recharger") { browser.reload() }.keyboardShortcut("r")
                Button("Page précédente") { browser.goBack() }.keyboardShortcut("[")
            }
            CommandGroup(replacing: .help) { MemoCommand() }
        }

        Window("Mémo Picsou", id: "memo") { MemoView() }
            .defaultSize(width: 640, height: 720)

        MenuBarExtra {
            MenuContent().environmentObject(server)
        } label: {
            Image(systemName: server.status == .running ? "eurosign.circle.fill" : "eurosign.circle")
                .accessibilityLabel("Picsou")
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    // Fermer la fenêtre laisse l'icône de la barre des menus active.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
}

struct MainView: View {
    @EnvironmentObject private var server: ServerController
    @EnvironmentObject private var browser: BrowserModel

    var body: some View {
        Group {
            if let url = server.url, server.status == .running {
                BrowserView(model: browser, home: url)
                    .safeAreaInset(edge: .top, spacing: 0) { externalBar(home: url) }
            } else {
                placeholder
            }
        }
        .task { await server.monitor() }
    }

    /// Visible seulement hors de Picsou (page de connexion d'une banque, par exemple).
    @ViewBuilder
    private func externalBar(home: URL) -> some View {
        if let host = browser.host, host != home.host() {
            HStack {
                Image(systemName: "lock.fill")
                Text(host).font(.callout)
                Spacer()
                Button("Retour à Picsou") { browser.load(home) }
            }
            .padding(8)
            .background(.bar)
        }
    }

    private var placeholder: some View {
        VStack(spacing: 16) {
            Image(systemName: "eurosign.circle").font(.system(size: 48)).foregroundStyle(.secondary)
            Text(message).multilineTextAlignment(.center)
            if server.busy {
                ProgressView()
            } else if server.url != nil, server.status == .stopped {
                Button("Démarrer le serveur") { server.start() }.keyboardShortcut(.defaultAction)
            }
            if let error = server.lastError {
                Text(error).font(.callout).foregroundStyle(.red).textSelection(.enabled)
            }
        }
        .padding(40)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var message: String {
        if server.url == nil { return "Le serveur n'est pas encore installé.\nLance « scripts/picsou setup » dans le Terminal." }
        if server.busy { return "Démarrage de Picsou…" }
        return server.status == .checking ? "Connexion à Picsou…" : "Picsou est arrêté."
    }
}

struct MenuContent: View {
    @EnvironmentObject private var server: ServerController
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Text(server.status.label)
        Button("Ouvrir Picsou") {
            openWindow(id: "main")
            NSApp.activate()
        }
        Button("Mémo") {
            openWindow(id: "memo")
            NSApp.activate()
        }
        Divider()
        if server.status == .running {
            Button("Arrêter le serveur") { server.stop() }.disabled(server.busy)
        } else {
            Button("Démarrer le serveur") { server.start() }.disabled(server.busy)
        }
        Button("Copier l'adresse pour l'iPhone") { server.copyURL() }.disabled(server.url?.scheme != "https")
        Divider()
        Toggle("Empêcher la mise en veille", isOn: $server.keepAwake)
        Toggle("Ouvrir au démarrage du Mac", isOn: $server.launchAtLogin)
        Divider()
        Button("Quitter (le serveur continue)") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}
