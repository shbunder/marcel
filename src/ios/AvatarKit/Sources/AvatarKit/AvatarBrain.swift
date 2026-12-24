/// How an avatar moves when nothing happens. Times are in milliseconds; a range is the shortest and the longest time
/// between two of the same thing.
struct AvatarTemperament: Sendable {
    /// A small thing it does by itself, and for how many beats.
    enum Gesture: Sendable {
        case smile, hop, twitch, wag, yawn, hum, wink, ponder, doze

        var beats: Int {
            switch self {
            case .twitch: 4
            case .wink: 7
            case .hop: 8
            case .wag: 10
            case .smile: 12
            case .yawn: 13
            case .ponder: 14
            case .hum, .doze: 20
            }
        }
    }

    let name: String
    /// How often this temperament turns up in a shuffle.
    let weight: Int
    let breath: Int
    let blink: ClosedRange<Double>
    let glance: ClosedRange<Double>
    let gesture: ClosedRange<Double>
    var rest = AvatarMood.neutral
    /// Now and then hops as it breathes in.
    var bouncy = false
    var blushes = false
    /// The gestures it likes, by weight.
    let does: [(Gesture, weight: Int)]
    /// How long it is left alone before its eyes droop; ten seconds later it sleeps.
    let drowsyAfter: Int

    static let all = [
        AvatarTemperament(
            name: "calm", weight: 22, breath: 2600, blink: 3000...7000, glance: 5000...11000, gesture: 6000...12000,
            does: [(.smile, 3), (.twitch, 2), (.wag, 2), (.yawn, 1), (.doze, 1)], drowsyAfter: 30000),
        AvatarTemperament(
            name: "cheerful", weight: 20, breath: 1700, blink: 2600...6000, glance: 4000...9000, gesture: 3500...8000,
            bouncy: true, does: [(.smile, 4), (.hop, 3), (.wag, 3), (.hum, 2), (.wink, 1), (.twitch, 1)],
            drowsyAfter: 34000),
        AvatarTemperament(
            name: "curious", weight: 18, breath: 2100, blink: 2400...5200, glance: 2200...5200, gesture: 4500...9000,
            does: [(.twitch, 4), (.ponder, 3), (.smile, 2), (.wag, 1)], drowsyAfter: 34000),
        AvatarTemperament(
            name: "dreamy", weight: 14, breath: 3300, blink: 3600...8000, glance: 6000...12000, gesture: 5000...10000,
            does: [(.yawn, 4), (.doze, 3), (.hum, 2), (.smile, 2), (.twitch, 1)], drowsyAfter: 20000),
        AvatarTemperament(
            name: "bold", weight: 12, breath: 2200, blink: 3000...6500, glance: 4500...9000, gesture: 4500...10000,
            rest: .cocky, does: [(.wink, 3), (.hop, 2), (.smile, 2), (.wag, 2), (.twitch, 1)], drowsyAfter: 36000),
        AvatarTemperament(
            name: "shy", weight: 9, breath: 2400, blink: 2200...5000, glance: 3000...6500, gesture: 5500...11000,
            blushes: true, does: [(.twitch, 3), (.smile, 2), (.ponder, 2), (.wag, 1)], drowsyAfter: 30000),
        AvatarTemperament(
            name: "grumpy", weight: 5, breath: 2900, blink: 3400...7500, glance: 5000...10000, gesture: 6000...12000,
            rest: .grumpy, does: [(.yawn, 3), (.twitch, 3), (.wag, 1), (.smile, 1)], drowsyAfter: 26000),
    ]
}

extension AvatarLook {
    /// Each animal has its own temperament, the same on every phone: a number worked out from its short code.
    var temperament: AvatarTemperament {
        var seed: UInt32 = 0
        for byte in code.utf8 { seed = seed &* 31 &+ UInt32(byte) }
        var numbers = SeededNumbers(seed: seed)
        return weighted(AvatarTemperament.all.map { ($0, $0.weight) }, roll: numbers.next())
    }
}

/// Decides an avatar's pose, moment by moment: it breathes, blinks at uneven times, glances around, reacts when it is
/// poked and dozes off when left alone. Nothing plays in a loop.
///
/// Every movement, and everything that happens to it, lands on one beat, the way hand-made pixel animation does it:
/// two movements can never be a split second apart and flicker. Times are in milliseconds from any fixed moment, and
/// must not go back.
final class AvatarBrain {
    /// About eight pictures a second.
    static let beat = 120

    private let temperament: AvatarTemperament
    private let gestures: [(AvatarTemperament.Gesture, weight: Int)]
    private let dozes: Bool
    private let random: () -> Double
    /// A whole, even number of beats.
    private let breath: Int

    private var state: AvatarState
    private var since: Int
    private var lastTouch: Int
    private var blinkAt: Int, blinkEnd = 0, secondBlinkAt: Int?
    private var glanceAt: Int, glance: (x: Int, until: Int)?
    private var gestureAt: Int
    private var gesture: (kind: AvatarTemperament.Gesture, start: Int, until: Int, isLeft: Bool)?
    private var reaction: (mood: AvatarMood, start: Int, until: Int, hops: Bool)?
    /// What happened since the last beat; it shows on the next one.
    private var pending: [(at: Int, change: (Int) -> Void)] = []

    /// `dozes: false` keeps it awake however long it is left alone. `random` gives numbers from 0 up to 1.
    init(look: AvatarLook, state: AvatarState = .idle, at time: Int, dozes: Bool = true,
         random: @escaping () -> Double = { .random(in: 0..<1) }) {
        let temperament = look.temperament, animal = look.recipe?.animal ?? .standIn
        self.temperament = temperament
        self.state = state
        self.dozes = dozes
        self.random = random
        gestures = temperament.does.filter { gesture, _ in
            switch gesture {
            case .wag: animal.wags
            case .twitch: animal.twitches
            default: true
            }
        }
        breath = Int((Double(temperament.breath) / Double(Self.beat) / 2).rounded()) * 2 * Self.beat
        let now = Self.onBeat(time)
        since = now
        lastTouch = now
        blinkAt = now + Self.onBeat(Self.between(temperament.blink, random) / 2)
        glanceAt = now + Self.between(temperament.glance, random)
        gestureAt = now + Self.onBeat(Int(Double(Self.between(temperament.gesture, random)) * 0.6))
    }

    private static func onBeat(_ time: Int) -> Int { time.floorDiv(beat) * beat }

    private static func between(_ range: ClosedRange<Double>, _ random: () -> Double) -> Int {
        onBeat(Int(range.lowerBound + random() * (range.upperBound - range.lowerBound)))
    }

    // MARK: What happens to it

    func set(_ new: AvatarState, at time: Int) {
        onNextBeat(time) { [unowned self] now in
            guard new != state else { return }
            state = new
            since = now
            lastTouch = now
            gesture = nil
            reaction = nil
            glance = nil
            gestureAt = now + Self.between(temperament.gesture, random)
        }
    }

    /// The member tapped it: it reacts, or wakes with a start.
    func poke(at time: Int) {
        onNextBeat(time) { [unowned self] now in
            let end = now + 12 * Self.beat
            if isAsleep(now) {
                reaction = (.startled, now, end, false)
            } else {
                let moods: [AvatarMood] = temperament.rest == .grumpy ? [.startled, .wink]
                    : [.happy, .laughing, .love, .wink, .excited]
                reaction = (moods[Int(random() * Double(moods.count))], now, end, true)
            }
            lastTouch = now
        }
    }

    private func onNextBeat(_ time: Int, _ change: @escaping (Int) -> Void) {
        pending.append((Self.onBeat(time) + Self.beat, change))
    }

    private func isAsleep(_ now: Int) -> Bool {
        isIdle && dozes && now - lastTouch > temperament.drowsyAfter + 10_000
    }

    private var isIdle: Bool {
        switch state { case .idle, .mood: true; default: false }
    }

    // MARK: The pose

    func pose(at time: Int) -> AvatarPose {
        let now = Self.onBeat(time)
        while let next = pending.first, next.at <= now {
            pending.removeFirst()
            next.change(now)
        }
        var (pose, resting) = stance(now)
        react(now, &pose, &resting)
        gesticulate(now, &pose, resting)
        breathe(now, &pose, resting)
        look(now, &pose, resting)
        blink(now, &pose)
        pose.beat = pose.mood.moves ? now / Self.beat : 0
        return pose
    }

    /// The pose with Reduce Motion on: the state's lasting face, standing still.
    static func still(_ state: AvatarState, _ temperament: AvatarTemperament) -> AvatarPose {
        let mood: AvatarMood = switch state {
        case .idle, .mood: temperament.rest
        case .thinking: .thinking
        case .working, .reading: .working
        case .talking: .talking
        case .needsYou: .waiting
        case .done: .happy
        case .error: .worried
        }
        return AvatarPose(mood: mood)
    }

    /// What its state looks like, and whether it is at rest (free to glance around and make small gestures).
    private func stance(_ now: Int) -> (AvatarPose, resting: Bool) {
        let beats = (now - since) / Self.beat
        switch state {
        case .thinking: return (AvatarPose(mood: .thinking, lookX: beats / 14 % 2 == 0 ? 1 : -1, lookY: -1), false)
        case .working, .reading: return (AvatarPose(mood: .working), false)
        case .talking: return (AvatarPose(mood: .talking), false)
        case .needsYou: return (AvatarPose(mood: beats < 9 ? .surprised : .waiting), false)
        case .done: return (AvatarPose(mood: beats < 13 ? .excited : .happy, hop: beats < 8 ? hopping(beats) : 0), false)
        case .error: return (AvatarPose(mood: .worried), false)
        case .idle, .mood:
            if isAsleep(now) { return (AvatarPose(mood: .sleepy), false) }
            if dozes, now - lastTouch > temperament.drowsyAfter { return (AvatarPose(mood: .drowsy), false) }
            return (AvatarPose(mood: temperament.rest), true)
        }
    }

    /// Two beats up, two beats down.
    private func hopping(_ beats: Int) -> Int { beats % 4 < 2 ? -1 : 0 }

    private func react(_ now: Int, _ pose: inout AvatarPose, _ resting: inout Bool) {
        if let current = reaction, now >= current.until { reaction = nil }
        guard let reaction else { return }
        let beats = (now - reaction.start) / Self.beat
        pose.mood = reaction.mood
        if reaction.hops, beats < 8, hopping(beats) == -1 { pose.hop = -1 }
        resting = false
    }

    private func gesticulate(_ now: Int, _ pose: inout AvatarPose, _ resting: Bool) {
        if let current = gesture, now >= current.until || !resting {
            gesture = nil
            gestureAt = now + Self.between(temperament.gesture, random)
        }
        if resting, gesture == nil, now >= gestureAt {
            let kind = weighted(gestures, roll: random())
            gesture = (kind, now, now + kind.beats * Self.beat, random() < 0.5)
        }
        guard let gesture else { return }
        let beats = (now - gesture.start) / Self.beat
        switch gesture.kind {
        case .smile: pose.mood = .happy
        case .hop: pose.hop = hopping(beats)
        case .twitch: pose.ear = beats == 0 || beats == 2 ? (gesture.isLeft ? .left : .right) : .none
        case .wag: pose.tail = beats % 2
        case .yawn: pose.mood = beats < 2 || beats >= gesture.kind.beats - 2 ? .yawnEdge : .yawn
        case .hum: pose.mood = .singing
        case .wink: pose.mood = .wink
        case .ponder:
            pose.mood = .thinking
            pose.lookX = gesture.isLeft ? -1 : 1
            pose.lookY = -1
        case .doze: pose.mood = .calm
        }
    }

    /// The head sinks a pixel for half of every breath. Asleep, it breathes half as fast.
    private func breathe(_ now: Int, _ pose: inout AvatarPose, _ resting: Bool) {
        let breath = isAsleep(now) ? breath * 2 : breath
        let into = now.mod(breath)
        pose.sink = into >= breath / 2 ? 1 : 0
        let hopsThisBreath = (now.floorDiv(breath) * 7).mod(25) < 3
        if temperament.bouncy, resting, gesture == nil, hopsThisBreath, [2, 3].contains(into / Self.beat) {
            pose.hop = -1
        }
    }

    /// The eyes glance aside now and then.
    private func look(_ now: Int, _ pose: inout AvatarPose, _ resting: Bool) {
        guard resting, gesture == nil else { return }
        if let current = glance, now >= current.until {
            glance = nil
            glanceAt = now + Self.between(temperament.glance, random)
        }
        if glance == nil, now >= glanceAt {
            let x = random() < 0.5 ? -1 : 1
            glance = (x, now + max(4 * Self.beat, Self.between(500...1600, random)))
        }
        if let glance { pose.lookX = glance.x }
    }

    /// One beat shut, at uneven times, now and then twice.
    private func blink(_ now: Int, _ pose: inout AvatarPose) {
        if now >= blinkAt {
            blinkEnd = now + Self.beat
            secondBlinkAt = random() < 0.15 ? now + 3 * Self.beat : nil
            blinkAt = now + Self.between(temperament.blink, random)
        }
        if let second = secondBlinkAt, now >= second {
            blinkEnd = now + Self.beat
            secondBlinkAt = nil
        }
        pose.blinking = now < blinkEnd
    }
}

extension Int {
    /// Remainder that is never negative.
    func mod(_ n: Int) -> Int { ((self % n) + n) % n }
    /// Division that rounds down, also for negative numbers.
    func floorDiv(_ n: Int) -> Int { (self - mod(n)) / n }
}
