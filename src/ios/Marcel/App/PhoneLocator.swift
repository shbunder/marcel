import CoreLocation
import MarcelCore

/// Answers Marcel's questions for the phone with iOS (LOC-1). Only when Marcel asks: no location is watched in the
/// background, and nothing is kept on the phone. The first time, iOS asks the member's permission, with the sentence
/// in the app's settings (`NSLocationWhenInUseUsageDescription`).
///
/// Everything asked of iOS has a limit that holds also when iOS does not respond at all (MAR-119).
struct PhoneLocator: PhoneAnswering {
    /// How long to wait for a position before answering that the phone does not know.
    static let patience: Duration = .seconds(10)
    /// How long to wait for the town's name, once there is a position, before answering without it.
    static let patienceForTheTown: Duration = .seconds(3)

    private enum Found {
        case location(CLLocation)
        case refused
        case nothing
    }

    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        switch await waiting(atMost: Self.patience, otherwise: .nothing, for: Self.position) {
        case .refused: return .notAllowed(to: "where this phone is")
        case .nothing: return .unknown
        case let .location(location):
            let town = await waiting(atMost: Self.patienceForTheTown, otherwise: nil) { await Self.town(of: location) }
            return .located(place: town ?? "unknown place", latitude: location.coordinate.latitude,
                            longitude: location.coordinate.longitude, timeZone: TimeZone.current.identifier)
        }
    }

    /// One position, asking permission when it has not been given yet. Whether it was refused is read from the updates:
    /// asking `CLLocationManager` for it waits for iOS's location service, however long that takes.
    private static func position() async -> Found {
        // Holding a session while it runs is what makes iOS ask for permission the first time.
        let session = CLServiceSession(authorization: .whenInUse)
        defer { session.invalidate() }
        do {
            for try await update in CLLocationUpdate.liveUpdates() {
                if update.authorizationDenied || update.authorizationDeniedGlobally || update.authorizationRestricted {
                    return .refused
                }
                if let location = update.location { return .location(location) }
            }
        } catch {}
        return .nothing
    }

    /// The town and country, as iOS names them; nil when it cannot.
    private static func town(of location: CLLocation) async -> String? {
        let marks = try? await CLGeocoder().reverseGeocodeLocation(location)
        let named = [marks?.first?.locality, marks?.first?.country].compactMap { $0 }
        return named.isEmpty ? nil : named.joined(separator: ", ")
    }
}
