import ActivityKit
import MarcelCore
import MarcelWidget
import SwiftUI
import WidgetKit

/// Marcel in the Dynamic Island and on the lock screen (MAR-372): Apple's Live Activity, which the app starts while it is
/// open and marcel-agent changes by push while it is closed. What it draws is in the MarcelWidget package (`Island.swift`),
/// where its pictures are tested; this only puts each view in Apple's place, and says where a tap opens the app.
struct MarcelIslandWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: MarcelIsland.self) { context in
            IslandLockScreenEntry(state: context.state)
        } dynamicIsland: { context in
            let state = context.state
            return DynamicIsland {
                DynamicIslandExpandedRegion(.center) {
                    IslandExpanded(state: state)
                }
            } compactLeading: {
                IslandLeading(state: state)
            } compactTrailing: {
                IslandTrailing(state: state)
            } minimal: {
                // Beside another app's activity: the sign when there is one, else the head.
                if let sign = state.doing.sign {
                    IslandSign(sign: sign)
                } else {
                    IslandLeading(state: state)
                }
            }
            .widgetURL(MarcelIsland.link(state.doing))
            .keylineTint(IslandLockScreen.background(state, .dark))
        }
    }
}

private struct IslandLockScreenEntry: View {
    let state: MarcelIsland.ContentState
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        IslandLockScreen(state: state)
            .activityBackgroundTint(IslandLockScreen.background(state, scheme))
            .widgetURL(MarcelIsland.link(state.doing))
    }
}
