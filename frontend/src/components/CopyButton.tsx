import { useState } from 'react'

import { copyText } from '../lib/clipboard'

export function CopyButton({
  text,
  label = 'Copy path',
  className = 'btn primary',
}: {
  text: string
  label?: string
  className?: string
}) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')
  return (
    <button
      type="button"
      className={className}
      onClick={() => {
        void copyText(text).then((ok) => {
          setState(ok ? 'copied' : 'failed')
          window.setTimeout(() => {
            setState('idle')
          }, 1800)
        })
      }}
    >
      <span aria-live="polite">
        {state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed: select the text' : label}
      </span>
    </button>
  )
}
