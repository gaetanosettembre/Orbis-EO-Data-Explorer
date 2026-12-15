import type { Block, Inline } from '../lib/markdown'

function Inlines({ items }: { items: Inline[] }) {
  return (
    <>
      {items.map((i, k) => {
        switch (i.t) {
          case 'strong':
            return <strong key={k}>{i.v}</strong>
          case 'em':
            return <em key={k}>{i.v}</em>
          case 'code':
            return <code key={k}>{i.v}</code>
          case 'link':
            return (
              <a key={k} href={i.href} target="_blank" rel="noopener noreferrer">
                {i.v}
              </a>
            )
          default:
            return <span key={k}>{i.v}</span>
        }
      })}
    </>
  )
}

/** Renders parsed Markdown blocks; headings start at `baseLevel` to fit the page outline. */
export function Markdown({ blocks, baseLevel = 3 }: { blocks: Block[]; baseLevel?: number }) {
  return (
    <div className="md">
      {blocks.map((b, k) => {
        if (b.type === 'heading') {
          const level = Math.min(6, baseLevel + b.level - 1)
          const Tag = `h${String(level)}` as 'h3'
          return (
            <Tag key={k}>
              <Inlines items={b.text} />
            </Tag>
          )
        }
        if (b.type === 'list') {
          return (
            <ul key={k}>
              {b.items.map((item, j) => (
                <li key={j}>
                  <Inlines items={item} />
                </li>
              ))}
            </ul>
          )
        }
        return (
          <p key={k}>
            <Inlines items={b.text} />
          </p>
        )
      })}
    </div>
  )
}
