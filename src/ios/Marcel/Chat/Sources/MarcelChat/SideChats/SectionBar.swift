import PixelKit
import SwiftUI

/// The places under the message box (ADR-025): the conversation, and the side chats. Icons only, with a pill behind the
/// place the member is in. No field and no border around them.
enum ChatSection: Hashable, CaseIterable {
    case conversation, sides

    var title: String {
        switch self {
        case .conversation: String(localized: "Conversation", bundle: .module)
        case .sides: String(localized: "Side chats", bundle: .module)
        }
    }

    var symbol: String {
        switch self {
        case .conversation: "bubble.left"
        case .sides: "bubble.left.and.bubble.right"
        }
    }
}

struct SectionBar: View {
    @Binding var section: ChatSection
    @Environment(\.colorScheme) private var scheme
    @Namespace private var pill

    var body: some View {
        HStack(spacing: PixelMetrics.steps(8)) {
            ForEach(ChatSection.allCases, id: \.self) { place in
                Button {
                    withAnimation(.easeOut(duration: 0.2)) { section = place }
                } label: {
                    Image(systemName: place.symbol)
                        .font(.title3)
                        .frame(minWidth: 64, minHeight: 44)
                        .foregroundStyle(section == place ? Neutral.text(scheme).color : Neutral.quiet(scheme).color)
                        .background {
                            if section == place {
                                Capsule().fill(Neutral.field(scheme).color).matchedGeometryEffect(id: "pill", in: pill)
                            }
                        }
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(place.title)
                .accessibilityAddTraits(section == place ? .isSelected : [])
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, PixelMetrics.steps(1))
        .background(Neutral.background(scheme).color)
    }
}
