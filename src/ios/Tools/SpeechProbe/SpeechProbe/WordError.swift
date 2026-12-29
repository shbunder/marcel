import Foundation

/// The share of wrong words: (swapped + dropped + added words) / words in the sentence, as speech tests count it.
/// Case, punctuation and accents do not count, so "Één café?" and "een cafe" are the same words.
enum WordError {
    static func words(_ text: String) -> [String] {
        let folded = text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: nil).lowercased()
        let kept = folded.map { c -> Character in
            c.isLetter || c.isNumber || c == "'" || c == "-" ? c : " "
        }
        return String(kept).split(separator: " ").map(String.init)
    }

    static func rate(expected: String, heard: String) -> Double {
        let want = words(expected), got = words(heard)
        guard !want.isEmpty else { return got.isEmpty ? 0 : 1 }
        return Double(distance(want, got)) / Double(want.count)
    }

    /// Edit distance between two lists of words.
    static func distance(_ a: [String], _ b: [String]) -> Int {
        guard !a.isEmpty else { return b.count }
        var row = Array(0...b.count)
        for i in 1...a.count {
            var previous = row[0]
            row[0] = i
            for j in stride(from: 1, through: b.count, by: 1) {
                let current = row[j]
                row[j] = a[i - 1] == b[j - 1] ? previous : 1 + min(previous, row[j], row[j - 1])
                previous = current
            }
        }
        return row[b.count]
    }
}
