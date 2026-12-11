import SwiftUI
import WebKit

@MainActor
final class BrowserModel: ObservableObject {
    @Published fileprivate(set) var host: String?
    /// Gardée ici pour ne pas perdre la page quand la fenêtre se ferme.
    fileprivate var webView: WKWebView?

    func reload() { webView?.reload() }
    func goBack() { webView?.goBack() }
    func load(_ url: URL) { webView?.load(URLRequest(url: url)) }
}

/// Affiche l'interface web de Picsou : c'est aussi ce que fait l'app Mac officielle.
struct BrowserView: NSViewRepresentable {
    let model: BrowserModel
    let home: URL

    func makeCoordinator() -> Coordinator { Coordinator(model: model, home: home) }

    func makeNSView(context: Context) -> WKWebView {
        let webView: WKWebView
        if let existing = model.webView {
            webView = existing
        } else {
            let configuration = WKWebViewConfiguration()
            configuration.websiteDataStore = .default()
            webView = WKWebView(frame: .zero, configuration: configuration)
            webView.allowsBackForwardNavigationGestures = true
            model.webView = webView
        }
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        if webView.url == nil { webView.load(URLRequest(url: home)) }
        return webView
    }

    func updateNSView(_ webView: WKWebView, context: Context) {
        guard context.coordinator.home != home else { return }
        context.coordinator.home = home
        webView.load(URLRequest(url: home))
    }

    @MainActor
    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
        private let model: BrowserModel
        var home: URL

        init(model: BrowserModel, home: URL) {
            self.model = model
            self.home = home
        }

        // MARK: Navigation

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
            if action.shouldPerformDownload { return decisionHandler(.download) }
            guard let url = action.request.url else { return decisionHandler(.cancel) }
            if let local = localCallback(for: url) {
                decisionHandler(.cancel)
                webView.load(URLRequest(url: local))
                return
            }
            // Les connexions bancaires passent par le site de la banque puis reviennent :
            // elles restent donc dans cette fenêtre, en HTTPS uniquement.
            switch url.scheme {
            case "https", "about", "blob", "data": decisionHandler(.allow)
            case "http" where url.host() == home.host() && url.port == home.port: decisionHandler(.allow)
            case "bankid":
                // BankID sur ce Mac : l'app BankID s'ouvre, puis la banque reprend ici.
                NSWorkspace.shared.open(url)
                decisionHandler(.cancel)
            default: decisionHandler(.cancel)
            }
        }

        /// Enable Banking exige une adresse de retour en HTTPS. En local, Picsou est en HTTP :
        /// on déclare https://localhost/sync/callback et on ramène ce retour vers Picsou.
        private func localCallback(for url: URL) -> URL? {
            guard home.scheme == "http", url.scheme == "https", url.host() == "localhost",
                  url.path() == "/sync/callback",
                  var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return nil }
            parts.scheme = "http"
            parts.port = home.port
            return parts.url
        }

        func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                     decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void) {
            decisionHandler(response.canShowMIMEType ? .allow : .download)
        }

        func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
            model.host = webView.url?.host()
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }

        // MARK: Fenêtres et dialogues

        /// Les liens qui ouvrent un nouvel onglet partent dans le navigateur.
        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let url = action.request.url, url.scheme == "https" { NSWorkspace.shared.open(url) }
            return nil
        }

        func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                     initiatedByFrame frame: WKFrameInfo,
                     completionHandler: @escaping @MainActor ([URL]?) -> Void) {
            let panel = NSOpenPanel()
            panel.allowsMultipleSelection = parameters.allowsMultipleSelection
            panel.canChooseDirectories = parameters.allowsDirectories
            panel.begin { response in completionHandler(response == .OK ? panel.urls : nil) }
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo,
                     completionHandler: @escaping @MainActor (Bool) -> Void) {
            let alert = NSAlert()
            alert.messageText = message
            alert.addButton(withTitle: "OK")
            alert.addButton(withTitle: "Annuler")
            completionHandler(alert.runModal() == .alertFirstButtonReturn)
        }

        // MARK: Téléchargements (exports)

        func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
            download.delegate = self
        }

        func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
            download.delegate = self
        }

        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                      suggestedFilename: String, completionHandler: @escaping @MainActor (URL?) -> Void) {
            let panel = NSSavePanel()
            panel.nameFieldStringValue = suggestedFilename
            panel.begin { result in
                guard result == .OK, let url = panel.url else { return completionHandler(nil) }
                // WKDownload refuse d'écraser ; le panneau a déjà demandé confirmation.
                try? FileManager.default.removeItem(at: url)
                completionHandler(url)
            }
        }
    }
}
