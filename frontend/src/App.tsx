import { useEffect, useState } from 'react'

import { APP_NAME, APP_TAGLINE } from './branding'
import { ExplorePage } from './explore/ExplorePage'
import { api } from './lib/api'
import { plural } from './lib/format'
import { href, type Page, useRoute } from './lib/router'
import type { Health, ScanStatus } from './lib/types'
import { useScanStatus } from './lib/useScanStatus'
import { DuplicatesPage } from './pages/DuplicatesPage'
import { ErrorsPage } from './pages/ErrorsPage'
import { InfoPage } from './pages/InfoPage'
import { SourcesPage } from './pages/SourcesPage'
import { latestRelease, type LatestRelease, updateState } from './lib/updates'

const NAV: [Page, string][] = [
  ['explore', 'Explore'],
  ['sources', 'Sources'],
  ['duplicates', 'Duplicates'],
  ['errors', 'Errors'],
  ['info', 'Info'],
]

function ScanIndicator({ status }: { status: ScanStatus | null }) {
  const cur = status?.current
  if (!status?.running) return null
  return (
    <a className="scan-indicator" href={href('sources')} aria-live="polite">
      <span className="pulse" aria-hidden="true" />
      {cur
        ? `Scanning ${cur.source_name}: ${plural(cur.indexed, 'file')} indexed`
        : 'Starting scan…'}
      {status.queued_source_ids.length > 0 && `, ${String(status.queued_source_ids.length)} queued`}
    </a>
  )
}

export default function App() {
  const route = useRoute()
  const { status, dataVersion, poke } = useScanStatus()
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    api
      .health()
      .then((h) => {
        setHealth(h)
        setOffline(false)
      })
      .catch(() => {
        setOffline(true)
      })
  }, [dataVersion])

  // Newer release? Asked at most once a day (cached), only when the settings allow it.
  const [latest, setLatest] = useState<LatestRelease | null | undefined>(undefined)
  const checkUpdates = health?.update_check
  useEffect(() => {
    if (!checkUpdates) return
    void latestRelease(localStorage).then(setLatest)
  }, [checkUpdates])
  const update = updateState(health?.update_check, health?.version, latest)

  useEffect(() => {
    const label = NAV.find(([p]) => p === route.page)?.[1] ?? ''
    document.title = route.page === 'explore' ? `${APP_NAME} · ${APP_TAGLINE}` : `${label} · ${APP_NAME}`
  }, [route.page])

  const sceneParam = route.params.get('scene')
  const sceneId = sceneParam && /^\d+$/.test(sceneParam) ? Number(sceneParam) : null

  return (
    <div className="app">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="topbar">
        <a className="wordmark" href={href('explore')} aria-label={`${APP_NAME} home`}>
          {APP_NAME}
        </a>
        <nav aria-label="Main">
          {NAV.map(([page, label]) => (
            <a key={page} href={href(page)} aria-current={route.page === page ? 'page' : undefined}>
              {label}
              {page === 'info' && update.kind === 'available' && (
                <span className="nav-badge" title={`Orbis ${update.release.version} is available`}>
                  Update
                </span>
              )}
            </a>
          ))}
        </nav>
        <ScanIndicator status={status} />
        {offline && <span className="status warn">Server not responding</span>}
      </header>
      <div id="content" className="content">
        {route.page === 'explore' && (
          <ExplorePage
            sceneParam={sceneId}
            dataVersion={dataVersion}
            canReveal={health?.client_is_local ?? false}
          />
        )}
        {route.page === 'sources' && (
          <SourcesPage
            scan={status}
            dataVersion={dataVersion}
            onScanRequested={poke}
            watchInterval={health?.watch_interval_minutes ?? null}
          />
        )}
        {route.page === 'duplicates' && (
          <DuplicatesPage dataVersion={dataVersion} canDelete={health?.client_is_local ?? false} />
        )}
        {route.page === 'errors' && <ErrorsPage dataVersion={dataVersion} />}
        {route.page === 'info' && <InfoPage dataVersion={dataVersion} update={update} />}
      </div>
    </div>
  )
}
