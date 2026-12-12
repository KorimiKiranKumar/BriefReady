import React from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import LandingPage from '../pages/LandingPage'
import LoginPage from '../pages/LoginPage'
import RegisterPage from '../pages/RegisterPage'
import * as AuthContextModule from '../context/AuthContext'
import { healthAPI } from '../services/api'

vi.mock('../services/api', () => ({
  healthAPI: {
    check: vi.fn().mockResolvedValue({ database: 'connected' }),
  },
}))

describe('BriefReady Landing Page Hero & Role Onboarding', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders BriefReady logo, tagline, headline, subtitle, CTAs, and uncropped collaboration visual', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: null, loading: false })

    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    )

    expect(screen.getAllByText('BriefReady').length).toBeGreaterThanOrEqual(1)
    expect(
      screen.getAllByText(/from project clarity to continuous scope management/i).length
    ).toBeGreaterThanOrEqual(1)
    expect(
      screen.getByRole('heading', { name: /where client ideas meet freelancer expertise\./i })
    ).toBeInTheDocument()
    expect(
      screen.getByText(
        /plan smarter, collaborate better, and deliver projects confidently with ai-powered project management\./i
      )
    ).toBeInTheDocument()

    const heroImg = screen.getByRole('img', { name: /briefready client and freelancer collaborating/i })
    expect(heroImg).toHaveAttribute('src', '/images/briefready-hero-collaboration.jpg')
    expect(heroImg.className).toContain('object-contain')

    expect(screen.getByRole('link', { name: /get started as client/i })).toHaveAttribute(
      'href',
      '/register?role=client'
    )
    expect(screen.getByRole('link', { name: /join as freelancer/i })).toHaveAttribute(
      'href',
      '/register?role=freelancer'
    )
    expect(screen.getAllByRole('link', { name: /sign in/i })[0]).toHaveAttribute('href', '/login')
  })

  it('pre-selects Freelancer role on RegisterPage when navigated with ?role=freelancer', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ register: vi.fn(), user: null, loading: false })

    render(
      <MemoryRouter initialEntries={['/register?role=freelancer']}>
        <Routes>
          <Route path="/register" element={<RegisterPage />} />
        </Routes>
      </MemoryRouter>
    )

    expect(screen.getByRole('button', { pressed: true })).toHaveTextContent(/freelancer/i)
    expect(screen.getAllByRole('button', { pressed: false })[0]).toHaveTextContent(/client/i)
    expect(screen.getByRole('button', { name: /register as freelancer/i })).toBeInTheDocument()
  })

  it('shows Go to Dashboard CTA when user is already authenticated', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: { id: 'u1', name: 'Rohan', role: 'client' },
      loading: false,
    })

    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    )

    expect(screen.getByRole('link', { name: /go to dashboard/i })).toHaveAttribute('href', '/dashboard')
  })

  it('renders the Client + Freelancer collaboration image prominently on the left side of LoginPage', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ login: vi.fn(), user: null, loading: false })

    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    )

    const loginImg = screen.getByRole('img', { name: /briefready client and freelancer collaborating/i })
    expect(loginImg).toHaveAttribute('src', '/images/briefready-hero-collaboration.jpg')
    expect(loginImg.className).toContain('object-contain')
    expect(screen.getByRole('heading', { name: /where client ideas meet freelancer expertise\./i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument()
  })
})
