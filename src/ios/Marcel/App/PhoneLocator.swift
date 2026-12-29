import CoreLocation
import MarcelCore

/// Answers Marcel's questions for the phone with iOS (LOC-1). Only when Marcel asks: no location is watched in the
/// background, and nothing is kept on the phone. The first time, iOS asks the member's permission, with the sentence
/// in the app's settings (`NSLocationWhenInUseUsageDescription`).
///
/// How long to wait is decided in MarcelCore (`PositionWait`): two minutes while iOS's question is on screen, ten
/// seconds otherwise (MAR-125). Everything asked of iOS has a limit that holds also when iOS does not respond at all
/// (MAR-119): the wait is checked on a timer, and iOS's updates are read in a task nobody waits for.
struct PhoneLocator: PhoneAnswering {
    /// How long to wait for the town's name, once there is a position, before answering without it.
    static let patienceForTheTown: Duration = .seconds(3)

    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        switch await Self.position() {
        case .refused: return .notAllowed(to: "where this phone is") // not shown: words for the model
        case .nothing: return .unknown
        case let .fix(location):
            let town = await waiting(atMost: Self.patienceForTheTown, otherwise: nil) { await Self.town(of: location) }
            // not shown: words for the model
            return .located(place: town ?? "unknown place", latitude: location.coordinate.latitude,
                            longitude: location.coordinate.longitude, timeZone: TimeZone.current.identifier)
        }
    }

    /// One position, asking permission when it has not been given yet. Whether it was refused and whether iOS's
    /// question is on screen are read from the updates: asking `CLLocationManager` for them waits for iOS's location
    /// service, however long that takes.
    private static func position() async -> PositionWait<CLLocation>.Outcome {
        let wait = PositionWait<CLLocation>()
        // Holding a session while it runs is what makes iOS ask for permission the first time.
        let session = CLServiceSession(authorization: .whenInUse)
        let reading = Task {
            do {
                for try await update in CLLocationUpdate.liveUpdates() {
                    if update.authorizationDenied || update.authorizationDeniedGlobally || update.authorizationRestricted {
                        wait.report(.refused)
                        return
                    }
                    wait.report(.questionOpen(update.authorizationRequestInProgress))
                    if let location = update.location {
                        wait.report(.fix(location))
                        return
                    }
                }
            } catch {}
            wait.finish()
        }
        defer {
            reading.cancel()
            session.invalidate()
        }
        while true {
            if let outcome = wait.outcome() { return outcome }
            do {
                try await Task.sleep(for: .milliseconds(50))
            } catch {
                return .nothing  // nobody listens any more
            }
        }
    }

    /// The town and country, as iOS names them; nil when it cannot.
    private static func town(of location: CLLocation) async -> String? {
        let marks = try? await CLGeocoder().reverseGeocodeLocation(location)
        let named = [marks?.first?.locality, marks?.first?.country].compactMap { $0 }
        return named.isEmpty ? nil : named.joined(separator: ", ")
    }
}
