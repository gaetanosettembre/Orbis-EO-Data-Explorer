import { useEffect, useState } from 'react'

export type Page = 'explore' | 'sources' | 'duplicates' | 'errors' | 'info'

export interface Route {
  page: Page
  params: URLSearchParams
}

const PAGES: Page[] = ['explore', 'sources', 'duplicates', 'errors', 'info']

function parse(hash: string): Route {
  const [path = '', query = ''] = hash.replace(/^#\/?/, '').split('?')
  const page = PAGES.includes(path as Page) ? (path as Page) : 'explore'
  return { page, params: new URLSearchParams(query) }
}

export function href(page: Page, params?: Record<string, string>): string {
  const q = params ? `?${new URLSearchParams(params).toString()}` : ''
  return `#/${page}${q}`
}

export function navigate(page: Page, params?: Record<string, string>, replace = false): void {
  const next = href(page, params)
  if (replace) window.history.replaceState(null, '', next)
  else window.history.pushState(null, '', next)
  window.dispatchEvent(new HashChangeEvent('hashchange'))
}

/** Minimal hash router: #/page?key=value. */
export function useRoute(): Route {
  const [route, setRoute] = useState(() => parse(window.location.hash))
  useEffect(() => {
    const onChange = () => {
      setRoute(parse(window.location.hash))
    }
    window.addEventListener('hashchange', onChange)
    window.addEventListener('popstate', onChange)
    return () => {
      window.removeEventListener('hashchange', onChange)
      window.removeEventListener('popstate', onChange)
    }
  }, [])
  return route
}
