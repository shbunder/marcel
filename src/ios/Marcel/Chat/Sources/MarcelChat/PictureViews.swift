import MarcelCore
import Photos
import PixelKit
import SwiftUI
import UIKit

/// Fetches the PNG of a picture Marcel showed (MAR-229), and keeps the ones fetched while the app runs, so scrolling
/// back past a picture does not fetch it again. Nothing is kept on the phone.
public final class PictureLoader: @unchecked Sendable {
    private let fetch: @Sendable (String) async throws -> Data
    // NSCache may be used from any thread.
    private let kept = NSCache<NSString, NSData>()

    public init(fetch: @escaping @Sendable (String) async throws -> Data) {
        self.fetch = fetch
    }

    /// One that has no pictures: what a screen without a backend shows.
    public static let none = PictureLoader { _ in throw TransportError.refused(404) }

    public func png(at address: String) async throws -> Data {
        if let data = kept.object(forKey: address as NSString) { return data as Data }
        let data = try await fetch(address)
        kept.setObject(data as NSData, forKey: address as NSString)
        return data
    }
}

extension EnvironmentValues {
    /// Where the conversation's pictures come from.
    @Entry public var pictures: PictureLoader = .none
}

/// A picture Marcel showed, under its reply: drawn in full width, at most a phone's half height, in a thin frame.
/// Tapping it opens it full screen, where it can be saved to Photos or shared.
struct PictureCard: View {
    var picture: Picture

    @State private var image: UIImage?
    @State private var failed = false
    @State private var open = false
    @Environment(\.pictures) private var pictures
    @Environment(\.colorScheme) private var scheme

    /// `image`: already fetched, as the snapshot tests give it.
    init(picture: Picture, image: UIImage? = nil) {
        self.picture = picture
        _image = State(initialValue: image)
    }

    static let tallest: CGFloat = 320

    var body: some View {
        let palette = ChatPalette(scheme)
        Group {
            if let image {
                Button { open = true } label: {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                        .frame(maxWidth: .infinity, maxHeight: Self.tallest)
                        .background(Color.white)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Picture \(picture.name)")
                .accessibilityHint("Opens it full screen, to save or share it")
            } else if failed {
                Button { Task { await load() } } label: {
                    Text("The picture did not load. Try again")
                        .font(.footnote)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .underline()
                        .frame(maxWidth: .infinity, minHeight: 88)
                }
                .buttonStyle(.plain)
            } else {
                ProgressView()
                    .frame(maxWidth: .infinity, minHeight: 160)
                    .accessibilityLabel("Picture loading")
            }
        }
        .background(palette.card.color)
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).stroke(palette.line.color, lineWidth: 1))
        .task(id: picture.address) { if image == nil { await load() } }
        .fullScreenCover(isPresented: $open) {
            if let image { PictureScreen(picture: picture, image: image, close: { open = false }) }
        }
    }

    private func load() async {
        failed = false
        do {
            let data = try await pictures.png(at: picture.address)
            guard let loaded = UIImage(data: data) else { throw TransportError.refused(415) }
            image = loaded
        } catch {
            failed = !Task.isCancelled
        }
    }
}

/// A picture full screen, on black: Close at the top, Save to Photos and Share at the foot.
struct PictureScreen: View {
    var picture: Picture
    var image: UIImage
    var close: () -> Void

    @State private var said: String?
    @State private var anchor = ViewAnchor()

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Spacer()
                Button(action: close) {
                    Image(systemName: "xmark")
                        .font(.body.weight(.bold))
                        .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                }
                .accessibilityLabel("Close")
            }
            .padding(.horizontal, 8)
            Image(uiImage: image)
                .resizable()
                .scaledToFit()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .accessibilityLabel("Picture \(picture.name)")
            if let said {
                Text(said)
                    .font(.footnote)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 24)
                    .padding(.top, 8)
            }
            HStack(spacing: 12) {
                Button { Task { said = await PictureActions.save(image) } } label: {
                    Label("Save to Photos", systemImage: "square.and.arrow.down")
                        .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget)
                }
                Button { PictureActions.share(image, named: picture.name, from: anchor.view) } label: {
                    Label("Share", systemImage: "square.and.arrow.up")
                        .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget)
                }
            }
            .font(.subheadline.weight(.bold))
            .padding(16)
        }
        .foregroundStyle(.white)
        .background(Color.black.ignoresSafeArea())
        .background(ViewAnchor.Probe(anchor: anchor))
    }
}

/// The UIKit view behind a SwiftUI screen, to present the share sheet from.
@MainActor
final class ViewAnchor {
    weak var view: UIView?

    struct Probe: UIViewRepresentable {
        let anchor: ViewAnchor

        func makeUIView(context: Context) -> UIView {
            let view = UIView()
            view.isUserInteractionEnabled = false
            anchor.view = view
            return view
        }

        func updateUIView(_ uiView: UIView, context: Context) {}
    }
}

/// What can be done with a picture: saved to Photos, or shared through the share sheet.
@MainActor
enum PictureActions {
    static let saved = "Saved to Photos."
    static let notAllowed = "Marcel may not add to your photos. Allow it in Settings, under Marcel, Photos."
    static let notSaved = "The picture could not be saved."

    /// Adds the picture to Photos, asking first the one time the phone needs it; only adding is asked for, never
    /// reading. The sentence that says how it went.
    static func save(_ image: UIImage) async -> String {
        guard await PHPhotoLibrary.requestAuthorization(for: .addOnly) == .authorized else { return notAllowed }
        do {
            try await PHPhotoLibrary.shared().performChanges {
                PHAssetCreationRequest.creationRequestForAsset(from: image)
            }
            return saved
        } catch {
            return notSaved
        }
    }

    /// Opens the share sheet over whatever shows `view`, with the picture as a PNG named after it. The sheet, or nil
    /// when nothing shows that view.
    @discardableResult
    static func share(_ image: UIImage, named name: String, from view: UIView?) -> UIActivityViewController? {
        guard var top = view?.window?.rootViewController else { return nil }
        while let shown = top.presentedViewController, !shown.isBeingDismissed { top = shown }
        let sheet = UIActivityViewController(activityItems: [file(of: image, named: name) ?? image],
                                             applicationActivities: nil)
        // On an iPad the sheet points at the view it came from.
        sheet.popoverPresentationController?.sourceView = view
        top.present(sheet, animated: true)
        return sheet
    }

    /// The picture as a PNG file in the app's own temporary folder, named as Marcel named it: shared as a file, it
    /// keeps its name. Nil when it cannot be written.
    static func file(of image: UIImage, named name: String) -> URL? {
        let base = (name as NSString).lastPathComponent
        let file = FileManager.default.temporaryDirectory
            .appendingPathComponent("pictures", isDirectory: true)
            .appendingPathComponent((base as NSString).deletingPathExtension + ".png")
        guard let data = image.pngData() else { return nil }
        do {
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            try data.write(to: file, options: .atomic)
            return file
        } catch {
            return nil
        }
    }
}
