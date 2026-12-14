import Foundation
import NaturalLanguage

// Each submitted line points to its source draft line (1-based), or 0 for new work.
struct Section: Decodable {
    let draft: [String]
    let final: [String]
    let match: [Int]
}

struct Counts: Encodable {
    let draft, final, retained, exact, kept, total: Int
}

enum InputError: Error { case pairing, emptyLine }

func words(_ line: String) throws -> [String] {
    let text = line.precomposedStringWithCompatibilityMapping.lowercased()
    let tokenizer = NLTokenizer(unit: .word)
    tokenizer.setLanguage(.simplifiedChinese)
    tokenizer.string = text
    let result = tokenizer.tokens(for: text.startIndex..<text.endIndex)
        .map { String(text[$0]) }
        .filter { $0.rangeOfCharacter(from: .alphanumerics) != nil }
    guard !result.isEmpty else { throw InputError.emptyLine }
    return result
}

func normalized(_ line: String) -> String {
    line.precomposedStringWithCompatibilityMapping.lowercased().filter { $0.isLetter || $0.isNumber }
}

// Longest common subsequence. Each matched word occurrence counts at most once.
func sharedWords(_ left: [String], _ right: [String]) -> Int {
    var row = Array(repeating: 0, count: right.count + 1)
    for a in left {
        var diagonal = 0
        for (j, b) in right.enumerated() {
            let previous = row[j + 1]
            row[j + 1] = a == b ? diagonal + 1 : max(previous, row[j])
            diagonal = previous
        }
    }
    return row[right.count]
}

func measure(_ input: Section) throws -> Counts {
    let paired = input.match.filter { $0 != 0 }
    guard input.match.count == input.final.count,
          paired.allSatisfy({ $0 > 0 && $0 <= input.draft.count }),
          Set(paired).count == paired.count else { throw InputError.pairing }
    let before = try input.draft.map(words)
    let after = try input.final.map(words)
    var kept = 0, exact = 0
    for (j, index) in input.match.enumerated() where index != 0 {
        kept += sharedWords(before[index - 1], after[j])
        if normalized(input.draft[index - 1]) == normalized(input.final[j]) { exact += 1 }
    }
    return Counts(draft: before.count, final: after.count, retained: paired.count,
                  exact: exact, kept: kept, total: before.reduce(0) { $0 + $1.count })
}

do {
    let sections = try JSONDecoder().decode([Section].self, from: FileHandle.standardInput.readDataToEndOfFile())
    let data = try JSONEncoder().encode(sections.map(measure))
    FileHandle.standardOutput.write(data)
} catch {
    FileHandle.standardError.write(Data("请检查分栏数组、非空正文和逐行匹配。行号从 1 开始，0 表示新增，非零行号不能重复。\n".utf8))
    exit(1)
}
