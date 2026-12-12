import React, { useEffect } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  Briefcase,
  Calculator,
  CheckCircle2,
  GitBranch,
  ShieldAlert,
  Sparkles,
  Users,
  Wifi,
  Zap,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { healthAPI } from '../services/api'

export default function LandingPage() {
  const { user } = useAuth()

  useEffect(() => {
    // Passive one-shot cold-start pre-warm (no polling) so login is fast if Render is sleeping
    if (typeof healthAPI?.warmUp === 'function') {
      healthAPI.warmUp()
    }
  }, [])

  const features = [
    {
      title: 'AI Brief Generator',
      desc: 'Convert unstructured client ideas into confirmed requirements, deliverables, and clarification questions.',
      icon: Sparkles,
      accent: 'bg-violet-50 text-violet-600',
    },
    {
      title: 'Budget & Effort Estimator',
      desc: 'Deterministic module hours, complexity multipliers, and instant budget variance checks.',
      icon: Calculator,
      accent: 'bg-fuchsia-50 text-purple-600',
    },
    {
      title: 'Failure Risk Prediction',
      desc: 'Monitor budget, timeline, requirement, technical, and scope-creep risk scores in real time.',
      icon: ShieldAlert,
      accent: 'bg-amber-50 text-amber-600',
    },
    {
      title: 'Real-Time Scope Governance',
      desc: 'Live WebSocket sync, client approval portal, versioned baselines, and Change-Order PDFs.',
      icon: GitBranch,
      accent: 'bg-emerald-50 text-emerald-600',
    },
  ]

  return (
    <div className="min-h-screen bg-[#faf8ff] text-slate-900 flex flex-col">
      {/* Top Navigation with BriefReady Logo & Tagline */}
      <header className="sticky top-0 z-30 border-b border-violet-100/90 bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8 h-18 py-3">
          <Link to="/" className="flex items-center gap-3 group">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-[#7c3aed] to-[#c026d3] text-white shadow-md transition-transform group-hover:scale-105">
              <Zap className="h-5 w-5 fill-current" />
            </div>
            <div>
              <span className="font-display text-lg font-extrabold tracking-tight text-slate-900 block leading-none">
                BriefReady
              </span>
              <span className="text-[11px] font-medium text-violet-700 block mt-0.5">
                From Project Clarity to Continuous Scope Management
              </span>
            </div>
          </Link>

          <nav aria-label="Primary" className="flex items-center gap-2 sm:gap-3">
            {user ? (
              <Link to="/dashboard" className="btn-primary text-xs sm:text-sm py-2 px-4">
                Go to Dashboard
                <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-xl px-3.5 py-2 text-xs sm:text-sm font-semibold text-slate-700 hover:bg-violet-50 hover:text-violet-800 transition"
                >
                  Sign In
                </Link>
                <Link
                  to="/register?role=client"
                  className="hidden sm:inline-flex btn-primary text-xs sm:text-sm py-2 px-4"
                >
                  Get Started
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>

      {/* Main Hero Section */}
      <main className="flex-1">
        <section className="relative overflow-hidden bg-gradient-to-b from-[#f5f0ff] via-white to-[#f6f4ff] pt-10 pb-14 sm:pt-14 sm:pb-20">
          {/* Ambient Purple / Lavender Orbs */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-24 left-1/4 h-72 w-72 rounded-full bg-violet-300/30 blur-3xl animate-float-slow"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-32 right-1/5 h-80 w-80 rounded-full bg-fuchsia-200/30 blur-3xl animate-float-delayed"
          />

          <div className="relative z-10 mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="grid lg:grid-cols-12 items-center gap-8 lg:gap-10">
              {/* LEFT SIDE: Prominent Uncropped Collaboration Image */}
              <div className="lg:col-span-7 relative">
                <div
                  aria-hidden="true"
                  className="hidden sm:flex items-center gap-2.5 absolute -left-3 -top-4 z-20 rounded-2xl border border-violet-200/90 bg-white/95 backdrop-blur-md px-3.5 py-2 shadow-elevated animate-float-slow pointer-events-none"
                >
                  <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-violet-100 text-violet-700">
                    <Sparkles className="h-4 w-4" />
                  </div>
                  <div>
                    <div className="text-[11px] font-bold text-slate-900">AI Brief Clarity</div>
                    <div className="text-[10px] text-violet-700 font-medium">Quotes &amp; Deliverables</div>
                  </div>
                </div>

                <div
                  aria-hidden="true"
                  className="hidden sm:flex items-center gap-2.5 absolute -right-3 -bottom-4 z-20 rounded-2xl border border-emerald-200/90 bg-white/95 backdrop-blur-md px-3.5 py-2 shadow-elevated animate-float-delayed pointer-events-none"
                >
                  <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-100 text-emerald-700">
                    <Wifi className="h-4 w-4" />
                  </div>
                  <div>
                    <div className="text-[11px] font-bold text-slate-900">Live Scope Sync</div>
                    <div className="text-[10px] text-emerald-700 font-medium">WebSocket + Versioning</div>
                  </div>
                </div>

                <div className="rounded-3xl border border-violet-200/90 bg-white/95 p-2 sm:p-3 shadow-elevated backdrop-blur-sm">
                  <img
                    src="/images/briefready-hero-collaboration.jpg"
                    alt="BriefReady Client and Freelancer collaborating with AI brief generation, budget estimation, scope analysis, and real-time updates"
                    className="w-full h-auto rounded-2xl object-contain"
                  />
                </div>
              </div>

              {/* RIGHT SIDE: Headline, Subtitle & Role CTAs */}
              <div className="lg:col-span-5 text-center lg:text-left">
                <div className="inline-flex items-center gap-2 rounded-full border border-violet-200 bg-white/90 px-3.5 py-1 text-xs font-bold text-violet-700 shadow-sm">
                  <Sparkles className="h-3.5 w-3.5 text-fuchsia-600" />
                  AI-Powered Client &amp; Freelancer Workspace
                </div>

                <h1 className="mt-5 font-display text-3xl sm:text-4xl xl:text-[2.85rem] font-extrabold tracking-tight text-slate-900 leading-[1.12]">
                  Where Client Ideas Meet{' '}
                  <span className="bg-gradient-to-r from-[#6d28d9] via-[#7c3aed] to-[#c026d3] bg-clip-text text-transparent">
                    Freelancer Expertise.
                  </span>
                </h1>

                <p className="mt-4 text-base text-slate-600 leading-relaxed">
                  Plan smarter, collaborate better, and deliver projects confidently with AI-powered project management.
                </p>

                <div className="mt-7 flex flex-col sm:flex-row lg:flex-col xl:flex-row items-center lg:items-stretch xl:items-center gap-3">
                  <Link
                    to={user ? '/dashboard' : '/register?role=client'}
                    className="btn-primary w-full sm:w-auto px-5 py-3 text-sm shadow-glow"
                  >
                    <Users className="h-4 w-4" />
                    Get Started as Client
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                  <Link
                    to={user ? '/dashboard' : '/register?role=freelancer'}
                    className="btn-secondary w-full sm:w-auto px-5 py-3 text-sm border-violet-300 text-violet-900 hover:bg-violet-50"
                  >
                    <Briefcase className="h-4 w-4 text-violet-600" />
                    Join as Freelancer
                  </Link>
                </div>

                {!user && (
                  <p className="mt-4 text-xs text-slate-500">
                    Already managing a project on BriefReady?{' '}
                    <Link to="/login" className="font-semibold text-violet-700 hover:underline">
                      Sign in to your workspace →
                    </Link>
                  </p>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* Core Capabilities Strip */}
        <section className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-12 sm:py-16">
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {features.map((f) => {
              const Icon = f.icon
              return (
                <div
                  key={f.title}
                  className="saas-card p-5 hover:-translate-y-0.5 hover:border-violet-300 hover:shadow-elevated"
                >
                  <div className={`flex h-10 w-10 items-center justify-center rounded-xl ${f.accent}`}>
                    <Icon className="h-5 w-5" />
                  </div>
                  <h2 className="mt-3.5 text-sm font-bold text-slate-900">{f.title}</h2>
                  <p className="mt-1.5 text-xs text-slate-600 leading-relaxed">{f.desc}</p>
                </div>
              )
            })}
          </div>
        </section>
      </main>

      <footer className="border-t border-violet-100 bg-white py-6">
        <div className="mx-auto flex max-w-7xl flex-col sm:flex-row items-center justify-between gap-3 px-4 sm:px-6 lg:px-8 text-xs text-slate-500">
          <div className="flex items-center gap-2 font-semibold text-slate-700">
            <CheckCircle2 className="h-4 w-4 text-violet-600" />
            BriefReady — From Project Clarity to Continuous Scope Management
          </div>
          <div className="flex items-center gap-4">
            <Link to="/login" className="hover:text-violet-700 font-medium">
              Sign In
            </Link>
            <Link to="/register?role=client" className="hover:text-violet-700 font-medium">
              Client Sign Up
            </Link>
            <Link to="/register?role=freelancer" className="hover:text-violet-700 font-medium">
              Freelancer Sign Up
            </Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
