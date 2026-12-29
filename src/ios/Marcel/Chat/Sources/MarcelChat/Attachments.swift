import MarcelCore
import PhotosUI
import PixelKit
import SwiftUI
import UniformTypeIdentifiers
#if canImport(UIKit)
import UIKit
import VisionKit
#endif

/// Where a photo or file comes from: the four rows of the plus (MAR-242).
enum AttachmentSource: String, Identifiable, CaseIterable {
    case camera, photos, files, scanner

    var id: Self { self }

    var title: String {
        switch self {
        case .camera: String(localized: "Take photo", bundle: .module)
        case .photos: String(localized: "Choose photo", bundle: .module)
        case .files: String(localized: "Choose file", bundle: .module)
        case .scanner: String(localized: "Scan document", bundle: .module)
        }
    }

    var symbol: String {
        switch self {
        case .camera: "camera"
        case .photos: "photo.on.rectangle"
        case .files: "doc"
        case .scanner: "doc.viewfinder"
        }
    }

    /// Whether this phone can do it: no camera, no photo and no scan.
    var isAvailable: Bool {
        #if canImport(UIKit)
        switch self {
        case .camera: UIImagePickerController.isSourceTypeAvailable(.camera)
        case .scanner: VNDocumentCameraViewController.isSupported
        case .photos, .files: true
        }
        #else
        false
        #endif
    }
}

/// The plus left of the message field: take a photo, choose one, choose a file, or scan a document (MAR-242).
struct PlusMenu: View {
    var look: MemberLook
    var pick: (AttachmentSource) -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Menu {
            ForEach(AttachmentSource.allCases.filter(\.isAvailable)) { source in
                Button(source.title, systemImage: source.symbol) { pick(source) }
            }
        } label: {
            Image(systemName: "plus")
                .font(.body.weight(.bold))
                .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                .foregroundStyle(Neutral.text(scheme).color)
                .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                .background(Neutral.field(scheme).color, in: Circle())
        }
        .accessibilityLabel(String(localized: "Add a photo or file", bundle: .module))
    }
}

/// What goes with the next message, above the field: a thumbnail of each photo or file with a cross to take it out,
/// and why the last one could not be added (MAR-242).
struct AttachmentTray: View {
    var attachments: [Attachment]
    var problem: String?
    var remove: (String) -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        if !attachments.isEmpty || problem != nil {
            VStack(alignment: .leading, spacing: 6) {
                if !attachments.isEmpty {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(attachments) { attachment in
                                AttachmentThumbnail(attachment: attachment, side: 64, bytes: { $0.data })
                                    .overlay(alignment: .topTrailing) { cross(attachment) }
                                    .padding(.top, 6)
                                    .padding(.trailing, 6)
                            }
                        }
                    }
                }
                if let problem {
                    Text(problem)
                        .font(.caption)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func cross(_ attachment: Attachment) -> some View {
        Button { remove(attachment.id) } label: {
            Image(systemName: "xmark.circle.fill")
                .font(.title3)
                .symbolRenderingMode(.palette)
                .foregroundStyle(Color.white, Color.black.opacity(0.7))
                .frame(width: 32, height: 32)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .offset(x: 12, y: -12)
        .accessibilityLabel(String(localized: "Remove \(attachment.title)", bundle: .module))
    }
}

/// One photo, drawn from its bytes, or one file, as a tile with its name.
struct AttachmentThumbnail: View {
    var attachment: Attachment
    var side: CGFloat
    /// Gives its bytes: its own, or fetched from the backend.
    var bytes: (Attachment) async -> Data?

    @State private var picture: Image?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Group {
            if attachment.isPhoto {
                ZStack {
                    Neutral.field(scheme).color
                    if let picture { picture.resizable().scaledToFill() }
                }
            } else {
                VStack(spacing: 4) {
                    Image(systemName: "doc.text.fill").font(.title2)
                    Text(attachment.title).font(.caption2).lineLimit(1).truncationMode(.middle)
                }
                .foregroundStyle(Neutral.text(scheme).color)
                .padding(6)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Neutral.field(scheme).color)
            }
        }
        .frame(width: side, height: side)
        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(attachment.title)
        .task(id: attachment.id) {
            guard attachment.isPhoto, picture == nil, let data = await bytes(attachment) else { return }
            picture = Self.thumbnail(data, side: side)
        }
    }

    private static func thumbnail(_ data: Data, side: CGFloat) -> Image? {
        #if canImport(UIKit)
        let scale = 3.0
        guard let image = UIImage(data: data),
              let small = image.preparingThumbnail(of: CGSize(width: side * scale, height: side * scale)) ?? Optional(image)
        else { return nil }
        return Image(uiImage: small)
        #else
        return nil
        #endif
    }
}

/// The photos and files of the member's own message, right-aligned above its words.
struct SentAttachments: View {
    var attachments: [Attachment]
    var bytes: (Attachment) async -> Data?

    var body: some View {
        HStack(spacing: 6) {
            ForEach(attachments) { attachment in
                AttachmentThumbnail(attachment: attachment, side: attachments.count == 1 ? 160 : 96, bytes: bytes)
            }
        }
    }
}

// MARK: Turning what was picked into what is sent

/// Makes a photo or file what the backend takes: a photo as a JPEG at most 2048 points on its long side, so it fits
/// well under 5 MB and the model reads it at full detail; a PDF as it is; a scan's pages as one PDF.
enum AttachmentMaking {
    /// The longest side of a photo that is sent.
    static let longestSide: CGFloat = 2048

    /// Why a picked file could not be added, when it could not be read.
    static var unreadable: String { String(localized: "This photo or file could not be read, so it was not added.", bundle: .module) }

    /// What a file the member chose becomes: a PDF as it is, a picture as a JPEG, anything else as its own kind (which
    /// the message box then refuses in the backend's words).
    static func file(_ data: Data, type: UTType?, name: String?) -> Attachment? {
        if type?.conforms(to: .pdf) == true {
            return Attachment(mediaType: "application/pdf", data: data, name: name)
        }
        if type?.conforms(to: .image) == true {
            return photo(data).map { Attachment(mediaType: "image/jpeg", data: $0, name: name) }
        }
        return Attachment(mediaType: type?.preferredMIMEType ?? "application/octet-stream", data: data, name: name)
    }

    /// A photo's bytes, in any kind iOS reads (HEIC from the camera roll), as a JPEG the backend takes.
    static func photo(_ data: Data) -> Data? {
        #if canImport(UIKit)
        guard let image = UIImage(data: data) else { return nil }
        return jpeg(image)
        #else
        return nil
        #endif
    }

    #if canImport(UIKit)
    static func jpeg(_ image: UIImage, longest: CGFloat = longestSide, quality: CGFloat = 0.8) -> Data? {
        let size = image.size
        let scale = min(1, longest / max(size.width, size.height, 1))
        let target = CGSize(width: (size.width * scale).rounded(), height: (size.height * scale).rounded())
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let drawn = UIGraphicsImageRenderer(size: target, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: target))
        }
        return drawn.jpegData(compressionQuality: quality)
    }

    /// What a photo from the camera becomes: a JPEG, as a photo chosen from the library. Nil when it cannot be drawn.
    static func camera(_ image: UIImage) -> Attachment? {
        jpeg(image).map { Attachment(mediaType: "image/jpeg", data: $0) }
    }

    /// What a finished scan becomes: its pages, in order, as one PDF called "Scan". Nil for a scan without pages (the
    /// member cancelled). One over 5 MB is still made: the message box refuses it in the backend's words, as any file.
    static func scan(_ pages: [UIImage]) -> Attachment? {
        guard !pages.isEmpty else { return nil }
        return Attachment(mediaType: "application/pdf", data: pdf(pages: pages), name: String(localized: "Scan", bundle: .module))
    }

    /// A scan's pages as one PDF, each page a JPEG of at most 1600 points on its long side: readable for the model,
    /// and ten pages stay well under 5 MB.
    static func pdf(pages: [UIImage]) -> Data {
        let pageWidth: CGFloat = 612
        return UIGraphicsPDFRenderer(bounds: CGRect(x: 0, y: 0, width: pageWidth, height: 792)).pdfData { context in
            for page in pages {
                guard let data = jpeg(page, longest: 1600, quality: 0.6), let small = UIImage(data: data) else { continue }
                let height = pageWidth * small.size.height / max(small.size.width, 1)
                let bounds = CGRect(x: 0, y: 0, width: pageWidth, height: height)
                context.beginPage(withBounds: bounds, pageInfo: [:])
                small.draw(in: bounds)
            }
        }
    }
    #endif
}

// MARK: The camera and the scanner

#if canImport(UIKit)
/// iOS's own camera, for one photo.
struct CameraPicker: UIViewControllerRepresentable {
    var took: (UIImage?) -> Void

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ picker: UIImagePickerController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(took: took) }

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let took: (UIImage?) -> Void

        init(took: @escaping (UIImage?) -> Void) {
            self.took = took
        }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            took(info[.originalImage] as? UIImage)
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { took(nil) }
    }
}

/// VisionKit's document scanner: finds the page, straightens it, and gives each page as a picture.
struct DocumentScanner: UIViewControllerRepresentable {
    var scanned: ([UIImage]) -> Void

    func makeUIViewController(context: Context) -> VNDocumentCameraViewController {
        let scanner = VNDocumentCameraViewController()
        scanner.delegate = context.coordinator
        return scanner
    }

    func updateUIViewController(_ scanner: VNDocumentCameraViewController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(scanned: scanned) }

    final class Coordinator: NSObject, VNDocumentCameraViewControllerDelegate {
        let scanned: ([UIImage]) -> Void

        init(scanned: @escaping ([UIImage]) -> Void) {
            self.scanned = scanned
        }

        func documentCameraViewController(_ controller: VNDocumentCameraViewController,
                                          didFinishWith scan: VNDocumentCameraScan) {
            scanned((0..<scan.pageCount).map(scan.imageOfPage))
        }

        func documentCameraViewControllerDidCancel(_ controller: VNDocumentCameraViewController) { scanned([]) }

        func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFailWithError error: Error) {
            scanned([])
        }
    }
}
#endif

/// Shows the picker the plus asked for, and puts what was picked in the message box (MAR-242).
struct AttachmentPickers: ViewModifier {
    @Binding var source: AttachmentSource?
    var model: ChatModel

    @State private var photo: PhotosPickerItem?

    func body(content: Content) -> some View {
        content
            .photosPicker(isPresented: shows(.photos), selection: $photo, matching: .images)
            .onChange(of: photo) { _, item in
                guard let item else { return }
                photo = nil
                Task {
                    let data = try? await item.loadTransferable(type: Data.self)
                    if let jpeg = data.flatMap(AttachmentMaking.photo) {
                        model.add(Attachment(mediaType: "image/jpeg", data: jpeg))
                    } else {
                        model.couldNotAdd(AttachmentMaking.unreadable)
                    }
                }
            }
            .fileImporter(isPresented: shows(.files), allowedContentTypes: [.pdf, .image]) { result in
                guard case .success(let url) = result else { return }
                let opened = url.startAccessingSecurityScopedResource()
                defer { if opened { url.stopAccessingSecurityScopedResource() } }
                let type = (try? url.resourceValues(forKeys: [.contentTypeKey]))?.contentType ?? UTType(filenameExtension: url.pathExtension)
                guard let data = try? Data(contentsOf: url),
                      let attachment = AttachmentMaking.file(data, type: type, name: url.lastPathComponent) else {
                    return model.couldNotAdd(AttachmentMaking.unreadable)
                }
                model.add(attachment)
            }
            #if canImport(UIKit)
            .fullScreenCover(isPresented: shows(.camera)) {
                CameraPicker { image in
                    source = nil
                    if let photo = image.flatMap(AttachmentMaking.camera) { model.add(photo) }
                }
                .ignoresSafeArea()
            }
            .fullScreenCover(isPresented: shows(.scanner)) {
                DocumentScanner { pages in
                    source = nil
                    if let scan = AttachmentMaking.scan(pages) { model.add(scan) }
                }
                .ignoresSafeArea()
            }
            #endif
    }

    /// Whether the picker for this source shows; closing it forgets the source.
    private func shows(_ which: AttachmentSource) -> Binding<Bool> {
        Binding(get: { source == which }, set: { if !$0, source == which { source = nil } })
    }
}
