import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  Calculator,
  CalendarClock,
  Cpu,
  FileWarning,
  GitBranch,
  ShieldAlert,
  Sparkles,
  Wallet,
} from 'lucide-react'
import { estimationsAPI, risksAPI } from '../../services/api'
import { useWebSocket } from '../../context/WebSocketContext'
import StatusBadge from '../common/StatusBadge'
import { formatCurrency } from '../../utils/formatters'

const AI_PANEL_CACHE_TTL_MS = 30000
const aiPanelCache = new Map()

function getDaysRemaining(deadlineStr) {
  if (!deadlineStr) return null
  const target = new Date(deadlineStr)
  if (Number.isNaN(target.getTime())) return null
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  target.setHours(0, 0, 0, 0)
  return Math.round((target.getTime() - today.getTime()) / 86400000)
}

export default function AIIntelligencePanel({ projects = [], isFreelancer }) {
  const ws = useWebSocket()
  const [selectedPid, setSelectedPid] = useState('')
  const [riskData, setRiskData] = useState(null)
  const [estimateData, setEstimateData] = useState(null)
  const [loadingAI, setLoadingAI] = useState(false)
  const [refreshTick, setRefreshTick] = useState(0)

  useEffect(() => {
    if (!projects.length) {
      setSelectedPid('')
      setRiskData(null)
      setEstimateData(null)
      return
    }
    setSelectedPid((prev) => (prev && projects.some((p) => p.id === prev) ? prev : projects[0].id))
  }, [projects])

  const activeProject = projects.find((p) => p.id === selectedPid) || projects[0] || null

  useEffect(() => {
    if (!ws || !activeProject?.id) return undefined
    return ws.subscribe((evt) => {
      if (evt?.project_id === activeProject.id) {
        aiPanelCache.delete(activeProject.id)
        setRefreshTick((t) => t + 1)
      }
    })
  }, [ws, activeProject?.id])

  useEffect(() => {
    if (!activeProject?.id) return
    let cancelled = false
    const pid = activeProject.id
    const cached = aiPanelCache.get(pid)
    if (cached && Date.now() - cached.ts < AI_PANEL_CACHE_TTL_MS) {
      setRiskData(cached.riskData)
      setEstimateData(cached.estimateData)
      setLoadingAI(false)
      return undefined
    }
    setLoadingAI(true)

    const fetchRisk =
      typeof risksAPI?.latest === 'function'
        ? risksAPI.latest(pid).catch(() => null)
        : Promise.resolve(null)
    const fetchEstimate =
      typeof estimationsAPI?.latest === 'function'
        ? estimationsAPI.latest(pid).catch(() => null)
        : Promise.resolve(null)

    Promise.all([fetchRisk, fetchEstimate])
      .then(([riskRes, estRes]) => {
        if (!cancelled) {
          const nextRisk = riskRes || null
          const nextEst = estRes || null
          aiPanelCache.set(pid, { riskData: nextRisk, estimateData: nextEst, ts: Date.now() })
          setRiskData(nextRisk)
          setEstimateData(nextEst)
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingAI(false)
      })

    return () => {
      cancelled = true
    }
  }, [activeProject?.id, refreshTick])

  if (!activeProject) {
    return (
      <section
        aria-labelledby="ai-intelligence-heading"
        className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#1b0d3d] via-[#281459] to-[#3b1c7a] p-6 text-white shadow-elevated flex flex-col justify-between"
      >
        <div className="pointer-events-none absolute -right-14 -top-14 h-44 w-44 rounded-full bg-fuchsia-500/20 blur-3xl" />
        <div>
          <div className="inline-flex items-center gap-2 rounded-full bg-white/10 border border-white/15 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-violet-200">
            <Sparkles className="h-3.5 w-3.5 text-fuchsia-300" />
            AI Intelligence Panel
          </div>
          <h2 id="ai-intelligence-heading" className="mt-3 text-xl font-extrabold text-white">
            No AI project insights yet
          </h2>
          <p className="mt-2 text-xs sm:text-sm text-violet-200/85 leading-relaxed max-w-lg">
            Once you have an assigned project, BriefReady surfaces real AI Budget Health, Deadline Risk scores, Missing Requirements, and Scope Change Impact right here.
          </p>
        </div>

        <div className="mt-6 flex flex-wrap gap-2.5">
          <Link
            to={isFreelancer ? '/freelancer/requests' : '/find-freelancers'}
            className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-bold text-[#22104a] shadow-sm hover:bg-violet-50 transition"
          >
            {isFreelancer ? 'View Incoming Requests' : 'Create Your First Project'}
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </section>
    )
  }

  const daysLeft = getDaysRemaining(activeProject.deadline)
  const origBudget = Number(activeProject.original_budget ?? activeProject.budget ?? 0)
  const currBudget = Number(activeProject.budget ?? 0)
  const budgetDelta = currBudget - origBudget
  const missingCount = Array.isArray(estimateData?.missing_requirements)
    ? estimateData.missing_requirements.length
    : null

  // Real recommended next action sourced strictly from AI engines or project state
  let nextActionText = 'Open Risk Engine or Budget Estimator to generate deeper AI diagnostics for this project.'
  let nextActionLink = `/projects/${activeProject.id}/risks`
  let nextActionLabel = 'Run AI Risk Scan'

  if (riskData?.recommendations?.length > 0) {
    const topRec = riskData.recommendations[0]
    nextActionText = typeof topRec === 'string' ? topRec : topRec.action || topRec.title || topRec.description || nextActionText
    nextActionLink = `/projects/${activeProject.id}/risks`
    nextActionLabel = 'Open Risk Engine'
  } else if (estimateData?.missing_requirements?.length > 0) {
    const topMissing = estimateData.missing_requirements[0]
    nextActionText = `Resolve missing specification: ${topMissing.requirement || topMissing.title || String(topMissing)}`
    nextActionLink = `/projects/${activeProject.id}/clarifications`
    nextActionLabel = 'Resolve in Clarifications'
  } else if (activeProject.initial_scope_status === 'pending_client_approval') {
    nextActionText = isFreelancer
      ? 'Initial Scope (v1.0) is awaiting client sign-off before active development.'
      : 'Review and confirm the shared Initial Scope Agreement (v1.0).'
    nextActionLink = isFreelancer ? `/projects/${activeProject.id}/brief` : `/projects/${activeProject.id}/portal`
    nextActionLabel = isFreelancer ? 'View Brief Status' : 'Review Initial Scope'
  } else if ((activeProject.pending_proposals_count ?? 0) > 0) {
    nextActionText = `${activeProject.pending_proposals_count} feature proposal(s) pending review & scope sign-off.`
    nextActionLink = isFreelancer ? `/projects/${activeProject.id}/proposals` : `/projects/${activeProject.id}/portal`
    nextActionLabel = isFreelancer ? 'Manage Proposals' : 'Review Proposals'
  } else if (!activeProject.has_brief && isFreelancer) {
    nextActionText = 'Generate an AI Project Brief to structure requirements, quotes, and deliverables.'
    nextActionLink = `/projects/${activeProject.id}/brief-generator`
    nextActionLabel = 'Generate AI Brief'
  } else if ((activeProject.pending_clarifications_count ?? 0) > 0) {
    nextActionText = `${activeProject.pending_clarifications_count} open clarification question(s) need response.`
    nextActionLink = `/projects/${activeProject.id}/clarifications`
    nextActionLabel = 'Open Clarifications'
  }

  return (
    <section
      aria-labelledby="ai-intelligence-heading"
      className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#1b0d3d] via-[#271357] to-[#391b76] p-5 sm:p-6 text-white shadow-elevated"
    >
      <div className="pointer-events-none absolute -right-16 -top-16 h-52 w-52 rounded-full bg-fuchsia-500/20 blur-3xl" />
      <div className="pointer-events-none absolute -left-10 bottom-0 h-36 w-36 rounded-full bg-violet-400/15 blur-2xl" />

      <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-white/10 border border-white/15 px-3 py-0.5 text-[10px] font-bold uppercase tracking-widest text-violet-200">
            <Cpu className="h-3 w-3 text-fuchsia-300" />
            AI Intelligence Command
          </div>
          <h2 id="ai-intelligence-heading" className="mt-1.5 text-lg font-extrabold text-white">
            Live Project Health &amp; Scope Signals
          </h2>
        </div>

        {projects.length > 1 ? (
          <select
            aria-label="Select project for AI insights"
            value={activeProject.id}
            onChange={(e) => setSelectedPid(e.target.value)}
            className="rounded-xl border border-white/20 bg-white/10 px-3 py-1.5 text-xs font-semibold text-white focus:outline-none focus:ring-2 focus:ring-violet-400 [&>option]:text-slate-900"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        ) : (
          <span className="rounded-xl border border-white/15 bg-white/10 px-3 py-1 text-xs font-semibold text-violet-100">
            {activeProject.name}
          </span>
        )}
      </div>

      {loadingAI ? (
        <div className="relative z-10 grid sm:grid-cols-2 gap-3 animate-pulse">
          {[1, 2, 3, 4].map((idx) => (
            <div key={idx} className="h-24 rounded-2xl bg-white/10 border border-white/10" />
          ))}
        </div>
      ) : (
        <div className="relative z-10 space-y-3.5">
          <div className="grid sm:grid-cols-2 gap-3">
            {/* 1. Budget Health */}
            <div className="rounded-2xl border border-white/15 bg-white/10 backdrop-blur-sm p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-violet-200">
                  <Wallet className="h-3.5 w-3.5 text-fuchsia-300" />
                  Budget Health
                </span>
                {estimateData?.budget_variance_status ? (
                  <StatusBadge status={estimateData.budget_variance_status} />
                ) : (
                  <span className="rounded-full bg-white/15 px-2 py-0.5 text-[10px] font-semibold text-violet-100">
                    {budgetDelta > 0 ? `+${formatCurrency(budgetDelta, activeProject.currency)} scope` : 'On Baseline'}
                  </span>
                )}
              </div>
              <div className="mt-2 text-sm font-bold text-white">
                {estimateData?.estimated_cost_min != null && estimateData?.estimated_cost_max != null
                  ? `Est: ${formatCurrency(estimateData.estimated_cost_min, activeProject.currency)} – ${formatCurrency(estimateData.estimated_cost_max, activeProject.currency)}`
                  : `Official: ${formatCurrency(currBudget, activeProject.currency)}`}
              </div>
              <p className="mt-0.5 text-[11px] text-violet-200/80 line-clamp-1">
                {estimateData
                  ? `${estimateData.overall_complexity || 'Medium'} complexity · ${estimateData.total_estimated_hours || 0} hrs`
                  : 'Run Budget Estimator for variance breakdown'}
              </p>
            </div>

            {/* 2. Deadline Risk */}
            <div className="rounded-2xl border border-white/15 bg-white/10 backdrop-blur-sm p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-violet-200">
                  <CalendarClock className="h-3.5 w-3.5 text-amber-300" />
                  Deadline Risk
                </span>
                {riskData?.risk_level ? (
                  <StatusBadge status={riskData.risk_level} />
                ) : daysLeft !== null ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      daysLeft < 0
                        ? 'bg-rose-500/80 text-white'
                        : daysLeft <= 7
                        ? 'bg-amber-400/90 text-slate-900'
                        : 'bg-emerald-400/80 text-slate-900'
                    }`}
                  >
                    {daysLeft < 0 ? `${Math.abs(daysLeft)}d overdue` : `${daysLeft}d left`}
                  </span>
                ) : (
                  <span className="text-[10px] text-violet-200">No deadline</span>
                )}
              </div>
              <div className="mt-2 text-sm font-bold text-white">
                {riskData
                  ? `Overall Risk: ${Math.round(riskData.overall_score ?? 0)}/100`
                  : activeProject.deadline
                  ? `Target: ${activeProject.deadline}`
                  : 'Timeline Not Set'}
              </div>
              <p className="mt-0.5 text-[11px] text-violet-200/80 line-clamp-1">
                {riskData?.summary || 'Run AI Risk Engine to evaluate schedule threats'}
              </p>
            </div>

            {/* 3. Scope Change Impact */}
            <div className="rounded-2xl border border-white/15 bg-white/10 backdrop-blur-sm p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-violet-200">
                  <GitBranch className="h-3.5 w-3.5 text-violet-300" />
                  Scope Change Impact
                </span>
                <span className="rounded-full bg-white/15 px-2 py-0.5 text-[10px] font-bold text-white">
                  {activeProject.current_version > 0 ? `v${activeProject.current_version}` : 'Draft'}
                </span>
              </div>
              <div className="mt-2 text-sm font-bold text-white">
                {budgetDelta > 0
                  ? `+${formatCurrency(budgetDelta, activeProject.currency)} approved change`
                  : 'Original Baseline Intact'}
              </div>
              <p className="mt-0.5 text-[11px] text-violet-200/80">
                {(activeProject.pending_proposals_count ?? 0) > 0
                  ? `${activeProject.pending_proposals_count} proposal(s) awaiting decision`
                  : 'No unapproved scope drift pending'}
              </p>
            </div>

            {/* 4. Missing Requirements */}
            <div className="rounded-2xl border border-white/15 bg-white/10 backdrop-blur-sm p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-violet-200">
                  <FileWarning className="h-3.5 w-3.5 text-cyan-300" />
                  Missing Requirements
                </span>
                <span className="rounded-full bg-white/15 px-2 py-0.5 text-[10px] font-bold text-white">
                  {missingCount !== null
                    ? `${missingCount} detected`
                    : `${activeProject.pending_clarifications_count ?? 0} open`}
                </span>
              </div>
              <div className="mt-2 text-sm font-bold text-white truncate">
                {missingCount !== null
                  ? missingCount === 0
                    ? 'Requirements Complete'
                    : estimateData.missing_requirements[0]?.requirement || `${missingCount} Missing Items`
                  : activeProject.has_brief
                  ? (activeProject.pending_clarifications_count ?? 0) > 0
                    ? 'Clarifications Pending'
                    : 'Brief Tracked'
                  : 'Brief Not Generated Yet'}
              </div>
              <p className="mt-0.5 text-[11px] text-violet-200/80">
                {missingCount !== null && missingCount > 0
                  ? 'Detected by Budget & Effort Feasibility Engine'
                  : 'Checked against brief & clarification history'}
              </p>
            </div>
          </div>

          {/* Recommended Next Action */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl border border-violet-300/25 bg-white/10 px-4 py-3">
            <div className="flex items-start gap-2.5 min-w-0">
              {riskData?.overall_score >= 60 ? (
                <AlertTriangle className="h-4 w-4 text-amber-300 shrink-0 mt-0.5" />
              ) : (
                <Sparkles className="h-4 w-4 text-fuchsia-300 shrink-0 mt-0.5" />
              )}
              <div className="min-w-0">
                <div className="text-[10px] font-bold uppercase tracking-wider text-fuchsia-200">
                  Recommended Next Action
                </div>
                <p className="text-xs font-medium text-white line-clamp-2">{nextActionText}</p>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <Link
                to={`/projects/${activeProject.id}/estimator`}
                className="inline-flex items-center gap-1 rounded-xl border border-white/20 bg-white/10 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-white/20 transition"
              >
                <Calculator className="h-3.5 w-3.5" />
                Estimator
              </Link>
              <Link
                to={nextActionLink}
                className="inline-flex items-center gap-1 rounded-xl bg-white px-3 py-1.5 text-[11px] font-bold text-[#22104a] hover:bg-violet-50 transition"
              >
                <ShieldAlert className="h-3.5 w-3.5 text-violet-700" />
                {nextActionLabel}
              </Link>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
