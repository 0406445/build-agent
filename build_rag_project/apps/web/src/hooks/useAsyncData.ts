import { useCallback, useEffect, useRef, useState } from 'react'
import { getErrorMessage } from '@/api/client'

export interface AsyncResult<T> {
  data: T | null
  loading: boolean
  error: string | null
  /** 原始错误对象，便于判断 HTTP 状态（例如 404 未就绪）。 */
  errorObject: unknown
  reload: () => void
  setData: (updater: T | ((current: T | null) => T | null)) => void
}

/**
 * 通用异步加载：依赖变化或调用 reload 时重新请求，并自动中止上一次请求。
 */
export function useAsyncData<T>(
  load: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[],
  options?: { enabled?: boolean },
): AsyncResult<T> {
  const enabled = options?.enabled ?? true
  const [data, setDataState] = useState<T | null>(null)
  const [loading, setLoading] = useState(enabled)
  const [error, setError] = useState<string | null>(null)
  const [errorObject, setErrorObject] = useState<unknown>(null)
  const [tick, setTick] = useState(0)

  const loadRef = useRef(load)
  loadRef.current = load

  useEffect(() => {
    if (!enabled) {
      setLoading(false)
      return
    }
    const controller = new AbortController()
    let cancelled = false
    setLoading(true)
    setError(null)
    setErrorObject(null)

    loadRef
      .current(controller.signal)
      .then((result) => {
        if (!cancelled) {
          setDataState(result)
          setLoading(false)
        }
      })
      .catch((err: unknown) => {
        if (cancelled || controller.signal.aborted) return
        setError(getErrorMessage(err))
        setErrorObject(err)
        setLoading(false)
      })

    return () => {
      cancelled = true
      controller.abort()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, enabled])

  const reload = useCallback(() => {
    setTick((value) => value + 1)
  }, [])

  const setData = useCallback((updater: T | ((current: T | null) => T | null)) => {
    setDataState((current) =>
      typeof updater === 'function' ? (updater as (value: T | null) => T | null)(current) : updater,
    )
  }, [])

  return { data, loading, error, errorObject, reload, setData }
}
