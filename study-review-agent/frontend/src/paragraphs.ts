type Paragraph = {
  line: number
  text: string
}

// 与后端 split_note_contents 一样，空白行分段，原文行号从 1 开始。
export function splitParagraphs(text: string): Paragraph[] {
  const paragraphs: Paragraph[] = []
  const lines = text.replace(/\r\n?/g, "\n").split("\n")
  let current: Paragraph | undefined

  for (const [index, line] of lines.entries()) {
    if (!line.trim()) {
      current = undefined
    } else if (current) {
      current.text += "\n" + line
    } else {
      current = { line: index + 1, text: line }
      paragraphs.push(current)
    }
  }
  return paragraphs
}
