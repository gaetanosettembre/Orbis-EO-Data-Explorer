// A deliberately small Markdown subset for the Info page (CHANGELOG.md, CONTRIBUTORS.md):
// headings, paragraphs, bullet lists (with wrapped lines), **bold**, *italic*, `code` and
// http(s) links. It produces data, never HTML strings, so nothing is injected into the page.

export type Inline =
  | { t: 'text' | 'strong' | 'em' | 'code'; v: string }
  | { t: 'link'; v: string; href: string }

export type Block =
  | { type: 'heading'; level: number; text: Inline[] }
  | { type: 'paragraph'; text: Inline[] }
  | { type: 'list'; items: Inline[][] }

const INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\)|\*[^*\s][^*]*\*)/

export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  for (const part of text.split(INLINE)) {
    if (!part) continue
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      out.push({ t: 'strong', v: part.slice(2, -2) })
    } else if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      out.push({ t: 'code', v: part.slice(1, -1) })
    } else if (part.startsWith('[')) {
      const m = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(part)
      if (m && /^https?:\/\//.test(m[2])) out.push({ t: 'link', v: m[1], href: m[2] })
      else out.push({ t: 'text', v: m ? m[1] : part }) // relative links: keep the words
    } else if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      out.push({ t: 'em', v: part.slice(1, -1) })
    } else {
      out.push({ t: 'text', v: part })
    }
  }
  return out
}

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = []
  let para: string[] = []
  let items: string[] | null = null
  const flush = () => {
    if (para.length) blocks.push({ type: 'paragraph', text: parseInline(para.join(' ')) })
    if (items) blocks.push({ type: 'list', items: items.map(parseInline) })
    para = []
    items = null
  }
  for (const raw of source.replace(/\r\n?/g, '\n').split('\n')) {
    const line = raw.trimEnd()
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line)
    if (!line.trim()) {
      flush()
    } else if (heading) {
      flush()
      blocks.push({ type: 'heading', level: heading[1].length, text: parseInline(heading[2]) })
    } else if (bullet) {
      if (para.length) flush()
      items ??= []
      items.push(bullet[1])
    } else if (items && /^\s+/.test(line)) {
      items[items.length - 1] += ` ${line.trim()}` // wrapped bullet
    } else {
      if (items) flush()
      para.push(line.trim())
    }
  }
  flush()
  return blocks
}

/** Split a changelog into its "## version" sections (title, body), newest first as written. */
export function changelogSections(blocks: Block[]): { title: string; body: Block[] }[] {
  const out: { title: string; body: Block[] }[] = []
  for (const b of blocks) {
    if (b.type === 'heading' && b.level === 2) {
      out.push({ title: b.text.map((i) => i.v).join(''), body: [] })
    } else if (out.length && !(b.type === 'heading' && b.level === 1)) {
      out[out.length - 1].body.push(b)
    }
  }
  return out
}
