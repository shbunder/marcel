import MarcelCore
import UIKit
import UniformTypeIdentifiers

/// "Ask Marcel" in another app's share sheet (MAR-233): takes the words, link, photos or PDFs shared, leaves them in
/// the `ShareTray` in the App Group, and opens the app, whose conversation puts them in the message box. It sends
/// nothing and reaches no backend: the member sees what was shared and taps send. Behind Face ID and pairing like
/// everything else, since only the app shows it.
final class ShareViewController: UIViewController {
    /// Said when the app could not be opened from here: what was shared waits in the tray all the same.
    private static var waits: String { String(localized: "It is in your message box the next time you open Marcel.") }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .clear
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        Task { await share(items.flatMap { $0.attachments ?? [] }) }
    }

    private func share(_ providers: [NSItemProvider]) async {
        var shared: [SharedItem] = []
        for provider in providers {
            if let item = await Self.item(provider) { shared.append(item) }
        }
        guard let tray = ShareTray.shared, (try? tray.put(shared)) != nil else {
            return finish()
        }
        if await openApp() {
            finish()
        } else {
            tell(Self.waits)
        }
    }

    /// What one shared thing is, by the first kind it comes as that Marcel takes: a PDF, a photo, a link, words.
    private static func item(_ provider: NSItemProvider) async -> SharedItem? {
        let types = provider.registeredTypeIdentifiers.compactMap(UTType.init)
        if let type = types.first(where: { $0.conforms(to: .pdf) }) ?? types.first(where: { $0.conforms(to: .image) }) {
            let name = provider.suggestedName
            return await data(provider, type).map { .file($0, type: type.identifier, name: name) }
        }
        if types.contains(where: { $0.conforms(to: .url) }), let url = await object(provider, URL.self), !url.isFileURL {
            return .link(url)
        }
        if types.contains(where: { $0.conforms(to: .plainText) }), let text = await object(provider, String.self) {
            return .text(text)
        }
        return nil
    }

    private static func data(_ provider: NSItemProvider, _ type: UTType) async -> Data? {
        await withCheckedContinuation { done in
            _ = provider.loadDataRepresentation(forTypeIdentifier: type.identifier) { data, _ in done.resume(returning: data) }
        }
    }

    private static func object<T: _ObjectiveCBridgeable & Sendable>(_ provider: NSItemProvider, _ kind: T.Type) async -> T?
    where T._ObjectiveCType: NSItemProviderReading {
        await withCheckedContinuation { done in
            _ = provider.loadObject(ofClass: kind) { object, _ in done.resume(returning: object) }
        }
    }

    /// Opens the app at the conversation. An extension has no `UIApplication.shared`, so the application is found by
    /// walking up from this screen.
    private func openApp() async -> Bool {
        var responder: UIResponder? = self
        while let next = responder {
            if let application = next as? UIApplication {
                return await withCheckedContinuation { done in
                    application.open(ShareTray.opensApp, options: [:]) { done.resume(returning: $0) }
                }
            }
            responder = next.next
        }
        return false
    }

    private func tell(_ words: String) {
        let alert = UIAlertController(title: String(localized: "Shared with Marcel"), message: words, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: String(localized: "OK"), style: .default) { [weak self] _ in self?.finish() })
        present(alert, animated: true)
    }

    private func finish() {
        extensionContext?.completeRequest(returningItems: nil)
    }
}
