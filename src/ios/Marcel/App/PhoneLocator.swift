import CoreLocation
import MarcelCore

/// Answers Marcel's questions for the phone with iOS (LOC-1). Only when Marcel asks: no location is watched in the
/// background, and nothing is kept on the phone. The first time, iOS asks the member's permission, with the sentence
/// in the app's settings (`NSLocationWhenInUseUsageDescription`).
struct PhoneLocator: PhoneAnswering {
    /// How long to wait for a position before answering that the phone does not know.
    static let patience: Duration = .seconds(10)

    func answer(_ tool: String) async -> PhoneAnswer {
        guard tool == "phone_location" else { return .unknown }
        guard let location = await Self.position() else {
            return Self.refused ? .notAllowed : .unknown
        }
        return .located(place: await Self.town(of: location), latitude: location.coordinate.latitude,
                        longitude: location.coordinate.longitude, timeZone: TimeZone.current.identifier)
    }

    private static var refused: Bool {
        let status = CLLocationManager().authorizationStatus
        return status == .denied || status == .restricted
    }

    /// One position, asking permission when it has not been given yet; nil when refused or not in time.
    private static func position() async -> CLLocation? {
        // Holding a session while it runs is what makes iOS ask for permission the first time.
        let session = CLServiceSession(authorization: .whenInUse)
        defer { session.invalidate() }
        return await withTaskGroup(of: CLLocation?.self) { group in
            group.addTask {
                do {
                    for try await update in CLLocationUpdate.liveUpdates() {
                        if update.authorizationDenied || update.authorizationDeniedGlobally { return nil }
                        if let location = update.location { return location }
                    }
                } catch {}
                return nil
            }
            group.addTask {
                try? await Task.sleep(for: patience)
                return nil
            }
            let first = await group.next() ?? nil
            group.cancelAll()
            return first
        }
    }

    /// The town and country, as iOS names them; the position's numbers when it cannot.
    private static func town(of location: CLLocation) async -> String {
        let marks = try? await CLGeocoder().reverseGeocodeLocation(location)
        let named = [marks?.first?.locality, marks?.first?.country].compactMap { $0 }
        return named.isEmpty ? "unknown place" : named.joined(separator: ", ")
    }
}
