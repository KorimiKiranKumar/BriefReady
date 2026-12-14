import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, CheckCircle2, Lock, Mail } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { healthAPI } from '../services/api'
import { extractErrorMessage } from '../utils/formatters'

export default function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [apiWarning, setApiWarning] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    healthAPI
      .check()
      .then((res) => {
        if (res?.database === 'disconnected') {
          setApiWarning('Backend API is running, but MongoDB is currently disconnected.')
        } else {
          setApiWarning('')
        }
      })
      .catch((err) => {
        setApiWarning(extractErrorMessage(err))
      })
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

  return (
    <div className="min-h-screen grid lg:grid-cols-2 bg-slate-50">
      {/* Left Brand Panel */}
      <div className="hidden lg:flex flex-col justify-between bg-navy-900 text-white p-12 relative overflow-hidden">
        <div className="relative z-10">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-electric-500 to-cyanbrand-500 font-bold text-lg shadow-sm">
              BR
            </div>
            <span className="font-display text-2xl font-bold tracking-tight">BriefReady</span>
          </div>
          <p className="mt-3 text-sm font-medium text-cyanbrand-500">
            From Project Clarity to Continuous Scope Management.
          </p>
        </div>

        <div className="relative z-10 space-y-6 max-w-lg">
          <h1 className="font-display text-4xl font-extrabold leading-tight">
            Real Client &amp; Freelancer collaboration, from brief to final delivery.
          </h1>
          <p className="text-slate-300 text-base leading-relaxed">
            Clients discover qualified freelancers and submit structured project requests.
            Freelancers convert accepted requests into AI-clarified briefs and manage every scope
            change transparently.
          </p>
          <div className="space-y-3 pt-2">
            {[
              'Browse registered freelancers & send detailed project requests',
              'AI Brief Generator & Client Clarification Q&A before development starts',
              'Client-approved Initial Scope & tracked Feature Proposals with Scope Impact Analyzer',
            ].map((item) => (
              <div key={item} className="flex items-center gap-3 text-sm text-slate-200">
                <CheckCircle2 className="h-4 w-4 text-cyanbrand-500 shrink-0" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="relative z-10 text-xs text-slate-400">
          BriefReady SaaS Platform · Role-Based Client &amp; Freelancer Workspaces
        </div>
      </div>

      {/* Right Form Panel */}
      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-md space-y-6">
          <div className="lg:hidden flex items-center gap-2.5 mb-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-navy-900 text-white font-bold">
              BR
            </div>
            <div>
              <span className="font-display text-xl font-bold text-navy-900">BriefReady</span>
              <p className="text-[11px] text-slate-500">From Project Clarity to Continuous Scope Management</p>
            </div>
          </div>

          <div className="saas-card p-7 sm:p-8">
            <h2 className="text-2xl font-bold text-slate-900">Sign in to BriefReady</h2>
            <p className="mt-1 text-sm text-slate-500">
              Log in with your registered Client or Freelancer account.
            </p>

            {apiWarning && (
              <div className="mt-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-800">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                <span>{apiWarning}</span>
              </div>
            )}

            {error && (
              <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-700">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="mt-6 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1.5">Email Address</label>
                <div className="relative">
                  <Mail className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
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
                <label className="block text-xs font-semibold text-slate-700 mb-1.5">Password</label>
                <div className="relative">
                  <Lock className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="input-field pl-10"
                  />
                </div>
              </div>

              <button type="submit" disabled={loading} className="btn-primary w-full py-3">
                {loading ? 'Signing in...' : 'Sign In'}
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>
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
