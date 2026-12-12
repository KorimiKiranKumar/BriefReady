import React, { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  ArrowRight,
  Briefcase,
  Building2,
  Eye,
  EyeOff,
  Globe,
  Lock,
  Mail,
  ShieldCheck,
  User,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { extractErrorMessage } from '../utils/formatters'

export default function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const initialRole = searchParams.get('role') === 'freelancer' ? 'freelancer' : 'client'
  const [form, setForm] = useState({
    name: '',
    email: '',
    password: '',
    confirm_password: '',
    role: initialRole,
    company: '',
    title: '',
    skillsText: '',
    experience: '',
    experience_years: 2,
    portfolio_url: '',
    availability: 'available',
    bio: '',
  })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const skills = form.skillsText
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)

      if (form.password !== form.confirm_password) {
        setError('Passwords do not match. Please confirm your password.')
        setLoading(false)
        return
      }

      if (form.role === 'freelancer' && skills.length === 0) {
        setError('Please enter at least one skill (comma-separated, e.g. React, FastAPI, MongoDB).')
        setLoading(false)
        return
      }

      await register({
        name: form.name,
        email: form.email,
        password: form.password,
        role: form.role,
        company: form.role === 'client' ? form.company : '',
        title: form.title,
        skills: form.role === 'freelancer' ? skills : [],
        experience: form.role === 'freelancer' ? form.experience : '',
        experience_years: form.role === 'freelancer' ? Number(form.experience_years || 0) : 0,
        portfolio_url: form.role === 'freelancer' ? form.portfolio_url : '',
        availability: form.role === 'freelancer' ? form.availability : 'available',
        bio: form.bio,
      })
      navigate('/dashboard')
    } catch (err) {
      setError(extractErrorMessage(err, 'Registration failed.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 p-6">
      <div className="w-full max-w-2xl space-y-6">
        <div className="text-center">
          <div className="inline-flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-navy-900 text-white font-bold">
              BR
            </div>
            <span className="font-display text-2xl font-bold text-navy-900">BriefReady</span>
          </div>
          <p className="mt-1.5 text-sm text-slate-500">
            From Project Clarity to Continuous Scope Management.
          </p>
        </div>

        <div className="saas-card p-7 sm:p-8">
          <h2 className="text-xl font-bold text-slate-900">Create your BriefReady account</h2>
          <p className="mt-1 text-xs text-slate-500">
            Select your account role to register as a Client or a Freelancer.
          </p>

          {error && (
            <div role="alert" className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-700">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            {/* Role Selector */}
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-2">Account Role</label>
              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  aria-pressed={form.role === 'client'}
                  onClick={() => setForm({ ...form, role: 'client' })}
                  className={`flex flex-col items-start rounded-xl border p-3.5 text-left transition ${
                    form.role === 'client'
                      ? 'border-cyanbrand-600 bg-cyanbrand-50/70 ring-2 ring-cyanbrand-500/20'
                      : 'border-slate-200 hover:border-slate-300'
                  }`}
                >
                  <ShieldCheck className="h-4 w-4 text-cyanbrand-600 mb-1.5" />
                  <span className="text-sm font-bold text-slate-900">Client</span>
                  <span className="text-[11px] text-slate-500">
                    Find freelancers, submit requests &amp; approve scope
                  </span>
                </button>
                <button
                  type="button"
                  aria-pressed={form.role === 'freelancer'}
                  onClick={() => setForm({ ...form, role: 'freelancer' })}
                  className={`flex flex-col items-start rounded-xl border p-3.5 text-left transition ${
                    form.role === 'freelancer'
                      ? 'border-electric-600 bg-electric-50/70 ring-2 ring-electric-500/20'
                      : 'border-slate-200 hover:border-slate-300'
                  }`}
                >
                  <Briefcase className="h-4 w-4 text-electric-600 mb-1.5" />
                  <span className="text-sm font-bold text-slate-900">Freelancer</span>
                  <span className="text-[11px] text-slate-500">
                    Accept project requests, generate briefs &amp; propose features
                  </span>
                </button>
              </div>
            </div>

            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1.5">Full Name</label>
                <div className="relative">
                  <User className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    type="text"
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="Alex Rivera"
                    className="input-field pl-10"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1.5">Email Address</label>
                <div className="relative">
                  <Mail className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    placeholder="alex@company.com"
                    className="input-field pl-10"
                  />
                </div>
              </div>
            </div>

            {form.role === 'client' ? (
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Company / Business Name (Optional)
                </label>
                <div className="relative">
                  <Building2 className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    type="text"
                    value={form.company}
                    onChange={(e) => setForm({ ...form, company: e.target.value })}
                    placeholder="e.g., Northstar Retail"
                    className="input-field pl-10"
                  />
                </div>
              </div>
            ) : (
              <>
                <div className="grid sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Professional Title
                    </label>
                    <input
                      type="text"
                      value={form.title}
                      onChange={(e) => setForm({ ...form, title: e.target.value })}
                      placeholder="e.g., Full-Stack React & FastAPI Developer"
                      className="input-field"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Availability
                    </label>
                    <select
                      value={form.availability}
                      onChange={(e) => setForm({ ...form, availability: e.target.value })}
                      className="input-field"
                    >
                      <option value="available">Available (Full-Time)</option>
                      <option value="part_time">Available (Part-Time)</option>
                      <option value="busy">Busy (Limited Capacity)</option>
                      <option value="unavailable">Unavailable</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Skills (Comma-separated)
                  </label>
                  <input
                    type="text"
                    required
                    value={form.skillsText}
                    onChange={(e) => setForm({ ...form, skillsText: e.target.value })}
                    placeholder="React, FastAPI, MongoDB, Tailwind CSS, Node.js"
                    className="input-field"
                  />
                </div>

                <div className="grid sm:grid-cols-3 gap-4">
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Experience Summary
                    </label>
                    <input
                      type="text"
                      required
                      value={form.experience}
                      onChange={(e) => setForm({ ...form, experience: e.target.value })}
                      placeholder="e.g., Senior SaaS Engineer · 5 years building web apps"
                      className="input-field"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                      Years of Experience
                    </label>
                    <input
                      type="number"
                      min="0"
                      max="60"
                      required
                      value={form.experience_years}
                      onChange={(e) => setForm({ ...form, experience_years: e.target.value })}
                      className="input-field"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Portfolio Link
                  </label>
                  <div className="relative">
                    <Globe className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                    <input
                      type="url"
                      value={form.portfolio_url}
                      onChange={(e) => setForm({ ...form, portfolio_url: e.target.value })}
                      placeholder="https://portfolio.example.com"
                      className="input-field pl-10"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Short Bio / Delivery Approach (Optional)
                  </label>
                  <textarea
                    rows={2}
                    value={form.bio}
                    onChange={(e) => setForm({ ...form, bio: e.target.value })}
                    placeholder="Tell clients about your stack, strengths, and work style..."
                    className="input-field"
                  />
                </div>
              </>
            )}

            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="register-password" className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Password (min 6 chars)
                </label>
                <div className="relative">
                  <Lock className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    id="register-password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={6}
                    autoComplete="new-password"
                    value={form.password}
                    onChange={(e) => setForm({ ...form, password: e.target.value })}
                    placeholder="Create a strong password"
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

              <div>
                <label htmlFor="register-confirm-password" className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Confirm Password
                </label>
                <div className="relative">
                  <Lock className="absolute left-3.5 top-3 h-4 w-4 text-slate-400" />
                  <input
                    id="register-confirm-password"
                    type={showConfirmPassword ? 'text' : 'password'}
                    required
                    minLength={6}
                    autoComplete="new-password"
                    value={form.confirm_password}
                    onChange={(e) => setForm({ ...form, confirm_password: e.target.value })}
                    placeholder="Re-enter your password"
                    className="input-field pl-10 pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword((v) => !v)}
                    aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    aria-pressed={showConfirmPassword}
                    className="absolute right-3 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-400 hover:bg-violet-50 hover:text-violet-700 focus:outline-none focus:ring-2 focus:ring-violet-500/30 transition"
                  >
                    {showConfirmPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>
            </div>

            <button type="submit" disabled={loading} className="btn-primary w-full py-3">
              {loading ? 'Creating account...' : `Register as ${form.role === 'client' ? 'Client' : 'Freelancer'}`}
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>
        </div>

        <p className="text-center text-sm text-slate-600">
          Already have an account?{' '}
          <Link to="/login" className="font-semibold text-electric-600 hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  )
}
