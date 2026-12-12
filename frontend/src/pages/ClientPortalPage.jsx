import React, { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft,
  CheckCircle2,
  FileText,
  MessageSquare,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useAutoRefreshOnFocus } from '../hooks/useAutoRefreshOnFocus'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import { briefAPI, projectsAPI, proposalsAPI } from '../services/api'
import Modal from '../components/common/Modal'
import StatusBadge from '../components/common/StatusBadge'
import EmptyState from '../components/common/EmptyState'
import ScopeImpactCard from '../components/scope/ScopeImpactCard'
import { extractErrorMessage, formatCurrency, formatDate, formatDateTime } from '../utils/formatters'

export default function ClientPortalPage() {
  const { id: routeProjectId } = useParams()
  const [searchParams] = useSearchParams()
  const queryProjectId = searchParams.get('projectId') || ''
  const { user } = useAuth()
  const isClient = user?.role === 'client'

  const [projects, setProjects] = useState([])
  const [selectedProjectId, setSelectedProjectId] = useState(routeProjectId || queryProjectId || '')
  const [briefDoc, setBriefDoc] = useState(null)
  const [proposals, setProposals] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  const [decisionModal, setDecisionModal] = useState(null) // { proposal, decision }
  const [comments, setComments] = useState('')
  const [modalError, setModalError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const loadPortal = async (pidOverride) => {
    setLoading(true)
    setError('')
    try {
      const projList = await projectsAPI.list({ include_archived: false })
      setProjects(projList)
      const smartPendingProj =
        projList.find((p) => (p.pending_proposals_count || 0) > 0) ||
        projList.find((p) => p.initial_scope_status === 'pending_client_approval')
      const activePid =
        pidOverride ||
        routeProjectId ||
        queryProjectId ||
        selectedProjectId ||
        smartPendingProj?.id ||
        projList[0]?.id ||
        ''
      setSelectedProjectId(activePid)

      if (activePid) {
        const [propList, briefRes] = await Promise.all([
          proposalsAPI.listByProject(activePid),
          briefAPI.get(activePid).catch(() => null),
        ])
        setProposals(propList)
        setBriefDoc(briefRes)
      } else {
        setProposals([])
        setBriefDoc(null)
      }
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadPortal(routeProjectId)
  }, [routeProjectId])

  useAutoRefreshOnFocus(() => {
    loadPortal(selectedProjectId || routeProjectId)
  }, [selectedProjectId, routeProjectId])

  useRealtimeSync(selectedProjectId || routeProjectId || null, () => {
    loadPortal(selectedProjectId || routeProjectId)
  })

  const activeProject = projects.find((p) => p.id === selectedProjectId)

  const openDecisionModal = (proposal, decision) => {
    setComments('')
    setModalError('')
    setDecisionModal({ proposal, decision })
  }

  const handleConfirmDecision = async (e) => {
    e.preventDefault()
    if (!decisionModal || submitting) return
    if (decisionModal.decision === 'modification_requested' && !comments.trim()) {
      setModalError('Please provide comments explaining the requested modifications.')
      return
    }
    setSubmitting(true)
    setModalError('')
    setError('')
    setSuccessMsg('')
    try {
      await proposalsAPI.decide(decisionModal.proposal.project_id, decisionModal.proposal.id, {
        decision: decisionModal.decision,
        comments,
      })
      const actionLabel =
        decisionModal.decision === 'approved'
          ? 'Proposal approved! Official project scope, deliverables, budget, and deadline have been updated.'
          : decisionModal.decision === 'rejected'
          ? 'Proposal rejected. Official project scope remains unchanged.'
          : 'Modification request sent to the freelancer.'
      setSuccessMsg(actionLabel)
      setDecisionModal(null)
      await loadPortal(selectedProjectId)
    } catch (err) {
      setModalError(extractErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          {routeProjectId && (
            <Link
              to={`/projects/${routeProjectId}`}
              className="mb-1 inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-slate-900"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back to Project
            </Link>
          )}
          <h1 className="text-2xl font-bold text-slate-900">Client Approval Portal</h1>
          <p className="text-sm text-slate-500">
            Review the official project brief, evaluate proposed features with full cost/time impact, and record approval decisions.
          </p>
        </div>

        {!routeProjectId && projects.length > 0 && (
          <select
            value={selectedProjectId}
            onChange={(e) => {
              setSelectedProjectId(e.target.value)
              loadPortal(e.target.value)
            }}
            className="input-field sm:w-72"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        )}
      </div>

      {successMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-700">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex h-48 items-center justify-center">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-electric-600 border-t-transparent" />
        </div>
      ) : !activeProject ? (
        <EmptyState
          icon={ShieldCheck}
          title="No projects yet"
          description="Start a project with a freelancer to review official briefs and approve feature proposals here."
          action={
            isClient && (
              <Link to="/find-freelancers" className="btn-primary text-xs">
                Create Your First Project
              </Link>
            )
          }
        />
      ) : (
        <>
          {/* Official Brief & Project Baseline Summary */}
          <div className="saas-card p-6">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-100 pb-4 mb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-lg font-bold text-slate-900">{activeProject.name}</h2>
                  <span className="rounded-lg bg-navy-900 px-2.5 py-0.5 text-xs font-bold text-white">
                    {activeProject.current_version > 0 ? `Official Scope Version ${activeProject.current_version}` : 'Initial Scope Pending'}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  Freelancer: {activeProject.freelancer_name} · Official Budget:{' '}
                  <strong>{formatCurrency(activeProject.budget, activeProject.currency)}</strong> · Deadline:{' '}
                  <strong>{formatDate(activeProject.deadline)}</strong> ({activeProject.duration_days} days)
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                {isClient && activeProject.initial_scope_status === 'pending_client_approval' && (
                  <Link to={`/projects/${activeProject.id}/brief`} className="btn-primary text-xs">
                    <ShieldCheck className="h-4 w-4" />
                    Approve Initial Scope
                  </Link>
                )}
                <Link to={`/projects/${activeProject.id}/brief`} className="btn-secondary text-xs">
                  <FileText className="h-4 w-4" />
                  View Full Brief
                </Link>
                <Link to={`/projects/${activeProject.id}/comparison`} className="btn-secondary text-xs">
                  Original vs Updated
                </Link>
              </div>
            </div>

            {briefDoc ? (
              <div className="grid md:grid-cols-2 gap-4 text-xs">
                <div>
                  <h3 className="font-bold text-slate-800 mb-2">Original Project Brief Requirements (v1.0)</h3>
                  <ul className="space-y-1.5 text-slate-600">
                    {(briefDoc.original_snapshot?.confirmed_requirements || []).map((req, idx) => (
                      <li key={idx} className="rounded-lg bg-slate-50 px-3 py-2">
                        • {req}
                      </li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h3 className="font-bold text-slate-800 mb-2">Original Client Request</h3>
                  <div className="rounded-xl bg-slate-50 p-3.5 text-slate-700 leading-relaxed">
                    &ldquo;{briefDoc.raw_client_request}&rdquo;
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Project brief is not finalized yet.</p>
            )}
          </div>

          {/* Feature Proposals List */}
          <div className="space-y-4">
            <h2 className="text-lg font-bold text-slate-900">Feature Proposals</h2>
            {proposals.length === 0 ? (
              <EmptyState
                compact
                icon={ShieldCheck}
                title="No pending approvals yet"
                description="No additional feature proposals have been submitted for this project yet."
              />
            ) : (
              proposals.map((p) => (
                <div key={p.id} className="saas-card p-6 space-y-4">
                  <div className="flex flex-col md:flex-row md:items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-lg font-bold text-slate-900">{p.title}</h3>
                        <StatusBadge status={p.status} />
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        Proposed by {p.proposed_by_name} on {formatDateTime(p.created_at)}
                      </p>
                    </div>

                    {isClient && p.status === 'pending_approval' && (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => openDecisionModal(p, 'approved')}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 transition"
                        >
                          <CheckCircle2 className="h-4 w-4" />
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => openDecisionModal(p, 'modification_requested')}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-cyanbrand-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-cyanbrand-500 transition"
                        >
                          <RotateCcw className="h-4 w-4" />
                          Request Modification
                        </button>
                        <button
                          type="button"
                          onClick={() => openDecisionModal(p, 'rejected')}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-700 transition"
                        >
                          <XCircle className="h-4 w-4" />
                          Reject
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="grid md:grid-cols-3 gap-4 text-xs">
                    <div className="rounded-xl bg-slate-50 p-3.5">
                      <div className="font-bold text-slate-700 mb-1">Description</div>
                      <p className="text-slate-600">{p.description}</p>
                    </div>
                    <div className="rounded-xl bg-slate-50 p-3.5">
                      <div className="font-bold text-slate-700 mb-1">Why It&apos;s Out of Original Scope</div>
                      <p className="text-slate-600">{p.reason}</p>
                    </div>
                    <div className="rounded-xl bg-slate-50 p-3.5">
                      <div className="font-bold text-slate-700 mb-1">Client Benefits</div>
                      <p className="text-slate-600">{p.client_benefits}</p>
                    </div>
                  </div>

                  {p.additional_deliverables?.length > 0 && (
                    <div className="rounded-xl border border-slate-200/80 p-3.5 text-xs">
                      <div className="font-bold text-slate-800 mb-1.5">Additional Deliverables Included</div>
                      <ul className="space-y-1 text-slate-600">
                        {p.additional_deliverables.map((d, i) => (
                          <li key={i}>
                            • <strong>{d.title}</strong>
                            {d.description ? ` — ${d.description}` : ''}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <ScopeImpactCard impact={p.impact_analysis} />

                  {p.decided_at && (
                    <div className="flex items-start gap-2 rounded-xl bg-slate-50 border border-slate-200 px-4 py-3 text-xs text-slate-700">
                      <MessageSquare className="h-4 w-4 text-electric-600 shrink-0 mt-0.5" />
                      <div>
                        <span className="font-bold">
                          Decision recorded by {p.decided_by_name} on {formatDateTime(p.decided_at)}:
                        </span>{' '}
                        {p.client_comments || 'No comments provided.'}
                      </div>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </>
      )}

      {/* Decision Modal */}
      <Modal
        open={Boolean(decisionModal)}
        onClose={() => !submitting && setDecisionModal(null)}
        title={
          decisionModal?.decision === 'approved'
            ? `Approve "${decisionModal?.proposal?.title}"`
            : decisionModal?.decision === 'rejected'
            ? `Reject "${decisionModal?.proposal?.title}"`
            : `Request Modification for "${decisionModal?.proposal?.title}"`
        }
        subtitle={
          decisionModal?.decision === 'approved'
            ? 'Approving will immediately update the official scope, deliverables checklist, budget, and deadline.'
            : decisionModal?.decision === 'rejected'
            ? 'Rejecting keeps the official scope, budget, and deadline completely unchanged.'
            : 'Provide clear feedback so the freelancer can revise and resubmit.'
        }
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleConfirmDecision} className="space-y-4">
          {modalError && (
            <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700">
              {modalError}
            </div>
          )}
          <div>
            <label htmlFor="decision-comments" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Comments {decisionModal?.decision === 'modification_requested' ? '(Required)' : '(Optional)'}
            </label>
            <textarea
              id="decision-comments"
              rows={3}
              required={decisionModal?.decision === 'modification_requested'}
              value={comments}
              onChange={(e) => setComments(e.target.value)}
              placeholder="Add approval notes or requested changes..."
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2.5">
            <button type="button" onClick={() => setDecisionModal(null)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? 'Recording Decision...' : 'Confirm Decision'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
