import { useEffect, useRef, useState } from 'react'

import { formatBytes, plural } from '../lib/format'
import type { DeletePlan } from '../lib/types'
import { Breakable } from './Breakable'

/** Confirmation for deleting copies: says exactly what goes where, before anything happens. */
export function DeleteDialog({
  plan,
  busy,
  onConfirm,
  onCancel,
}: {
  plan: DeletePlan
  busy: boolean
  onConfirm: (confirmPermanent: boolean) => void
  onCancel: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [understood, setUnderstood] = useState(false)
  const permanent = plan.items.filter((i) => i.method === 'permanent').length
  const toTrash = plan.items.length - permanent

  useEffect(() => {
    const d = ref.current
    if (d && !d.open) d.showModal()
  }, [])

  const action =
    permanent === 0
      ? `Move ${plural(toTrash, 'file')} to the Trash`
      : toTrash === 0
        ? `Delete ${plural(permanent, 'file')} permanently`
        : `Delete ${plural(plan.items.length, 'file')}`

  return (
    <dialog
      ref={ref}
      className="delete-dialog"
      aria-labelledby="delete-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) onCancel()
      }}
    >
      <h2 id="delete-title">Delete {plural(plan.items.length, 'copy', 'copies')}?</h2>
      <p className="dd-product">
        <code>{plan.product_id}</code>
      </p>
      <p>
        Orbis keeps
        <span className="path keep">
          <Breakable text={plan.kept_path} />
        </span>
        and deletes:
      </p>
      <ul className="dd-items">
        {plan.items.map((i) => (
          <li key={i.location_id} className={i.method}>
            <span className="path">
              <Breakable text={i.path} />
            </span>
            <span className="dd-how">
              {i.source}, {formatBytes(i.size)}:{' '}
              {i.method === 'trash' ? (
                'moves to the Trash, where you can restore it'
              ) : (
                <strong>deleted permanently (network share, no Trash)</strong>
              )}
            </span>
            {i.recycle_folder && (
              <span className="dd-hint">
                This share has a recycle bin folder (
                <Breakable text={i.recycle_folder} />
                ). If the NAS keeps files deleted over the network there, it can be restored from
                that folder.
              </span>
            )}
          </li>
        ))}
      </ul>
      <p className="dd-total">Frees {formatBytes(plan.bytes)}.</p>
      {plan.needs_permanent_confirmation && (
        <label className="check dd-confirm">
          <input
            type="checkbox"
            checked={understood}
            onChange={(e) => {
              setUnderstood(e.target.checked)
            }}
          />
          I understand that {plural(permanent, 'file')} will be deleted permanently and cannot be
          restored by Orbis.
        </label>
      )}
      <div className="dd-actions">
        <button type="button" className="btn" disabled={busy} onClick={onCancel} autoFocus>
          Cancel
        </button>
        <button
          type="button"
          className="btn danger-solid"
          disabled={busy || (plan.needs_permanent_confirmation && !understood)}
          onClick={() => {
            onConfirm(understood)
          }}
        >
          {busy ? 'Deleting…' : action}
        </button>
      </div>
    </dialog>
  )
}
