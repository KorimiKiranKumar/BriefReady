import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, Briefcase, CheckCircle2, Eye, EyeOff, Lock, Mail, Sparkles, Users, Zap } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { healthAPI } from '../services/api'
import { extractErrorMessage } from '../utils/formatters'

export default function LoginPage() {
  const { login, demoLogin } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [apiWarning, setApiWarning] = useState('')
  const [wakingNotice, setWakingNotice] = useState('')
  const [loading, setLoading] = useState(false)
  const [demoLoadingRole, setDemoLoadingRole] = useState('')

  useEffect(() => {
    let active = true
    const onApiStatus = (e) => {
      if (!active) return
      const st = e.detail?.status
      if (st === 'waking') {
        setWakingNotice(e.detail?.detail || 'Waking up backend service (this can take up to ~45s on cold start)...')
        setApiWarning('')
      } else {
        setWakingNotice('')
        if (st === 'ready') setApiWarning('')
      }
    }
    window.addEventListener('briefready:api-status', onApiStatus)
    healthAPI
      .check()
      .then((res) => {
        if (!active) return
        setWakingNotice('')
        if (res?.database === 'disconnected') {
          setApiWarning('Backend API is running, but the database is disconnected.')
        } else {
          setApiWarning('')
        }
      })
      .catch((err) => {
        if (!active) return
        setWakingNotice('')
        setApiWarning(extractErrorMessage(err))
      })
    return () => {
      active = false
      window.removeEventListener('briefready:api-status', onApiStatus)
    }
  }, [])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(email, password)
      navigate('/dashboard')
    } catch (err) {
      setError(extractErrorMessage(err, 'Unable to sign in. Please check your credentials.'))
    } finally {
      setLoading(false)
    }
  }

  const handleDemoLogin = async (role) => {
    setError('')
    setDemoLoadingRole(role)
    try {
      await demoLogin(role)
      navigate('/dashboard')
    } catch (err) {
      setError(extractErrorMessage(err, `Unable to start Demo ${role} session. Please try again.`))
    } finally {
      setDemoLoadingRole('')
    }
  }

  const isBusy = loading || Boolean(demoLoadingRole)

  return (
    <div className="min-h-screen grid lg:grid-cols-12 bg-[#f6f4ff]">
      {/* Left Brand & Collaboration Visual Panel */}
      <div className="lg:col-span-7 flex flex-col justify-between bg-gradient-to-br from-[#1f1047] via-[#2b1560] to-[#3a1d7d] text-white p-6 sm:p-10 xl:p-12 relative overflow-hidden">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-20 -left-16 h-64 w-64 rounded-full bg-violet-400/20 blur-3xl animate-float-slow"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 right-0 h-72 w-72 rounded-full bg-fuchsia-400/20 blur-3xl animate-float-delayed"
        />

        <div className="relative z-10 flex items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-3 group">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-[#8b5cf6] to-[#c026d3] font-bold text-lg shadow-md transition-transform group-hover:scale-105">
              <Zap className="h-5 w-5 fill-current text-white" />
            </div>
            <div>
              <span className="font-display text-xl sm:text-2xl font-extrabold tracking-tight block leading-none">
                BriefReady
              </span>
              <p className="mt-1 text-xs font-medium text-violet-200">
                From Project Clarity to Continuous Scope Management.
              </p>
            </div>
          </Link>
        </div>

        <div className="relative z-10 my-6 lg:my-8 space-y-5">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-white/10 border border-white/15 px-3 py-1 text-[11px] font-bold text-violet-200 mb-3">
              <Sparkles className="h-3.5 w-3.5 text-fuchsia-300" />
              AI-Powered Project Collaboration
            </div>
            <h1 className="font-display text-2xl sm:text-3xl xl:text-4xl font-extrabold leading-tight">
              Where Client Ideas Meet Freelancer Expertise.
            </h1>
            <p className="mt-2 text-violet-100/85 text-sm sm:text-base leading-relaxed max-w-2xl">
              Plan smarter, collaborate better, and deliver projects confidently with AI-powered project management.
            </p>
          </div>

          {/* Left-Side Uncropped Collaboration Image Showcase */}
          <div className="rounded-2xl border border-white/20 bg-white/95 p-2 shadow-elevated backdrop-blur-sm">
            <img
              src="/images/briefready-hero-collaboration.jpg"
              alt="BriefReady Client and Freelancer collaborating with AI brief generation, budget estimation, scope analysis, and real-time updates"
              className="w-full h-auto rounded-xl object-contain"
            />
          </div>

          <div className="flex flex-wrap gap-2.5">
            <Link
              to="/register?role=client"
              className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2 text-xs font-bold text-[#22104a] shadow-sm hover:bg-violet-50 transition"
            >
              <Users className="h-3.5 w-3.5 text-violet-700" />
              Get Started as Client
            </Link>
            <Link
              to="/register?role=freelancer"
              className="inline-flex items-center gap-2 rounded-xl border border-white/25 bg-white/10 px-4 py-2 text-xs font-bold text-white hover:bg-white/20 transition"
            >
              <Briefcase className="h-3.5 w-3.5 text-violet-200" />
              Join as Freelancer
            </Link>
          </div>
        </div>

        <div className="relative z-10 flex flex-wrap items-center gap-4 text-xs text-violet-200/80">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" />
            AI Brief &amp; Feasibility Estimation
          </span>
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" />
            Real-Time Scope &amp; Change Orders
          </span>
        </div>
      </div>

      {/* Right Form Panel */}
      <div className="lg:col-span-5 flex items-center justify-center p-6 sm:p-10 bg-[#f6f4ff]">
        <div className="w-full max-w-md space-y-6">

          <div className="saas-card p-7 sm:p-8">
            <h2 className="text-2xl font-bold text-slate-900">Sign in to BriefReady</h2>
            <p className="mt-1 text-sm text-slate-500">
              Log in with your registered Client or Freelancer account.
            </p>

            {wakingNotice && (
              <div className="mt-4 rounded-xl border border-electric-200 bg-electric-50 px-4 py-3 text-xs font-medium text-electric-800">
                {wakingNotice}
              </div>
            )}

            {apiWarning && (
              <div className="mt-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-800">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                <span>{apiWarning}</span>
              </div>
            )}

            {error && (
              <div role="alert" className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-700">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="mt-6 space-y-4">
              <div>
                <label htmlFor="login-email" className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    id="login-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                    className="input-field pl-10"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="login-password" className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <Lock className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    id="login-password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="input-field pl-10 pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    aria-pressed={showPassword}
                    className="absolute right-3 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-400 hover:bg-violet-50 hover:text-violet-700 focus:outline-none focus:ring-2 focus:ring-violet-500/30 transition"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              <button type="submit" disabled={isBusy} className="btn-primary w-full py-3">
                {loading ? 'Signing in...' : 'Sign In'}
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>

            {/* Instant Judge / Reviewer Demo Access */}
            <div className="mt-6 border-t border-violet-100 pt-5">
              <div className="flex items-center justify-between gap-2 mb-3">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-violet-700">
                  <Sparkles className="h-3.5 w-3.5 text-fuchsia-600" />
                  Instant Demo Access
                </span>
                <span className="rounded-full bg-violet-50 border border-violet-200 px-2 py-0.5 text-[10px] font-semibold text-violet-700">
                  Isolated Sandbox
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => handleDemoLogin('client')}
                  className="group flex items-center justify-center gap-2 rounded-xl border border-violet-200 bg-gradient-to-br from-violet-50 to-purple-50 px-3.5 py-2.5 text-xs font-bold text-violet-900 shadow-sm transition hover:border-violet-400 hover:from-violet-100 hover:to-purple-100 focus:outline-none focus:ring-2 focus:ring-violet-500/30 disabled:opacity-60"
                >
                  <Users className="h-4 w-4 text-violet-700 shrink-0 transition-transform group-hover:scale-105" />
                  <span>{demoLoadingRole === 'client' ? 'Loading Client...' : 'Try Demo Client'}</span>
                </button>

                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => handleDemoLogin('freelancer')}
                  className="group flex items-center justify-center gap-2 rounded-xl border border-fuchsia-200 bg-gradient-to-br from-fuchsia-50 to-violet-50 px-3.5 py-2.5 text-xs font-bold text-purple-950 shadow-sm transition hover:border-fuchsia-400 hover:from-fuchsia-100 hover:to-violet-100 focus:outline-none focus:ring-2 focus:ring-fuchsia-500/30 disabled:opacity-60"
                >
                  <Briefcase className="h-4 w-4 text-fuchsia-700 shrink-0 transition-transform group-hover:scale-105" />
                  <span>{demoLoadingRole === 'freelancer' ? 'Loading Freelancer...' : 'Try Demo Freelancer'}</span>
                </button>
              </div>
              <p className="mt-2 text-[11px] text-slate-500 text-center">
                Explore preloaded projects, AI briefs, proposals, and live dashboards with one click.
              </p>
            </div>
          </div>

          <p className="text-center text-sm text-slate-600">
            Don&apos;t have an account?{' '}
            <Link to="/register" className="font-semibold text-electric-600 hover:underline">
              Register as Client or Freelancer
            </Link>
          </p>
        </div>
      </div>
    </div>
  )
}
