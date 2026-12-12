import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bell,
  Calendar,
  CalendarClock,
  CheckCheck,
  CheckCircle2,
  ClipboardList,
  Clock,
  FolderKanban,
  GitBranch,
  Inbox,
  Lightbulb,
  MessageCircleQuestion,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useAuth } from '../context/AuthContext'
import { useAutoRefreshOnFocus } from '../hooks/useAutoRefreshOnFocus'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import { dashboardAPI, notificationsAPI } from '../services/api'
import AIIntelligencePanel from '../components/dashboard/AIIntelligencePanel'
import DashboardSkeleton from '../components/dashboard/DashboardSkeleton'
import EmptyState from '../components/common/EmptyState'
import StatusBadge from '../components/common/StatusBadge'
import { extractErrorMessage, formatCurrency, formatDate, formatDateTime } from '../utils/formatters'
import { getNotificationMeta } from '../utils/notificationMeta'

const PIE_COLORS = ['#7c3aed', '#10b981', '#a855f7', '#d946ef', '#cbd5e1']

function getGreeting() {
  const hr = new Date().getHours()
  if (hr < 12) return 'Good morning'
  if (hr < 17) return 'Good afternoon'
  return 'Good evening'
}

function getTimelineMeta(action) {
  const act = String(action || '').toLowerCase()
  if (act.includes('proposal') || act.includes('client_approved') || act.includes('client_rejected')) {
    return { icon: ClipboardList, tone: 'bg-violet-100 text-violet-700 border-violet-200' }
  }
  if (act.includes('scope') || act.includes('budget') || act.includes('deadline')) {
    return { icon: GitBranch, tone: 'bg-fuchsia-100 text-purple-700 border-purple-200' }
  }
  if (act.includes('message') || act.includes('clarification')) {
    return { icon: MessageSquare, tone: 'bg-cyan-50 text-cyan-700 border-cyan-200' }
  }
  if (act.includes('deliverable') || act.includes('approved')) {
    return { icon: CheckCircle2, tone: 'bg-emerald-100 text-emerald-700 border-emerald-200' }
  }
  return { icon: Activity, tone: 'bg-slate-100 text-slate-700 border-slate-200' }
}

export default function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadStats = useCallback((showSpinner = false) => {
    if (showSpinner) setLoading(true)
    dashboardAPI
      .getStats()
      .then((res) => {
        setData(res)
        setError('')
      })
      .catch((err) => setError(extractErrorMessage(err, 'Failed to load dashboard data.')))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    loadStats(true)
  }, [loadStats])

  useAutoRefreshOnFocus(() => loadStats(false), [loadStats])
  useRealtimeSync(null, () => loadStats(false))

  const isFreelancer = String(user?.role || '').trim().toLowerCase() === 'freelancer'
  const kpis = data?.kpis || {}
  const actionTargets = data?.action_targets || {}
  const charts = data?.charts || {}
  const recentProjects = data?.recent_projects || []
  const recentRequests = data?.recent_requests || []
  const recentNotifications = data?.recent_notifications || []

  const pendingActions = useMemo(() => {
    const items = []
    if (isFreelancer) {
      const clarActionCount = kpis.freelancer_clarifications ?? kpis.pending_clarifications ?? 0
      const ideaActionCount = kpis.pending_ideas_for_me ?? kpis.pending_ideas ?? 0
      const revisionCount = kpis.revision_requested_scopes ?? 0

      if ((kpis.pending_requests ?? 0) > 0) {
        items.push({
          key: 'req',
          title: 'Incoming Project Requests',
          detail: 'Client requests waiting for your acceptance or response.',
          count: kpis.pending_requests,
          badgeStatus: 'pending',
          to: '/freelancer/requests?status=pending',
          cta: 'Review Requests',
          icon: Inbox,
          tone: 'border-violet-200 bg-lavender-50',
          iconTone: 'bg-violet-100 text-violet-700',
        })
      }
      if ((kpis.modification_requested ?? 0) > 0) {
        const modPid = actionTargets.modification_requested_project_id
        items.push({
          key: 'mod',
          title: 'Modifications Requested',
          detail: 'Update proposal scope or estimates requested by the client.',
          count: kpis.modification_requested,
          badgeStatus: 'modification_requested',
          to: modPid
            ? `/projects/${modPid}/proposals?status=modification_requested`
            : '/proposals?status=modification_requested',
          cta: 'Update Proposals',
          icon: ClipboardList,
          tone: 'border-fuchsia-200 bg-fuchsia-50/50',
          iconTone: 'bg-fuchsia-100 text-fuchsia-700',
        })
      }
      if ((kpis.revision_requested_scopes ?? 0) > 0) {
        const revPid = actionTargets.revision_requested_project_id
        const revFirst = actionTargets.revision_requested_first_project_id
        items.push({
          key: 'scope_rev',
          title: 'Scope Revisions Requested',
          detail: 'Update initial project brief and deliverables based on client feedback.',
          count: revisionCount,
          badgeStatus: 'revision_requested',
          to: revPid ? `/projects/${revPid}/brief` : revFirst ? `/briefs?projectId=${revFirst}` : '/briefs',
          cta: 'Revise Scope',
          icon: ShieldCheck,
          tone: 'border-amber-200 bg-amber-50/50',
          iconTone: 'bg-amber-100 text-amber-700',
        })
      }
      if (clarActionCount > 0) {
        const clarPid = actionTargets.freelancer_clarifications_project_id
        const clarFirst = actionTargets.freelancer_clarifications_first_project_id
        items.push({
          key: 'clar',
          title: 'Open Clarification Questions',
          detail: 'Clarifications needing your follow-up or ready to apply to the brief.',
          count: clarActionCount,
          badgeStatus: 'in_progress',
          to: clarPid
            ? `/projects/${clarPid}/clarifications`
            : clarFirst
            ? `/clarifications?projectId=${clarFirst}`
            : '/clarifications',
          cta: 'Open Clarifications',
          icon: MessageCircleQuestion,
          tone: 'border-violet-200 bg-violet-50/50',
          iconTone: 'bg-violet-100 text-violet-700',
        })
      }
      if (ideaActionCount > 0) {
        const ideaPid = actionTargets.pending_ideas_project_id
        const ideaFirst = actionTargets.pending_ideas_first_project_id
        items.push({
          key: 'ideas',
          title: 'Idea Suggestions',
          detail: 'Pending client ideas waiting on your approval or review.',
          count: ideaActionCount,
          badgeStatus: 'Pending',
          to: ideaPid ? `/projects/${ideaPid}/ideas` : ideaFirst ? `/ideas?projectId=${ideaFirst}` : '/ideas',
          cta: 'Review Ideas',
          icon: Lightbulb,
          tone: 'border-amber-200 bg-amber-50/40',
          iconTone: 'bg-amber-100 text-amber-700',
        })
      }
      if ((kpis.unread_messages ?? 0) > 0) {
        const msgPid = actionTargets.unread_messages_project_id
        items.push({
          key: 'msg',
          title: 'Unread Project Messages',
          detail: 'New messages from clients in your assigned project chats.',
          count: kpis.unread_messages,
          badgeStatus: 'pending',
          to: msgPid ? `/projects/${msgPid}/messages` : '/messages',
          cta: 'Reply Now',
          icon: MessageSquare,
          tone: 'border-violet-200 bg-violet-50/60',
          iconTone: 'bg-violet-100 text-violet-700',
        })
      }
    } else {
      const clientIdeaActionCount = kpis.pending_ideas_for_me ?? kpis.pending_ideas ?? 0
      if ((kpis.pending_initial_scope ?? 0) > 0) {
        const scopePid = actionTargets.pending_initial_scope_project_id
        const scopeFirst = actionTargets.pending_initial_scope_first_project_id
        items.push({
          key: 'scope',
          title: 'Initial Scope Reviews',
          detail: 'Freelancer briefs awaiting your sign-off to lock Version 1.',
          count: kpis.pending_initial_scope,
          badgeStatus: 'pending_client_approval',
          to: scopePid
            ? `/projects/${scopePid}/brief`
            : scopeFirst
            ? `/briefs?pending_scope=1&projectId=${scopeFirst}`
            : '/briefs?pending_scope=1',
          cta: 'Review Scope',
          icon: ShieldCheck,
          tone: 'border-violet-200 bg-lavender-50',
          iconTone: 'bg-violet-100 text-violet-700',
        })
      }
      if ((kpis.pending_approvals ?? 0) > 0) {
        const propPid = actionTargets.pending_approvals_project_id
        const propFirst = actionTargets.pending_approvals_first_project_id
        items.push({
          key: 'prop_app',
          title: 'Pending Feature Approvals',
          detail: 'Feature proposals with cost and timeline impact await your decision.',
          count: kpis.pending_approvals,
          badgeStatus: 'pending_approval',
          to: propPid
            ? `/projects/${propPid}/portal`
            : propFirst
            ? `/client-portal?projectId=${propFirst}`
            : '/client-portal',
          cta: 'Review & Approve',
          icon: ClipboardList,
          tone: 'border-amber-200 bg-amber-50/50',
          iconTone: 'bg-amber-100 text-amber-700',
        })
      }
      if ((kpis.pending_clarifications ?? 0) > 0) {
        const clarPid = actionTargets.pending_clarifications_project_id
        const clarFirst = actionTargets.pending_clarifications_first_project_id
        items.push({
          key: 'clar',
          title: 'Clarification Questions to Answer',
          detail: 'Your freelancer needs answers before locking scope.',
          count: kpis.pending_clarifications,
          badgeStatus: 'pending',
          to: clarPid
            ? `/projects/${clarPid}/clarifications`
            : clarFirst
            ? `/clarifications?projectId=${clarFirst}`
            : '/clarifications',
          cta: 'Answer Questions',
          icon: MessageCircleQuestion,
          tone: 'border-violet-200 bg-violet-50/50',
          iconTone: 'bg-violet-100 text-violet-700',
        })
      }
      if (clientIdeaActionCount > 0) {
        const ideaPid = actionTargets.pending_ideas_project_id
        const ideaFirst = actionTargets.pending_ideas_first_project_id
        items.push({
          key: 'ideas',
          title: 'Idea Suggestions',
          detail: 'Pending freelancer ideas awaiting your approval or feedback.',
          count: clientIdeaActionCount,
          badgeStatus: 'Pending',
          to: ideaPid ? `/projects/${ideaPid}/ideas` : ideaFirst ? `/ideas?projectId=${ideaFirst}` : '/ideas',
          cta: 'Review Ideas',
          icon: Lightbulb,
          tone: 'border-amber-200 bg-amber-50/40',
          iconTone: 'bg-amber-100 text-amber-700',
        })
      }
      if ((kpis.unread_messages ?? 0) > 0) {
        const msgPid = actionTargets.unread_messages_project_id
        items.push({
          key: 'msg',
          title: 'Unread Project Messages',
          detail: 'New messages from your freelancers awaiting reply.',
          count: kpis.unread_messages,
          badgeStatus: 'pending',
          to: msgPid ? `/projects/${msgPid}/messages` : '/messages',
          cta: 'Open Chat',
          icon: MessageSquare,
          tone: 'border-violet-200 bg-violet-50/60',
          iconTone: 'bg-violet-100 text-violet-700',
        })
      }
    }
    return items
  }, [isFreelancer, kpis, actionTargets])

  const pendingActionsTotal = useMemo(
    () => pendingActions.reduce((sum, item) => sum + Number(item.count || 0), 0),
    [pendingActions]
  )

  const handlePendingActionsCardClick = () => {
    if (pendingActions.length === 1) {
      navigate(pendingActions[0].to)
      return
    }
    const section = document.getElementById('pending-actions-section')
    if (section && typeof section.scrollIntoView === 'function') {
      section.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }

  // Real upcoming deadlines derived from assigned projects
  const upcomingDeadlinesInfo = useMemo(() => {
    const dated = recentProjects
      .filter((p) => p.deadline && p.status !== 'completed' && p.status !== 'archived')
      .map((p) => ({ ...p, ts: new Date(p.deadline).getTime() }))
      .filter((p) => !Number.isNaN(p.ts))
      .sort((a, b) => a.ts - b.ts)

    const nowMs = Date.now()
    const within14Days = dated.filter((p) => p.ts - nowMs <= 14 * 86400000)
    return {
      totalScheduled: dated.length,
      dueSoonCount: within14Days.length,
      soonest: dated[0] || null,
    }
  }, [recentProjects])

  const budgetChartData = useMemo(
    () =>
      recentProjects.slice(0, 5).map((p) => ({
        name: p.name.length > 14 ? `${p.name.slice(0, 14)}…` : p.name,
        Initial: Number(p.original_budget ?? p.budget ?? 0),
        Current: Number(p.budget ?? 0),
      })),
    [recentProjects]
  )

  const milestoneVelocity = useMemo(() => {
    const totals = recentProjects.reduce(
      (acc, p) => ({
        total: acc.total + Number(p.deliverables_total || 0),
        done: acc.done + Number(p.deliverables_completed || 0),
      }),
      { total: 0, done: 0 }
    )
    const pct = totals.total > 0 ? Math.round((totals.done / totals.total) * 100) : 0
    return { ...totals, pct }
  }, [recentProjects])

  const handleOpenNotification = async (n) => {
    const meta = getNotificationMeta(n)
    if (!n.is_read && typeof notificationsAPI?.markRead === 'function') {
      try {
        await notificationsAPI.markRead(n.id)
        setData((prev) => {
          if (!prev) return prev
          return {
            ...prev,
            kpis: {
              ...(prev.kpis || {}),
              unread_notifications: Math.max(0, (prev.kpis?.unread_notifications ?? 1) - 1),
            },
            recent_notifications: (prev.recent_notifications || []).map((item) =>
              item.id === n.id ? { ...item, is_read: true } : item
            ),
          }
        })
        window.dispatchEvent(new CustomEvent('briefready:notifications-updated'))
      } catch {
        // Non-blocking error; still allow navigation
      }
    }
    navigate(meta.targetLink)
  }

  const handleMarkAllNotificationsRead = async () => {
    if (typeof notificationsAPI?.markAllRead !== 'function') return
    try {
      await notificationsAPI.markAllRead()
      setData((prev) => {
        if (!prev) return prev
        return {
          ...prev,
          kpis: { ...(prev.kpis || {}), unread_notifications: 0 },
          recent_notifications: (prev.recent_notifications || []).map((item) => ({
            ...item,
            is_read: true,
          })),
        }
      })
      window.dispatchEvent(new CustomEvent('briefready:notifications-updated'))
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update notifications.'))
    }
  }

  if (loading) {
    return <DashboardSkeleton />
  }

  if (error && !data) {
    return (
      <div className="saas-card flex flex-col items-center justify-center px-6 py-14 text-center animate-fade-slide-up" role="alert">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
          <AlertTriangle className="h-6 w-6" />
        </div>
        <h2 className="text-base font-bold text-slate-900">Unable to load dashboard</h2>
        <p className="mt-1.5 max-w-md text-sm text-slate-500">{error}</p>
        <button type="button" onClick={() => loadStats(true)} className="btn-primary mt-5 text-xs">
          <RefreshCw className="h-4 w-4" />
          Try Again
        </button>
      </div>
    )
  }

  const totalProjects = kpis.total_projects ?? 0
  const activeProjectsCount = kpis.active_projects ?? 0
  const completedProjects = kpis.completed_projects ?? 0
  const inProgressProjects =
    charts.project_status?.find((x) => x.name === 'In Development')?.count ?? activeProjectsCount
  const pendingProjects = Math.max(0, totalProjects - completedProjects - inProgressProjects)
  const completionPercentage = totalProjects > 0 ? Math.round((completedProjects / totalProjects) * 100) : 0

  const firstName = user?.name?.split(' ')[0] || 'there'
  const smartSummary =
    totalProjects === 0
      ? isFreelancer
        ? 'Your AI Project Command Center is ready. Review incoming client requests to launch your first scoped engagement.'
        : 'Plan, clarify, and govern every software deliverable. Discover a verified freelancer to launch your first project.'
      : `Tracking ${totalProjects} project${totalProjects === 1 ? '' : 's'} (${activeProjectsCount} active), ${pendingActionsTotal} pending action${pendingActionsTotal === 1 ? '' : 's'}, and ${kpis.unread_notifications ?? 0} unread alert${(kpis.unread_notifications ?? 0) === 1 ? '' : 's'}.`

  const hasProjectChartData = (charts.project_status || []).some((x) => x.count > 0)
  const hasProposalChartData = (charts.proposal_status || []).some((x) => x.count > 0)

  return (
    <div className="space-y-6 animate-fade-slide-up">
      {/* 1. First Impression Command Center Hero */}
      <section className="relative overflow-hidden rounded-3xl border border-violet-200/80 bg-gradient-to-br from-white via-[#faf7ff] to-[#eee7ff] p-6 sm:p-7 shadow-card">
        {/* Abstract Geometric Background Accent */}
        <svg
          aria-hidden="true"
          viewBox="0 0 400 220"
          className="pointer-events-none absolute -right-10 -top-10 h-56 w-96 text-violet-300/35"
          fill="none"
        >
          <circle cx="290" cy="70" r="95" stroke="currentColor" strokeWidth="1.5" />
          <circle cx="290" cy="70" r="60" stroke="currentColor" strokeWidth="1.5" strokeDasharray="6 6" />
          <circle cx="170" cy="140" r="55" stroke="currentColor" strokeWidth="1.2" />
        </svg>

        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-5">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/90 border border-violet-200/80 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-violet-700 shadow-sm">
              <span className="h-2 w-2 rounded-full bg-violet-600 animate-pulse" />
              BriefReady · Intelligent Project Command Center
            </div>
            <p className="mt-3 text-xs font-semibold text-violet-700">
              {getGreeting()}, {firstName}
            </p>
            <h1 className="mt-0.5 text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900">
              {isFreelancer ? 'Freelancer Dashboard' : 'Client Dashboard'} — {firstName}
            </h1>
            <p className="mt-1.5 text-sm text-slate-600 leading-relaxed">{smartSummary}</p>

            {/* Activity Indicator Pills */}
            <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/85 border border-violet-100 px-3 py-1 font-semibold text-slate-700">
                <Activity className="h-3.5 w-3.5 text-violet-600" />
                {activeProjectsCount} Active Projects
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/85 border border-violet-100 px-3 py-1 font-semibold text-slate-700">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                {milestoneVelocity.total > 0
                  ? `${milestoneVelocity.pct}% Deliverables Complete`
                  : `${completionPercentage}% Completion Rate`}
              </span>
              {upcomingDeadlinesInfo.soonest && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50/90 border border-amber-200/70 px-3 py-1 font-semibold text-amber-800">
                  <CalendarClock className="h-3.5 w-3.5 text-amber-600" />
                  Next Deadline: {formatDate(upcomingDeadlinesInfo.soonest.deadline)}
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            {isFreelancer ? (
              <>
                <Link to="/freelancer/requests?status=pending" className="btn-primary">
                  <Inbox className="h-4 w-4" />
                  Incoming Requests ({kpis.pending_requests ?? 0})
                </Link>
                <Link to="/brief-generator" className="btn-secondary">
                  <Sparkles className="h-4 w-4 text-violet-600" />
                  AI Brief Generator
                </Link>
                <Link to="/proposals" className="btn-cyan">
                  <Plus className="h-4 w-4" />
                  New Proposal
                </Link>
              </>
            ) : (
              <>
                <Link to="/find-freelancers" className="btn-primary">
                  <Users className="h-4 w-4" />
                  Find Freelancers
                </Link>
                <Link
                  to={
                    actionTargets.pending_approvals_project_id
                      ? `/projects/${actionTargets.pending_approvals_project_id}/portal`
                      : actionTargets.pending_approvals_first_project_id
                      ? `/client-portal?projectId=${actionTargets.pending_approvals_first_project_id}`
                      : '/client-portal'
                  }
                  className="btn-cyan"
                >
                  <ShieldCheck className="h-4 w-4" />
                  Feature Approvals ({kpis.pending_approvals ?? 0})
                </Link>
                <Link
                  to={
                    actionTargets.pending_clarifications_project_id
                      ? `/projects/${actionTargets.pending_clarifications_project_id}/clarifications`
                      : actionTargets.pending_clarifications_first_project_id
                      ? `/clarifications?projectId=${actionTargets.pending_clarifications_first_project_id}`
                      : '/clarifications'
                  }
                  className="btn-secondary"
                >
                  <MessageCircleQuestion className="h-4 w-4 text-violet-600" />
                  Clarifications ({kpis.pending_clarifications ?? 0})
                </Link>
              </>
            )}
          </div>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          <span>{error}</span>
          <button type="button" onClick={() => loadStats(false)} className="btn-secondary text-xs py-1.5 self-start">
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        </div>
      )}

      {/* 2. Innovative Asymmetric Bento Grid KPIs */}
      <section aria-label="Workspace Key Metrics" className="grid grid-cols-1 md:grid-cols-12 gap-4">
        {/* Large Bento Card: Total Projects + Active + Completed */}
        <Link
          to="/projects"
          className="md:col-span-5 saas-card relative overflow-hidden p-5 sm:p-6 hover:-translate-y-0.5 hover:border-violet-300 hover:shadow-elevated group flex flex-col justify-between"
        >
          <div className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-[#7c3aed] to-[#c026d3]" />
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-violet-700">Total Projects</span>
              <div className="mt-2 flex items-baseline gap-3">
                <span className="text-4xl font-extrabold text-slate-900 group-hover:text-violet-700 transition-colors">
                  {totalProjects}
                </span>
                <span className="text-xs font-semibold text-slate-500">assigned total</span>
              </div>
            </div>
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-violet-50 text-violet-600">
              <FolderKanban className="h-6 w-6" />
            </div>
          </div>

          <div className="mt-5 space-y-2.5">
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-violet-50 px-2.5 py-1 font-semibold text-violet-800">
                <Activity className="h-3.5 w-3.5 text-violet-600" />
                Active Projects: <strong>{activeProjectsCount}</strong>
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-800">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                Completed Projects: <strong>{completedProjects}</strong>
              </span>
            </div>
            <div className="h-2 w-full rounded-full bg-violet-100 overflow-hidden">
              <div
                className="h-full rounded-full bg-gradient-to-r from-[#7c3aed] to-emerald-500 transition-all duration-500"
                style={{ width: `${completionPercentage}%` }}
              />
            </div>
          </div>
        </Link>

        {/* Medium Bento Card: Pending Actions */}
        <button
          type="button"
          onClick={handlePendingActionsCardClick}
          className="md:col-span-4 saas-card relative overflow-hidden p-5 sm:p-6 hover:-translate-y-0.5 hover:border-amber-300 hover:shadow-elevated group flex flex-col justify-between text-left"
        >
          <div className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-amber-500 to-orange-500" />
          <div className="flex items-start justify-between gap-3 w-full">
            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-amber-700">Pending Actions</span>
              <div className="mt-2 flex items-baseline gap-2.5">
                <span className="text-4xl font-extrabold text-slate-900">{pendingActionsTotal}</span>
                <span className="text-xs font-medium text-slate-500">
                  across {pendingActions.length} queue{pendingActions.length === 1 ? '' : 's'}
                </span>
              </div>
            </div>
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-50 text-amber-600">
              <Clock className="h-6 w-6" />
            </div>
          </div>

          <div className="mt-4 flex flex-wrap gap-1.5 text-[11px]">
            {pendingActions.length === 0 ? (
              <span className="rounded-full bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-700">
                All actions clear
              </span>
            ) : (
              pendingActions.slice(0, 3).map((pa) => (
                <span
                  key={pa.key}
                  className="rounded-full bg-lavender-50 border border-violet-100 px-2.5 py-0.5 font-semibold text-slate-700"
                >
                  {pa.count} {pa.title.split(' ')[0]}
                </span>
              ))
            )}
          </div>
        </button>

        {/* Right Compact Bento Stack: Unread Notifications + Upcoming Deadlines */}
        <div className="md:col-span-3 flex flex-col gap-4">
          <Link
            to="/notifications"
            className="saas-card flex-1 p-4 hover:-translate-y-0.5 hover:border-violet-300 hover:shadow-elevated flex items-center justify-between gap-3"
          >
            <div>
              <div className="text-[11px] font-bold uppercase tracking-wider text-purple-700">
                Unread Notifications
              </div>
              <div className="mt-1 text-2xl font-extrabold text-slate-900">
                {kpis.unread_notifications ?? 0}
              </div>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-fuchsia-50 text-purple-600 shrink-0">
              <Bell className="h-5 w-5" />
            </div>
          </Link>

          <Link
            to="/projects"
            className="saas-card flex-1 p-4 hover:-translate-y-0.5 hover:border-violet-300 hover:shadow-elevated flex items-center justify-between gap-3"
          >
            <div className="min-w-0">
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Upcoming Deadlines
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold text-slate-900">
                  {upcomingDeadlinesInfo.totalScheduled}
                </span>
                <span className="text-[11px] text-slate-500 truncate">
                  {upcomingDeadlinesInfo.soonest
                    ? `Next: ${formatDate(upcomingDeadlinesInfo.soonest.deadline)}`
                    : 'No deadlines set'}
                </span>
              </div>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-50 text-violet-600 shrink-0">
              <CalendarClock className="h-5 w-5" />
            </div>
          </Link>
        </div>
      </section>

      {/* 3. AI Intelligence Panel + Notifications Panel */}
      <div className="grid lg:grid-cols-12 gap-6 items-stretch">
        <div className="lg:col-span-7 flex flex-col">
          <AIIntelligencePanel projects={recentProjects} isFreelancer={isFreelancer} />
        </div>

        {/* Notifications Panel */}
        <section
          aria-labelledby="dashboard-notifications-heading"
          className="lg:col-span-5 saas-card p-5 sm:p-6 flex flex-col justify-between"
        >
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-violet-600" />
                <h2 id="dashboard-notifications-heading" className="text-base font-bold text-slate-900">
                  Notifications
                </h2>
                <span className="rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-bold text-violet-700">
                  {kpis.unread_notifications ?? 0} unread
                </span>
              </div>
              <div className="flex items-center gap-3">
                {(kpis.unread_notifications ?? 0) > 0 && (
                  <button
                    type="button"
                    onClick={handleMarkAllNotificationsRead}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-violet-700 transition"
                  >
                    <CheckCheck className="h-3.5 w-3.5" />
                    Mark all read
                  </button>
                )}
                <Link
                  to="/notifications"
                  className="text-xs font-semibold text-violet-600 hover:underline inline-flex items-center gap-1"
                >
                  View all <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            {recentNotifications.length === 0 ? (
              <EmptyState
                compact
                icon={Bell}
                title="No notifications yet"
                description="Unread messages, new proposals, pending approvals, and scope updates will appear here."
              />
            ) : (
              <div className="space-y-2.5">
                {recentNotifications.map((n) => {
                  const meta = getNotificationMeta(n)
                  const CategoryIcon = meta.icon
                  return (
                    <button
                      key={n.id}
                      type="button"
                      onClick={() => handleOpenNotification(n)}
                      className={`w-full text-left rounded-xl border p-3 text-xs transition-all hover:border-violet-300 ${
                        !n.is_read
                          ? 'border-l-4 border-l-violet-600 border-violet-200 bg-violet-50/45'
                          : 'border-slate-200 bg-white opacity-90 hover:opacity-100'
                      }`}
                    >
                      <div className="flex items-start gap-2.5">
                        <div
                          className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${meta.iconClass}`}
                        >
                          <CategoryIcon className="h-3.5 w-3.5" />
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span
                              className={`inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${meta.badgeClass}`}
                            >
                              {meta.label}
                            </span>
                            {!n.is_read ? (
                              <span className="inline-flex items-center gap-1 text-[10px] font-bold text-violet-700">
                                <span className="h-1.5 w-1.5 rounded-full bg-violet-600" />
                                Unread
                              </span>
                            ) : (
                              <span className="text-[10px] font-medium text-slate-400">Read</span>
                            )}
                          </div>
                          <p className="mt-1 font-bold text-slate-900">{n.title}</p>
                          <p className="mt-0.5 text-slate-600 line-clamp-2">{n.message}</p>
                          {n.created_at && (
                            <p className="mt-1 text-[10px] text-slate-400">{formatDateTime(n.created_at)}</p>
                          )}
                        </div>
                      </div>
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        </section>
      </div>

      {/* 4. Pending Actions Detail Section */}
      <section
        id="pending-actions-section"
        aria-labelledby="pending-actions-heading"
        className="saas-card p-5 sm:p-6 space-y-4 scroll-mt-20"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
              <Clock className="h-4 w-4" />
            </div>
            <div>
              <h2 id="pending-actions-heading" className="text-base font-bold text-slate-900">
                Pending Actions
              </h2>
              <p className="text-xs text-slate-500">
                {isFreelancer
                  ? 'Client requests, proposal updates, and pending responses'
                  : 'Scope approvals, clarifications, and items awaiting your sign-off'}
              </p>
            </div>
          </div>
          {pendingActions.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
              <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-bold text-amber-800">
                {pendingActionsTotal} pending {pendingActionsTotal === 1 ? 'item' : 'items'}
              </span>
              <span className="rounded-full bg-violet-100 px-3 py-1 text-xs font-bold text-violet-800">
                {pendingActions.length} action {pendingActions.length === 1 ? 'area' : 'areas'} pending
              </span>
            </div>
          )}
        </div>

        {pendingActions.length === 0 ? (
          <EmptyState
            compact
            icon={CheckCircle2}
            title="No pending actions right now"
            description={
              isFreelancer
                ? 'You have no unanswered requests, pending clarifications, or unread messages awaiting action.'
                : 'No scope reviews, feature approvals, or clarification questions are waiting on you.'
            }
            action={
              <Link to={isFreelancer ? '/projects' : '/find-freelancers'} className="btn-secondary text-xs">
                {isFreelancer ? 'View Active Projects' : 'Find Freelancers'}
              </Link>
            }
          />
        ) : (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {pendingActions.map((item) => {
              const Icon = item.icon
              return (
                <Link
                  key={item.key}
                  to={item.to}
                  className={`flex flex-col justify-between rounded-xl border p-4 transition-all duration-150 hover:-translate-y-0.5 hover:shadow-card ${item.tone}`}
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div className={`flex h-8 w-8 items-center justify-center rounded-lg ${item.iconTone}`}>
                        <Icon className="h-4 w-4" />
                      </div>
                      <div className="flex items-center gap-1.5">
                        <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-extrabold text-slate-900 border border-violet-100 shadow-sm">
                          {item.count}
                        </span>
                        <StatusBadge status={item.badgeStatus} />
                      </div>
                    </div>
                    <h3 className="mt-3 text-sm font-bold text-slate-900">{item.title}</h3>
                    <p className="mt-1 text-xs text-slate-600 leading-relaxed">{item.detail}</p>
                  </div>
                  <span className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-violet-700">
                    {item.cta} <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </Link>
              )
            })}
          </div>
        )}
      </section>

      {/* 5. Project Command Center: Active Projects */}
      <section aria-labelledby="active-projects-heading" className="saas-card p-5 sm:p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
              <FolderKanban className="h-4 w-4" />
            </div>
            <div>
              <h2 id="active-projects-heading" className="text-base font-bold text-slate-900">
                Active Projects · Project Command Center
              </h2>
              <p className="text-xs text-slate-500">
                {isFreelancer
                  ? 'Assigned client engagements, deliverables progress, upcoming deadlines, and budget status'
                  : 'Live project status, assigned freelancers, upcoming milestones, and scope budgets'}
              </p>
            </div>
          </div>
          <Link
            to="/projects"
            className="text-xs font-semibold text-violet-600 hover:underline inline-flex items-center gap-1 shrink-0"
          >
            View all <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {recentProjects.length === 0 ? (
          <EmptyState
            compact
            icon={FolderKanban}
            title="No projects yet"
            description={
              isFreelancer
                ? 'Start managing your projects by accepting an incoming client project request.'
                : 'Start managing your projects by creating your first project.'
            }
            action={
              <Link
                to={isFreelancer ? '/freelancer/requests' : '/find-freelancers'}
                className="btn-primary text-xs"
              >
                <Plus className="h-4 w-4" />
                {isFreelancer ? 'View Incoming Requests' : 'Create Your First Project'}
              </Link>
            }
          />
        ) : (
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
            {recentProjects.map((p) => {
              const delivTotal = p.deliverables_total ?? 0
              const delivDone = p.deliverables_completed ?? 0
              const delivPct = delivTotal > 0 ? Math.round((delivDone / delivTotal) * 100) : 0
              const orig = Number(p.original_budget ?? p.budget ?? 0)
              const curr = Number(p.budget ?? 0)
              const teamMembers = [
                p.client_name ? { name: p.client_name, role: 'Client' } : null,
                p.freelancer_name ? { name: p.freelancer_name, role: 'Freelancer' } : null,
              ].filter(Boolean)

              return (
                <div
                  key={p.id}
                  className="flex flex-col justify-between rounded-2xl border border-violet-100 bg-white p-5 transition-all duration-200 hover:-translate-y-0.5 hover:border-violet-300 hover:shadow-elevated"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-base font-bold text-slate-900 line-clamp-1">{p.name}</h3>
                      <StatusBadge status={p.status} />
                    </div>
                    <p className="mt-1.5 text-xs text-slate-600 line-clamp-2 min-h-[2rem]">
                      {p.description || 'Project workspace active with scope tracking and deliverables.'}
                    </p>

                    {/* Budget Status & Upcoming Milestone/Deadline */}
                    <div className="mt-3 rounded-xl bg-lavender-50/75 border border-violet-100/80 p-3 space-y-1.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1 text-slate-500">
                          <Wallet className="h-3.5 w-3.5 text-violet-500" />
                          Budget Status
                        </span>
                        <span className="font-bold text-slate-900">
                          {formatCurrency(curr, p.currency)}
                          {orig > 0 && curr !== orig && (
                            <span className="ml-1 text-[10px] font-semibold text-violet-700">
                              ({curr > orig ? '+' : ''}{formatCurrency(curr - orig, p.currency)})
                            </span>
                          )}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1 text-slate-500">
                          <Calendar className="h-3.5 w-3.5 text-violet-500" />
                          Upcoming Milestone
                        </span>
                        <span className="font-semibold text-slate-800">
                          {p.deadline ? formatDate(p.deadline) : 'Timeline open'}
                        </span>
                      </div>
                    </div>

                    {delivTotal > 0 && (
                      <div className="mt-3">
                        <div className="flex items-center justify-between text-[11px] text-slate-500 mb-1">
                          <span>Deliverables ({delivDone}/{delivTotal})</span>
                          <span className="font-bold text-violet-700">{delivPct}%</span>
                        </div>
                        <div className="h-2 w-full rounded-full bg-violet-100 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-[#7c3aed] to-[#c026d3] transition-all duration-500"
                            style={{ width: `${delivPct}%` }}
                          />
                        </div>
                      </div>
                    )}

                    {/* Client / Freelancer Team Members */}
                    {teamMembers.length > 0 && (
                      <div className="mt-3.5 flex flex-wrap items-center gap-2">
                        {teamMembers.map((tm) => (
                          <span
                            key={`${tm.role}-${tm.name}`}
                            className="inline-flex items-center gap-1.5 rounded-full bg-lavender-50 border border-violet-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700"
                          >
                            <span className="flex h-4 w-4 items-center justify-center rounded-full bg-violet-600 text-[9px] font-bold text-white">
                              {tm.name.charAt(0).toUpperCase()}
                            </span>
                            <span className="truncate max-w-[110px]">{tm.name}</span>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="mt-4 pt-3 border-t border-violet-50 flex items-center justify-between gap-2 text-xs">
                    <span className="rounded-lg bg-violet-50 px-2.5 py-1 text-[11px] font-semibold text-violet-700">
                      {p.current_version > 0 ? `Version ${p.current_version}` : 'Draft Scope'}
                    </span>
                    <Link
                      to={`/projects/${p.id}`}
                      className="btn-secondary text-xs py-1.5 px-3 border-violet-200 text-violet-700 hover:bg-violet-600 hover:text-white hover:border-violet-600"
                    >
                      View Details
                    </Link>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* 6. Beautiful Analytics: Completion, Budget Overview & Proposals */}
      <section aria-labelledby="project-overview-heading" className="saas-card p-5 sm:p-6 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 id="project-overview-heading" className="text-base font-bold text-slate-900">
              Project Overview Analytics
            </h2>
            <p className="text-xs text-slate-500">
              Completion percentage, initial vs. current budgets, and proposal outcomes
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-violet-100 bg-lavender-50 px-4 py-2">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wide text-violet-700">
                Completion Rate
              </div>
              <div className="text-lg font-extrabold text-slate-900">{completionPercentage}%</div>
            </div>
            <div className="h-8 w-px bg-violet-200 hidden sm:block" />
            <div className="flex items-center gap-3 text-xs">
              <div>
                <span className="font-bold text-emerald-700">{completedProjects}</span>{' '}
                <span className="text-slate-500">Completed</span>
              </div>
              <div>
                <span className="font-bold text-violet-700">{inProgressProjects}</span>{' '}
                <span className="text-slate-500">In Progress</span>
              </div>
              <div>
                <span className="font-bold text-amber-700">{pendingProjects}</span>{' '}
                <span className="text-slate-500">Pending</span>
              </div>
            </div>
          </div>
        </div>

        <div className="grid lg:grid-cols-3 gap-5">
          {/* Chart 1: Project Status Distribution */}
          <div className="rounded-xl border border-violet-100 bg-lavender-50/40 p-4">
            <h3 className="text-sm font-bold text-slate-900 mb-0.5">Project Status Distribution</h3>
            <p className="text-xs text-slate-500 mb-3">Projects by current stage</p>
            <div className="h-52">
              {!hasProjectChartData ? (
                <EmptyState
                  compact
                  icon={FolderKanban}
                  title="No project analytics yet"
                  description="Lifecycle charts appear once your first project is active."
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={charts.project_status || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e9e2ff" />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Bar dataKey="count" name="Projects" radius={[6, 6, 0, 0]} fill="#7c3aed" />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          {/* Chart 2: Budget Overview (Initial vs Official Current Budget) */}
          <div className="rounded-xl border border-violet-100 bg-lavender-50/40 p-4">
            <h3 className="text-sm font-bold text-slate-900 mb-0.5">Budget Overview</h3>
            <p className="text-xs text-slate-500 mb-3">Initial vs. approved scope budget</p>
            <div className="h-52">
              {budgetChartData.length === 0 ? (
                <EmptyState
                  compact
                  icon={Wallet}
                  title="No budget metrics yet"
                  description="Assigned project budgets appear here for comparison."
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={budgetChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e9e2ff" />
                    <XAxis dataKey="name" tick={{ fontSize: 10, fill: '#64748b' }} />
                    <YAxis tick={{ fontSize: 10, fill: '#64748b' }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="Initial" radius={[5, 5, 0, 0]} fill="#c4b5fd" />
                    <Bar dataKey="Current" radius={[5, 5, 0, 0]} fill="#7c3aed" />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          {/* Chart 3: Feature Proposal Outcomes */}
          <div className="rounded-xl border border-violet-100 bg-lavender-50/40 p-4">
            <h3 className="text-sm font-bold text-slate-900 mb-0.5">Proposal &amp; Scope Outcomes</h3>
            <p className="text-xs text-slate-500 mb-3">Approval breakdown across projects</p>
            <div className="h-52">
              {!hasProposalChartData ? (
                <EmptyState
                  compact
                  icon={ClipboardList}
                  title="No proposals received"
                  description="Proposal approval outcomes appear here once submitted."
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={(charts.proposal_status || []).filter((x) => x.count > 0)}
                      dataKey="count"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={42}
                      outerRadius={72}
                      paddingAngle={4}
                    >
                      {(charts.proposal_status || [])
                        .filter((x) => x.count > 0)
                        .map((entry, idx) => (
                          <Cell key={entry.name} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                        ))}
                    </Pie>
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                  </PieChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* 7. Communication & Requests Grid (Messages, Ideas, Requests) */}
      <div className="grid lg:grid-cols-3 gap-6">
        <div className="saas-card p-5">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <MessageSquare className="h-4 w-4 text-violet-600" />
              <h2 className="text-base font-bold text-slate-900">Messages</h2>
              {(kpis.unread_messages ?? 0) > 0 && (
                <span className="rounded-full bg-violet-600 px-2 py-0.5 text-[11px] font-bold text-white">
                  {kpis.unread_messages} unread
                </span>
              )}
            </div>
            <Link to="/messages" className="text-xs font-semibold text-violet-600 hover:underline inline-flex items-center gap-1">
              Open <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {!data?.recent_messages?.length ? (
            <EmptyState
              compact
              icon={MessageSquare}
              title="No messages yet"
              description={`Conversations with your ${isFreelancer ? 'client' : 'freelancer'} appear here.`}
              action={
                <Link to="/messages" className="btn-secondary text-xs">
                  Open Messages
                </Link>
              }
            />
          ) : (
            <div className="divide-y divide-violet-50">
              {data.recent_messages.map((m) => (
                <Link
                  key={m.id}
                  to={`/projects/${m.project_id}/messages`}
                  className={`block py-2.5 px-2.5 -mx-2 rounded-xl hover:bg-violet-50/50 transition text-xs ${
                    !m.is_read_by_me && m.sender_id !== user?.id ? 'bg-violet-50/60 border-l-2 border-l-violet-600' : ''
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900 truncate">
                      {m.sender_name}{' '}
                      <span className="font-normal text-slate-500">({m.project_name})</span>
                    </span>
                    <span className="text-[10px] text-slate-400 shrink-0">{formatDateTime(m.created_at)}</span>
                  </div>
                  <p className="mt-0.5 text-slate-600 truncate">
                    {m.content || `${m.attachments?.length || 0} attachment(s)`}
                  </p>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="saas-card p-5">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <Lightbulb className="h-4 w-4 text-amber-500" />
              <h2 className="text-base font-bold text-slate-900">Idea Suggestions</h2>
              {(kpis.pending_ideas ?? 0) > 0 && (
                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-bold text-amber-800">
                  {kpis.pending_ideas} pending
                </span>
              )}
            </div>
            <Link to="/ideas" className="text-xs font-semibold text-violet-600 hover:underline inline-flex items-center gap-1">
              View All <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {!data?.recent_ideas?.length ? (
            <EmptyState
              compact
              icon={Lightbulb}
              title="No idea suggestions yet"
              description="Share new feature ideas directly inside your projects."
              action={
                <Link to="/ideas" className="btn-secondary text-xs">
                  Go to Ideas
                </Link>
              }
            />
          ) : (
            <div className="divide-y divide-violet-50">
              {data.recent_ideas.map((idea) => (
                <Link
                  key={idea.id}
                  to={`/projects/${idea.project_id}/ideas`}
                  className="block py-2.5 px-2 -mx-2 rounded-xl hover:bg-violet-50/50 transition text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900 truncate">{idea.title}</span>
                    <StatusBadge status={idea.status} />
                  </div>
                  <p className="mt-0.5 text-slate-500 truncate">
                    {idea.project_name} · by {idea.submitted_by_name}
                  </p>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="saas-card p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-base font-bold text-slate-900">
              {isFreelancer ? 'Incoming Requests' : 'Recent Project Requests'}
            </h2>
            <Link
              to={isFreelancer ? '/freelancer/requests' : '/client/requests'}
              className="text-xs font-semibold text-violet-600 hover:underline inline-flex items-center gap-1"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {recentRequests.length === 0 ? (
            <EmptyState
              compact
              icon={isFreelancer ? Inbox : Send}
              title="No project requests yet"
              description={
                isFreelancer
                  ? 'Client requests sent directly to you appear here.'
                  : 'Send a request to any freelancer to begin.'
              }
              action={
                <Link
                  to={isFreelancer ? '/freelancer/requests' : '/find-freelancers'}
                  className="btn-secondary text-xs"
                >
                  {isFreelancer ? 'View Inbox' : 'Find Freelancers'}
                </Link>
              }
            />
          ) : (
            <div className="divide-y divide-violet-50">
              {recentRequests.map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-2 py-2.5 text-xs">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-bold text-slate-900 truncate">{r.project_title}</span>
                      <StatusBadge status={r.status} />
                    </div>
                    <p className="mt-0.5 text-slate-500 truncate">
                      {isFreelancer ? r.client_name : r.freelancer_name} ·{' '}
                      {formatCurrency(
                        r.current_project_budget != null ? r.current_project_budget : r.budget,
                        r.currency
                      )}
                    </p>
                  </div>
                  <Link
                    to={r.project_id ? `/projects/${r.project_id}` : isFreelancer ? '/freelancer/requests' : '/client/requests'}
                    className="font-semibold text-violet-600 hover:underline shrink-0"
                  >
                    Open →
                  </Link>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* 8. Live Activity Timeline */}
      <section aria-labelledby="activity-timeline-heading" className="saas-card p-5 sm:p-6">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-violet-600" />
            <h2 id="activity-timeline-heading" className="text-base font-bold text-slate-900">
              Live Activity Timeline
            </h2>
          </div>
          <Link to="/audit-trail" className="text-xs font-semibold text-violet-600 hover:underline inline-flex items-center gap-1">
            Full Audit Trail <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {!data?.recent_activities?.length ? (
          <EmptyState
            compact
            icon={Activity}
            title="No project activity logged yet"
            description="Scope approvals, feature proposals, budget updates, and messages are tracked chronologically here."
          />
        ) : (
          <ol className="relative ml-3 border-l-2 border-violet-100 space-y-4 pl-6">
            {data.recent_activities.map((a) => {
              const meta = getTimelineMeta(a.action)
              const TimelineIcon = meta.icon
              return (
                <li key={a.id} className="relative">
                  <span
                    className={`absolute -left-[35px] top-0.5 flex h-6 w-6 items-center justify-center rounded-full border ${meta.tone}`}
                  >
                    <TimelineIcon className="h-3 w-3" />
                  </span>
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-xs">
                    <div>
                      <span className="font-bold text-slate-900">{a.project_name}</span>
                      <span className="mx-1.5 text-slate-300">·</span>
                      <span className="text-slate-700">{a.summary}</span>
                    </div>
                    <span className="text-[11px] text-slate-400 shrink-0">
                      {a.actor_name} · {formatDateTime(a.created_at)}
                    </span>
                  </div>
                </li>
              )
            })}
          </ol>
        )}
      </section>
    </div>
  )
}
