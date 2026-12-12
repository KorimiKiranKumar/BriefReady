import React from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import LoginPage from '../pages/LoginPage'
import RegisterPage from '../pages/RegisterPage'
import * as AuthContextModule from '../context/AuthContext'
import { buildWsUrl } from '../context/WebSocketContext'
import { resolveApiBaseUrl, coalescedGet, authAPI, healthAPI, default as apiClient } from '../services/api'

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    healthAPI: {
      check: vi.fn().mockResolvedValue({ database: 'connected' }),
    },
  }
})

describe('Live Sync URL Normalization & Auth Password Show/Hide', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('normalizes Render, Railway, trailing-/api, and explicit VITE_WS_URL without faking local fallback', () => {
    expect(resolveApiBaseUrl('https://briefready-e5ma.onrender.com/api/', false)).toBe(
      'https://briefready-e5ma.onrender.com'
    )
    expect(buildWsUrl('tok-1', 'https://briefready-e5ma.onrender.com/api/', '', false)).toBe(
      'wss://briefready-e5ma.onrender.com/api/ws?token=tok-1'
    )
    expect(buildWsUrl('tok-2', 'https://briefready-api.up.railway.app/', '', false)).toBe(
      'wss://briefready-api.up.railway.app/api/ws?token=tok-2'
    )
    expect(buildWsUrl('tok-3', 'https://briefready-api.up.railway.app', 'wss://custom.ws.dev/api/ws', false)).toBe(
      'wss://custom.ws.dev/api/ws?token=tok-3'
    )
  })

  it('toggles LoginPage password visibility with Eye / EyeOff button while preserving login', async () => {
    const loginMock = vi.fn().mockResolvedValue({ id: 'u1', role: 'client' })
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ login: loginMock })

    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    )

    const pwInput = screen.getByLabelText(/password/i, { selector: 'input' })
    expect(pwInput).toHaveAttribute('type', 'password')

    const toggleBtn = screen.getByRole('button', { name: /show password/i })
    expect(toggleBtn).toHaveAttribute('aria-pressed', 'false')

    await user.click(toggleBtn)
    expect(pwInput).toHaveAttribute('type', 'text')
    expect(screen.getByRole('button', { name: /hide password/i })).toHaveAttribute('aria-pressed', 'true')

    await user.click(screen.getByRole('button', { name: /hide password/i }))
    expect(pwInput).toHaveAttribute('type', 'password')

    await user.type(screen.getByLabelText(/email address/i), 'client@test.com')
    await user.type(pwInput, 'Secret123!')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    await waitFor(() => {
      expect(loginMock).toHaveBeenCalledWith('client@test.com', 'Secret123!')
    })
  })

  it('supports Password and Confirm Password Eye/EyeOff toggles and mismatch validation on RegisterPage', async () => {
    const registerMock = vi.fn().mockResolvedValue({ id: 'u2', role: 'client' })
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ register: registerMock })

    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <RegisterPage />
      </MemoryRouter>
    )

    const pwInput = screen.getByLabelText(/^password \(min 6 chars\)$/i)
    const confirmInput = screen.getByLabelText(/^confirm password$/i)
    expect(pwInput).toHaveAttribute('type', 'password')
    expect(confirmInput).toHaveAttribute('type', 'password')

    await user.click(screen.getByRole('button', { name: /^show password$/i }))
    await user.click(screen.getByRole('button', { name: /^show confirm password$/i }))
    expect(pwInput).toHaveAttribute('type', 'text')
    expect(confirmInput).toHaveAttribute('type', 'text')

    await user.type(screen.getByPlaceholderText(/alex rivera/i), 'Rohan Tester')
    await user.type(screen.getByPlaceholderText(/alex@company\.com/i), 'rohan@test.com')
    await user.type(pwInput, 'Pass123!')
    await user.type(confirmInput, 'Different123!')
    await user.click(screen.getByRole('button', { name: /register as client/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/passwords do not match/i)
    expect(registerMock).not.toHaveBeenCalled()

    await user.clear(confirmInput)
    await user.type(confirmInput, 'Pass123!')
    await user.click(screen.getByRole('button', { name: /register as client/i }))

    await waitFor(() => {
      expect(registerMock).toHaveBeenCalledWith(
        expect.objectContaining({
          name: 'Rohan Tester',
          email: 'rohan@test.com',
          password: 'Pass123!',
          role: 'client',
        })
      )
    })
  })

  it('triggers real demoLogin for Try Demo Client and Try Demo Freelancer buttons on LoginPage', async () => {
    const demoLoginMock = vi
      .fn()
      .mockResolvedValueOnce({ id: 'demo-client-briefready', role: 'client', is_demo: true })
      .mockResolvedValueOnce({ id: 'demo-freelancer-briefready', role: 'freelancer', is_demo: true })
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      login: vi.fn(),
      demoLogin: demoLoginMock,
    })

    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    )

    const clientBtn = screen.getByRole('button', { name: /try demo client/i })
    const freelancerBtn = screen.getByRole('button', { name: /try demo freelancer/i })
    expect(clientBtn).toBeInTheDocument()
    expect(freelancerBtn).toBeInTheDocument()

    await user.click(clientBtn)
    await waitFor(() => {
      expect(demoLoginMock).toHaveBeenNthCalledWith(1, 'client')
    })

    await user.click(freelancerBtn)
    await waitFor(() => {
      expect(demoLoginMock).toHaveBeenNthCalledWith(2, 'freelancer')
    })
  })

  it('deduplicates concurrent identical GET requests via coalescedGet', async () => {
    const resolvers = []
    const getSpy = vi.spyOn(apiClient, 'get').mockImplementation(
      () =>
        new Promise((res) => {
          resolvers.push(() => res({ data: { ok: true } }))
        })
    )

    const p1 = coalescedGet('/api/dashboard/stats')
    const p2 = coalescedGet('/api/dashboard/stats')
    const p3 = coalescedGet('/api/projects', { params: { include_archived: false } })
    expect(p1).toBe(p2)
    expect(getSpy).toHaveBeenCalledTimes(2)

    resolvers.forEach((resolveFn) => resolveFn())
    await Promise.all([p1, p2, p3])
    getSpy.mockRestore()
  })

  it('keeps cached session active during transient 503 cold-start authAPI.me() errors', async () => {
    vi.restoreAllMocks()
    sessionStorage.setItem('briefready_token', 'tok-cached')
    sessionStorage.setItem(
      'briefready_user',
      JSON.stringify({ id: 'cl-cached', name: 'Bhavya', email: 'bhavya@test.com', role: 'client' })
    )
    const meSpy = vi.spyOn(authAPI, 'me').mockRejectedValueOnce({ response: { status: 503 } })

    function Probe() {
      const { user, loading } = AuthContextModule.useAuth()
      return <div>{loading ? 'loading' : `user:${user?.name || 'none'}`}</div>
    }

    render(
      <AuthContextModule.AuthProvider>
        <Probe />
      </AuthContextModule.AuthProvider>
    )

    // Immediately renders cached user without blocking behind full-screen spinner
    expect(screen.getByText('user:Bhavya')).toBeInTheDocument()
    await waitFor(() => expect(meSpy).toHaveBeenCalledTimes(1))
    expect(screen.getByText('user:Bhavya')).toBeInTheDocument()
    expect(sessionStorage.getItem('briefready_token')).toBe('tok-cached')

    sessionStorage.clear()
    localStorage.clear()
    meSpy.mockRestore()
  })

  it('transitions LoginPage cold-start waking notice cleanly to ready without stale warning banners', async () => {
    let resolveHealth
    vi.spyOn(healthAPI, 'check').mockImplementationOnce(
      () =>
        new Promise((res) => {
          resolveHealth = () => res({ status: 'ok', database: 'connected' })
        })
    )
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ login: vi.fn(), demoLogin: vi.fn() })
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    )

    window.dispatchEvent(
      new CustomEvent('briefready:api-status', {
        detail: { status: 'waking', detail: 'Waking up backend service (this can take up to ~45s on cold start)...' },
      })
    )
    expect(await screen.findByText(/waking up backend service/i)).toBeInTheDocument()

    resolveHealth()
    window.dispatchEvent(new CustomEvent('briefready:api-status', { detail: { status: 'ready', detail: '' } }))
    await waitFor(() => {
      expect(screen.queryByText(/waking up backend service/i)).not.toBeInTheDocument()
      expect(screen.queryByText(/temporarily unreachable/i)).not.toBeInTheDocument()
    })
  })
})
