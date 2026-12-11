import { useCallback, useEffect, useRef, useState } from 'react'

import { api } from './api'
import type { ScanStatus } from './types'

/**
 * Polls scan status: every second while a scan runs, every 10 s otherwise.
 * `dataVersion` increases whenever a scan finishes, so pages know to refetch.
 */
export function useScanStatus() {
  const [status, setStatus] = useState<ScanStatus | null>(null)
  const [dataVersion, setDataVersion] = useState(0)
  const [kick, setKick] = useState(0)
  const wasRunning = useRef(false)

  useEffect(() => {
    let timer = 0
    let stopped = false
    const tick = () => {
      api
        .scanStatus()
        .then((s) => {
          if (stopped) return
          setStatus(s)
          if (wasRunning.current && !s.running) setDataVersion((v) => v + 1)
          wasRunning.current = s.running
          timer = window.setTimeout(tick, s.running ? 1000 : 10000)
        })
        .catch(() => {
          if (!stopped) timer = window.setTimeout(tick, 5000)
        })
    }
    tick()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [kick])

  // Call after starting a scan, to switch to fast polling at once.
  const poke = useCallback(() => {
    setKick((k) => k + 1)
  }, [])

  return { status, dataVersion, poke }
}
