import React, { createContext, useContext, useEffect, useState } from 'react'
import { authAPI } from '../services/api'

const AuthContext = createContext(null)

function normalizeUser(u) {
  if (!u) return null
  return {
    ...u,
    role: String(u.role || '').trim().toLowerCase(),
  }
}

function saveSession(token, userObj) {
  const normalized = normalizeUser(userObj)
  sessionStorage.setItem('briefready_token', token)
  sessionStorage.setItem('briefready_user', JSON.stringify(normalized))
  localStorage.setItem('briefready_token', token)
  localStorage.setItem('briefready_user', JSON.stringify(normalized))
  return normalized
}

function clearSession() {
  sessionStorage.removeItem('briefready_token')
  sessionStorage.removeItem('briefready_user')
  localStorage.removeItem('briefready_token')
  localStorage.removeItem('briefready_user')
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      // Prefer tab-isolated sessionStorage; hydrate from localStorage if this is a brand-new tab
      let saved = sessionStorage.getItem('briefready_user')
      const tabToken = sessionStorage.getItem('briefready_token')
      if (!saved || !tabToken) {
        const lsToken = localStorage.getItem('briefready_token')
        const lsUser = localStorage.getItem('briefready_user')
        if (lsToken && lsUser) {
          sessionStorage.setItem('briefready_token', lsToken)
          sessionStorage.setItem('briefready_user', lsUser)
          saved = lsUser
        }
      }
      return saved ? normalizeUser(JSON.parse(saved)) : null
    } catch {
      return null
    }
  })
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const token = sessionStorage.getItem('briefready_token') || localStorage.getItem('briefready_token')
    if (!token) {
      setLoading(false)
      return
    }
    if (!sessionStorage.getItem('briefready_token')) {
      sessionStorage.setItem('briefready_token', token)
    }
    authAPI
      .me()
      .then((u) => {
        const normalized = normalizeUser(u)
        setUser(normalized)
        sessionStorage.setItem('briefready_user', JSON.stringify(normalized))
      })
      .catch(() => {
        clearSession()
        setUser(null)
      })
      .finally(() => setLoading(false))
  }, [])

  const login = async (email, password) => {
    const res = await authAPI.login({ email, password })
    const normalized = saveSession(res.access_token, res.user)
    setUser(normalized)
    return normalized
  }

  const demoLogin = async (role) => {
    const normalizedRole = String(role || '').trim().toLowerCase()
    const res = await authAPI.demoLogin(normalizedRole)
    const normalized = saveSession(res.access_token, res.user)
    setUser(normalized)
    return normalized
  }

  const register = async (payload) => {
    const res = await authAPI.register({
      ...payload,
      role: String(payload.role || '').trim().toLowerCase(),
    })
    const normalized = saveSession(res.access_token, res.user)
    setUser(normalized)
    return normalized
  }

  const refreshUser = async () => {
    const u = await authAPI.me()
    const normalized = normalizeUser(u)
    setUser(normalized)
    sessionStorage.setItem('briefready_user', JSON.stringify(normalized))
    localStorage.setItem('briefready_user', JSON.stringify(normalized))
    return normalized
  }

  const logout = () => {
    clearSession()
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, demoLogin, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
