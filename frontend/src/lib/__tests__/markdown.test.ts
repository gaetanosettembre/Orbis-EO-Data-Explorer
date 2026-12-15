import { describe, expect, it } from 'vitest'

import { changelogSections, parseInline, parseMarkdown } from '../markdown'

describe('parseInline', () => {
  it('reads bold, italic, code and links', () => {
    expect(parseInline('Use **uv** and `start.bat`, *then* see [docs](https://example.org/x).')).toEqual([
      { t: 'text', v: 'Use ' },
      { t: 'strong', v: 'uv' },
      { t: 'text', v: ' and ' },
      { t: 'code', v: 'start.bat' },
      { t: 'text', v: ', ' },
      { t: 'em', v: 'then' },
      { t: 'text', v: ' see ' },
      { t: 'link', v: 'docs', href: 'https://example.org/x' },
      { t: 'text', v: '.' },
    ])
  })
  it('never makes links out of other schemes or relative paths', () => {
    expect(parseInline('[x](javascript:alert(1))')).not.toContainEqual(
      expect.objectContaining({ t: 'link' }),
    )
    expect(parseInline('[the licence](LICENSE)')).toEqual([{ t: 'text', v: 'the licence' }])
  })
  it('keeps HTML as plain text', () => {
    expect(parseInline('<img src=x onerror=alert(1)>')).toEqual([
      { t: 'text', v: '<img src=x onerror=alert(1)>' },
    ])
  })
})

describe('parseMarkdown', () => {
  const source = `# Changelog

## 0.2.0

First downloadable release.

- **Easier to start.** Download the zip
  and double-click it.
- EnMAP.

## 0.1.0

First version.
`
  it('builds headings, paragraphs and lists with wrapped items', () => {
    const blocks = parseMarkdown(source)
    expect(blocks.map((b) => b.type)).toEqual([
      'heading',
      'heading',
      'paragraph',
      'list',
      'heading',
      'paragraph',
    ])
    const list = blocks[3]
    expect(list.type === 'list' && list.items[0]).toEqual([
      { t: 'strong', v: 'Easier to start.' },
      { t: 'text', v: ' Download the zip and double-click it.' },
    ])
  })
  it('splits a changelog into versions', () => {
    const sections = changelogSections(parseMarkdown(source))
    expect(sections.map((s) => s.title)).toEqual(['0.2.0', '0.1.0'])
    expect(sections[0].body).toHaveLength(2)
  })
})
