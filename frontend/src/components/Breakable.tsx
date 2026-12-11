import { Fragment } from 'react'

/** Long paths and product IDs: allow line breaks after separators, not mid-token. */
export function Breakable({ text }: { text: string }) {
  const parts = text.split(/(?<=[_/\\])/)
  return (
    <>
      {parts.map((p, i) => (
        <Fragment key={i}>
          {p}
          {i < parts.length - 1 && <wbr />}
        </Fragment>
      ))}
    </>
  )
}
