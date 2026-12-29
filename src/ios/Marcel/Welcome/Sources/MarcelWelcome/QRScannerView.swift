@preconcurrency import AVFoundation
import SwiftUI
import UIKit

/// The camera, reporting each QR code it reads, one at a time (`ScanGate`). Shows a plain note where there is no camera.
struct QRScannerView: UIViewControllerRepresentable {
    let onCode: @MainActor (String) async -> Void

    init(onCode: @escaping @MainActor (String) async -> Void) { self.onCode = onCode }

    func makeUIViewController(context: Context) -> ScannerController {
        let controller = ScannerController()
        controller.onCode = onCode
        return controller
    }

    func updateUIViewController(_ controller: ScannerController, context: Context) {}

    final class ScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
        var onCode: (@MainActor (String) async -> Void)?
        private let session = AVCaptureSession()
        private var preview: AVCaptureVideoPreviewLayer?
        private var gate = ScanGate()

        override func viewDidLoad() {
            super.viewDidLoad()
            view.backgroundColor = .secondarySystemBackground
            guard let camera = AVCaptureDevice.default(for: .video),
                let input = try? AVCaptureDeviceInput(device: camera), session.canAddInput(input)
            else {
                showNote(String(localized: "No camera here. Paste the link instead.", bundle: .module))
                return
            }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return showNote(String(localized: "The camera cannot read codes.", bundle: .module)) }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            let layer = AVCaptureVideoPreviewLayer(session: session)
            layer.videoGravity = .resizeAspectFill
            view.layer.addSublayer(layer)
            preview = layer
            nonisolated(unsafe) let session = session
            DispatchQueue.global(qos: .userInitiated).async { session.startRunning() }
        }

        override func viewDidLayoutSubviews() {
            super.viewDidLayoutSubviews()
            preview?.frame = view.bounds
        }

        override func viewDidDisappear(_ animated: Bool) {
            super.viewDidDisappear(animated)
            nonisolated(unsafe) let session = session
            DispatchQueue.global(qos: .userInitiated).async { session.stopRunning() }
        }

        nonisolated func metadataOutput(
            _ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject], from connection: AVCaptureConnection
        ) {
            let code = (objects.first as? AVMetadataMachineReadableCodeObject)?.stringValue
            MainActor.assumeIsolated {
                guard let code, gate.lets(code, at: Date()) else { return }
                Task { @MainActor in
                    await onCode?(code)
                    gate.tried(at: Date())
                }
            }
        }

        private func showNote(_ text: String) {
            let label = UILabel()
            label.text = text
            label.font = .preferredFont(forTextStyle: .body)
            label.adjustsFontForContentSizeCategory = true
            label.numberOfLines = 0
            label.textAlignment = .center
            label.textColor = .secondaryLabel
            label.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(label)
            NSLayoutConstraint.activate([
                label.centerXAnchor.constraint(equalTo: view.centerXAnchor),
                label.centerYAnchor.constraint(equalTo: view.centerYAnchor),
                label.leadingAnchor.constraint(greaterThanOrEqualTo: view.leadingAnchor, constant: 16),
            ])
        }
    }
}

/// Which codes the camera hands on. It reads the same code many times a second, so a code is handed on once, and
/// nothing while it is being tried. After a try that did not work, the same code is handed on again once it was out of
/// sight for a moment and is scanned a second time (MAR-205); before, it did nothing until the app was restarted.
struct ScanGate {
    /// How long a code must be out of sight before it counts as scanned again.
    static let away: TimeInterval = 0.5

    private var last: String?
    private var lastSeen = Date.distantPast
    private(set) var trying = false

    /// Whether this read is handed on. Each read of the last code counts as seeing it.
    mutating func lets(_ code: String, at now: Date) -> Bool {
        let again = code == last
        let sinceSeen = now.timeIntervalSince(lastSeen)
        if again { lastSeen = now }
        guard !trying, !again || sinceSeen >= Self.away else { return false }
        (last, lastSeen, trying) = (code, now, true)
        return true
    }

    /// The try of the code handed on is over.
    mutating func tried(at now: Date) {
        trying = false
        lastSeen = now
    }
}
