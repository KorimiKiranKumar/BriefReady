import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bell, CheckCircle2, Info, X } from 'lucide-react'
import { useAuth } from './AuthContext'
import { resolveApiBaseUrl } from '../services/api'

const WebSocketContext = createContext(null)

export function buildWsUrl(
  token,
  rawApiUrl = import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL,
  rawWsUrl = import.meta.env.VITE_WS_URL,
  isDev = import.meta.env.DEV
) {
  const cleanWsOverride = String(rawWsUrl || '')
    .trim()
    .replace(/\/+$/, '')
    .replace(/\/api\/ws$/i, '')
    .replace(/\/api$/i, '')

  let base = ''
  if (cleanWsOverride) {
    if (/^wss?:\/\//i.test(cleanWsOverride)) {
      base = cleanWsOverride
    } else if (/^https?:\/\//i.test(cleanWsOverride)) {
      base = cleanWsOverride.replace(/^http:/i, 'ws:').replace(/^https:/i, 'wss:')
    } else {
      const wsProto =
        typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'wss://' : 'ws://'
      base = `${wsProto}${cleanWsOverride}`
    }
  } else {
    const apiBase = resolveApiBaseUrl(rawApiUrl, isDev)
    if (apiBase) {
      base = apiBase.replace(/^http:/i, 'ws:').replace(/^https:/i, 'wss:')
    } else if (isDev && typeof window !== 'undefined') {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      base = `${proto}//${window.location.host}`
    } else {
      return null
    }
  }

  if (typeof window !== 'undefined' && window.location.protocol === 'https:') {
    base = base.replace(/^ws:\/\//i, 'wss://')
  }
  return `${base}/api/ws?token=${encodeURIComponent(token)}`
}

export function WebSocketProvider({ children }) {
  const { user, loading: authLoading } = useAuth()
  const navigate = useNavigate()

  const [wsStatus, setWsStatus] = useState('disconnected') // connecting | connected | reconnecting | disconnected
  const [lastEvent, setLastEvent] = useState(null)
  const [toasts, setToasts] = useState([])

  const wsRef = useRef(null)
  const reconnectTimerRef = useRef(null)
  const handshakeTimerRef = useRef(null)
  const heartbeatTimerRef = useRef(null)
  const attemptRef = useRef(0)
  const unmountedRef = useRef(false)
  const listenersRef = useRef(new Set())
  const subscribedProjectsRef = useRef(new Set())

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const pushToast = useCallback((evt) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
    setToasts((prev) => [{ id, ...evt }, ...prev].slice(0, 4))
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 6000)
  }, [])

  const clearTimers = () => {
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = null
    }
    if (handshakeTimerRef.current) {
      clearTimeout(handshakeTimerRef.current)
      handshakeTimerRef.current = null
    }
    if (heartbeatTimerRef.current) {
      clearInterval(heartbeatTimerRef.current)
      heartbeatTimerRef.current = null
    }
  }

  const sendFrame = useCallback((obj) => {
    const ws = wsRef.current
    if (ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify(obj))
      } catch {
        // Ignore transient send errors
      }
    }
  }, [])

  const subscribeProject = useCallback(
    (projectId) => {
      if (!projectId) return
      subscribedProjectsRef.current.add(projectId)
      sendFrame({ type: 'subscribe_project', project_id: projectId })
    },
    [sendFrame]
  )

  const unsubscribeProject = useCallback(
    (projectId) => {
      if (!projectId) return
      subscribedProjectsRef.current.delete(projectId)
      sendFrame({ type: 'unsubscribe_project', project_id: projectId })
    },
    [sendFrame]
  )

  const subscribe = useCallback((handler) => {
    listenersRef.current.add(handler)
    return () => {
      listenersRef.current.delete(handler)
    }
  }, [])

  useEffect(() => {
    unmountedRef.current = false
    if (authLoading) return undefined

    const token = sessionStorage.getItem('briefready_token') || localStorage.getItem('briefready_token')

    if (!user || !token) {
      clearTimers()
      if (wsRef.current) {
        wsRef.current.onclose = null
        wsRef.current.close()
        wsRef.current = null
      }
      setWsStatus('disconnected')
      return undefined
    }

    const wsUrl = buildWsUrl(token)
    if (!wsUrl) {
      clearTimers()
      setWsStatus('disconnected')
      return undefined
    }

    const MAX_RECONNECT_ATTEMPTS = 8

    const connect = () => {
      if (unmountedRef.current) return
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
      if (typeof navigator !== 'undefined' && navigator.onLine === false) {
        setWsStatus('disconnected')
        return
      }
      if (
        wsRef.current &&
        (wsRef.current.readyState === WebSocket.OPEN || wsRef.current.readyState === WebSocket.CONNECTING)
      ) {
        return
      }

      setWsStatus(attemptRef.current > 0 ? 'reconnecting' : 'connecting')
      const activeToken =
        sessionStorage.getItem('briefready_token') || localStorage.getItem('briefready_token') || token
      const targetUrl = buildWsUrl(activeToken)
      if (!targetUrl) {
        setWsStatus('disconnected')
        return
      }

      const ws = new WebSocket(targetUrl)
      wsRef.current = ws

      // Abort hung CONNECTING handshakes cleanly (e.g., Render proxy stall during sleep/boot)
      if (handshakeTimerRef.current) clearTimeout(handshakeTimerRef.current)
      handshakeTimerRef.current = setTimeout(() => {
        if (wsRef.current === ws && ws.readyState === WebSocket.CONNECTING) {
          try {
            ws.close()
          } catch {
            // Ignore close errors
          }
        }
      }, 15000)

      ws.onopen = () => {
        if (handshakeTimerRef.current) {
          clearTimeout(handshakeTimerRef.current)
          handshakeTimerRef.current = null
        }
        if (unmountedRef.current) {
          ws.close()
          return
        }
        attemptRef.current = 0
        setWsStatus('connected')

        // Re-subscribe any active project rooms after reconnect
        subscribedProjectsRef.current.forEach((pid) => {
          sendFrame({ type: 'subscribe_project', project_id: pid })
        })

        clearInterval(heartbeatTimerRef.current)
        heartbeatTimerRef.current = setInterval(() => {
          sendFrame({ type: 'ping' })
        }, 25000)
      }

      ws.onmessage = (msgEvent) => {
        try {
          const payload = JSON.parse(msgEvent.data)
          if (payload?.type === 'briefready_event') {
            setLastEvent(payload)
            listenersRef.current.forEach((fn) => {
              try {
                fn(payload)
              } catch {
                // Keep other subscribers running
              }
            })
            if (payload.title && payload.actor_id !== user.id) {
              pushToast(payload)
            }
          }
        } catch {
          // Ignore malformed frame
        }
      }

      ws.onerror = () => {
        // Error leads into onclose which schedules reconnect
      }

      ws.onclose = (closeEvt) => {
        clearTimers()
        if (wsRef.current === ws) {
          wsRef.current = null
        }
        if (unmountedRef.current) return
        if (closeEvt?.code === 1008) {
          setWsStatus('disconnected')
          return
        }
        if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
          setWsStatus('disconnected')
          return
        }
        if (attemptRef.current >= MAX_RECONNECT_ATTEMPTS) {
          setWsStatus('disconnected')
          return
        }
        setWsStatus('reconnecting')
        const baseDelay = Math.min(45000, 1500 * Math.pow(2, attemptRef.current))
        const jitter = Math.floor(Math.random() * 600)
        attemptRef.current += 1
        reconnectTimerRef.current = setTimeout(connect, baseDelay + jitter)
      }
    }

    const triggerImmediateReconnect = (recycleConnecting = false) => {
      if (unmountedRef.current) return
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
      const cur = wsRef.current
      if (recycleConnecting && cur && cur.readyState === WebSocket.CONNECTING) {
        try {
          cur.onclose = null
          cur.close()
        } catch {
          // Ignore close errors
        }
        wsRef.current = null
      }
      const nextCur = wsRef.current
      if (!nextCur || nextCur.readyState === WebSocket.CLOSED) {
        if (reconnectTimerRef.current) {
          clearTimeout(reconnectTimerRef.current)
          reconnectTimerRef.current = null
        }
        attemptRef.current = 0
        connect()
      }
    }

    // Retry immediately once REST wakes a sleeping Render/Railway instance
    const handleApiReady = (e) => {
      if (e?.detail?.status !== 'ready') return
      triggerImmediateReconnect(true)
    }

    const handleVisibilityOrOnline = () => {
      if (typeof document === 'undefined' || document.visibilityState === 'visible') {
        triggerImmediateReconnect(false)
      }
    }

    window.addEventListener('briefready:api-status', handleApiReady)
    window.addEventListener('online', triggerImmediateReconnect)
    document.addEventListener('visibilitychange', handleVisibilityOrOnline)
    connect()

    return () => {
      window.removeEventListener('briefready:api-status', handleApiReady)
      window.removeEventListener('online', triggerImmediateReconnect)
      document.removeEventListener('visibilitychange', handleVisibilityOrOnline)
      unmountedRef.current = true
      clearTimers()
      if (wsRef.current) {
        wsRef.current.onclose = null
        wsRef.current.close()
        wsRef.current = null
      }
    }
  }, [user, authLoading, sendFrame, pushToast])

  return (
    <WebSocketContext.Provider
      value={{
        wsStatus,
        lastEvent,
        subscribe,
        subscribeProject,
        unsubscribeProject,
        toasts,
        pushToast,
        dismissToast,
      }}
    >
      {children}

      {/* Live Toast Notification Stack */}
      {toasts.length > 0 && (
        <div
          aria-live="polite"
          className="fixed bottom-4 right-4 z-50 flex w-80 sm:w-96 flex-col gap-2.5 pointer-events-none"
        >
          {toasts.map((t) => {
            const isPositive =
              t.event?.includes('approved') || t.event?.includes('accepted') || t.event?.includes('answered')
            return (
              <div
                key={t.id}
                className="pointer-events-auto rounded-2xl border border-slate-200 bg-white p-3.5 shadow-elevated flex items-start gap-3 animate-fade-in"
              >
                <div
                  className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
                    isPositive ? 'bg-emerald-50 text-emerald-600' : 'bg-electric-50 text-electric-600'
                  }`}
                >
                  {isPositive ? (
                    <CheckCircle2 className="h-4 w-4" />
                  ) : t.event ? (
                    <Bell className="h-4 w-4" />
                  ) : (
                    <Info className="h-4 w-4" />
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => {
                    dismissToast(t.id)
                    if (t.link) navigate(t.link)
                  }}
                  className="flex-1 text-left"
                >
                  <div className="text-xs font-bold text-slate-900">{t.title}</div>
                  {t.message && <p className="mt-0.5 text-xs text-slate-600 line-clamp-2">{t.message}</p>}
                  <span className="mt-1 inline-block text-[10px] font-semibold text-electric-600">
                    Live Update · Click to open
                  </span>
                </button>
                <button
                  type="button"
                  aria-label="Dismiss notification"
                  onClick={() => dismissToast(t.id)}
                  className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )
          })}
        </div>
      )}
    </WebSocketContext.Provider>
  )
}

export function useWebSocket() {
  return useContext(WebSocketContext)
}
