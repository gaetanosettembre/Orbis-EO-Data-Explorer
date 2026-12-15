import { useState } from 'react'

import { api } from '../lib/api'
import { defaultSelection, whyNotDelete, whyNotKeep } from '../lib/duplicates'
import { containerLabel, formatBytes, plural } from '../lib/format'
import { href } from '../lib/router'
import type { DeletePlan, DeleteResult, DuplicateGroup } from '../lib/types'
import { Breakable } from './Breakable'
import { CopyButton } from './CopyButton'
import { DeleteDialog } from './DeleteDialog'

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

/** One product stored more than once: pick the copy to keep, then delete the others. */
export function DuplicateCard({
  group,
  canDelete,
  onDeleted,
}: {
  group: DuplicateGroup
  canDelete: boolean
  onDeleted: (summary: string) => void
}) {
  const [keep, setKeep] = useState<number | null>(null)
  const [selected, setSelected] = useState<number[]>([])
  const [plan, setPlan] = useState<DeletePlan | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ text: string; warn: boolean } | null>(null)

  const anyAllowed = group.locations.some((l) => l.allow_delete)
  const offerDelete = canDelete && anyAllowed
  const chosen = group.locations
    .filter((l) => selected.includes(l.id) && whyNotDelete(l, keep) === null)
    .map((l) => l.id)

  const review = () => {
    if (keep === null) return
    setBusy(true)
    setMessage(null)
    api
      .planDeletion(keep, chosen)
      .then(setPlan)
      .catch((e: unknown) => {
        setMessage({ text: errorText(e), warn: true })
      })
      .finally(() => {
        setBusy(false)
      })
  }

  const confirm = (confirmPermanent: boolean) => {
    if (keep === null) return
    setBusy(true)
    api
      .deleteCopies(keep, chosen, confirmPermanent)
      .then((r: DeleteResult) => {
        setPlan(null)
        const failed = r.results.filter((x) => x.error)
        const done = r.deleted
          ? `Deleted ${plural(r.deleted, 'copy', 'copies')} of ${r.product_id}, ${formatBytes(r.bytes)} freed.`
          : ''
        if (failed.length) {
          setMessage({ text: `${done} ${failed.map((f) => f.error).join(' ')}`.trim(), warn: true })
        }
        if (r.deleted) onDeleted(done)
      })
      .catch((e: unknown) => {
        setPlan(null)
        setMessage({ text: errorText(e), warn: true })
      })
      .finally(() => {
        setBusy(false)
      })
  }

  return (
    <li className="card dup">
      <div className="dup-head">
        <code>{group.product_id}</code>
        {group.mixed_containers && <span className="tag dup">zipped + unzipped</span>}
        <a className="btn small" href={href('explore', { scene: String(group.scene_id) })}>
          Show on map
        </a>
      </div>
      <ul className="dup-locs">
        {group.locations.map((l) => {
          const noKeep = whyNotKeep(l)
          const noDelete = keep === null ? null : whyNotDelete(l, keep)
          return (
            <li key={l.id} className={keep === l.id ? 'kept' : selected.includes(l.id) && !noDelete ? 'doomed' : ''}>
              {offerDelete && (
                <span className="dup-choice">
                  <label className="check" title={noKeep ?? undefined}>
                    <input
                      type="radio"
                      name={`keep-${String(group.scene_id)}`}
                      checked={keep === l.id}
                      disabled={noKeep !== null || busy}
                      onChange={() => {
                        setKeep(l.id)
                        setSelected(defaultSelection(group.locations, l.id))
                        setMessage(null)
                      }}
                    />
                    Keep
                  </label>
                  {keep !== null && keep !== l.id && (
                    <label className="check" title={noDelete ?? undefined}>
                      <input
                        type="checkbox"
                        checked={noDelete === null && selected.includes(l.id)}
                        disabled={noDelete !== null || busy}
                        onChange={(e) => {
                          setSelected((s) => (e.target.checked ? [...s, l.id] : s.filter((x) => x !== l.id)))
                        }}
                      />
                      Delete
                    </label>
                  )}
                </span>
              )}
              <span className="loc-source">{l.source}</span>
              <span className="tag">{containerLabel(l.container)}</span>
              <span className="loc-size">{formatBytes(l.size)}</span>
              <span className="path">
                <Breakable text={l.path} />
              </span>
              {!l.reachable && <span className="tag warn">Not reachable</span>}
              <CopyButton text={l.path} label="Copy path" className="btn small" />
              {offerDelete && keep !== null && keep !== l.id && noDelete && (
                <span className="dup-why">{noDelete}</span>
              )}
            </li>
          )
        })}
      </ul>
      {offerDelete && (
        <div className="dup-actions">
          {keep === null ? (
            <span className="hint">Choose the copy to keep to delete the others.</span>
          ) : (
            <button
              type="button"
              className="btn danger-outline"
              disabled={busy || chosen.length === 0}
              onClick={review}
            >
              Delete {plural(chosen.length, 'copy', 'copies')}…
            </button>
          )}
        </div>
      )}
      {message && (
        <p className={message.warn ? 'status warn dup-msg' : 'status ok dup-msg'} role="status">
          {message.text}
        </p>
      )}
      {plan && (
        <DeleteDialog
          plan={plan}
          busy={busy}
          onConfirm={confirm}
          onCancel={() => {
            setPlan(null)
          }}
        />
      )}
    </li>
  )
}
