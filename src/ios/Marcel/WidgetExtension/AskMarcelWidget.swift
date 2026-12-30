import MarcelCore
import MarcelWidget
import SwiftUI
import WidgetKit

/// The home-screen widget (APP-WIDGET): the member's avatar in its colours and "Ask Juno". It reads the card the app
/// keeps in the App Group (`UserDefaultsWidgetShelf`) and nothing else; the app tells it to draw again when the name or
/// the avatar changes, so it has no timeline of its own. What it draws is `AskWidgetContent` in the MarcelWidget package,
/// where its pictures are tested.
@main
struct MarcelWidgets: WidgetBundle {
    var body: some Widget {
        AskMarcelWidget()
        // In the Dynamic Island and on the lock screen (MAR-372).
        MarcelIslandWidget()
    }
}

struct AskMarcelWidget: Widget {
    static let kind = "AskMarcel" // not shown: the widget's name in code

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: Self.kind, provider: CardProvider()) { entry in
            AskWidgetEntryView(card: entry.card)
        }
        .configurationDisplayName("Ask your Marcel")
        .description("Your Marcel on the Home Screen. Tap it to open your conversation.")
        .supportedFamilies([.systemSmall])
    }
}

struct CardEntry: TimelineEntry {
    let date: Date
    let card: WidgetCard?
}

struct CardProvider: TimelineProvider {
    private var card: WidgetCard? { UserDefaultsWidgetShelf().load() }

    func placeholder(in context: Context) -> CardEntry {
        CardEntry(date: .now, card: WidgetCard(name: Assistant.marcel.name))
    }

    func getSnapshot(in context: Context, completion: @escaping (CardEntry) -> Void) {
        completion(CardEntry(date: .now, card: card))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<CardEntry>) -> Void) {
        // Nothing changes by itself: the app reloads the widget when it writes a new card.
        completion(Timeline(entries: [CardEntry(date: .now, card: card)], policy: .never))
    }
}

struct AskWidgetEntryView: View {
    let card: WidgetCard?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        AskWidgetContent(card: card)
            .containerBackground(AskWidget.background(card, scheme), for: .widget)
            .widgetURL(AskWidget.url)
    }
}
