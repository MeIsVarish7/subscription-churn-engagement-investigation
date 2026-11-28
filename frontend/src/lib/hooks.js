import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api } from './api'

export const AuthContext = createContext({ user: null, ready: false, refresh: () => {}, setUser: () => {} })
export const useAuth = () => useContext(AuthContext)

export const DashContext = createContext(null)
export const useDash = () => useContext(DashContext)

/** Fetch with loading/error state, cancellation and manual reload. */
export function useFetch(url, deps = []) {
  const [state, setState] = useState({ data: null, loading: !!url, error: null })
  const seq = useRef(0)
  const load = useCallback(() => {
    if (!url) return
    const id = ++seq.current
    const ctrl = new AbortController()
    setState((s) => ({ ...s, loading: true, error: null }))
    api.get(url, ctrl.signal)
      .then((data) => id === seq.current && setState({ data, loading: false, error: null }))
      .catch((e) => { if (e.name !== 'AbortError' && id === seq.current) setState({ data: null, loading: false, error: e }) })
    return () => ctrl.abort()
  }, [url])
  useEffect(() => load(), [load, ...deps]) // eslint-disable-line react-hooks/exhaustive-deps
  return { ...state, reload: load }
}
