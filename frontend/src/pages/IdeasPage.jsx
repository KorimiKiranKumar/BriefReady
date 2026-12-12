import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Lightbulb,
  Plus,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import { ideasAPI, projectsAPI } from '../services/api'
import EmptyState from '../components/common/EmptyState'
import Modal from '../components/common/Modal'
import ProjectSelectorBar from '../components/common/ProjectSelectorBar'
import StatusBadge from '../components/common/StatusBadge'
import { extractErrorMessage, formatDateTime } from '../utils/formatters'

export default function IdeasPage() {
  const { id: routeProjectId } = useParams()
  const [searchParams] = useSearchParams()
  const queryProjectId = searchParams.get('projectId') || ''
  const { user } = useAuth()
  const userRole = String(user?.role || '').trim().toLowerCase()
  const isFreelancer = userRole === 'freelancer'

  const [projects, setProjects] = useState([])
  const [selectedId, setSelectedId] = useState(routeProjectId || queryProjectId || '')
  const [ideas, setIdeas] = useState([])
  const [statusFilter, setStatusFilter] = useState('All')
  const [loading, setLoading] = useState(true)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  // Submit New Idea Modal
  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState({ title: '', description: '' })
  const [formErr, setFormErr] = useState('')
  const [submitting, setSubmitting] = useState(false)

  // Receiver Decision Modal
  const [decisionTarget, setDecisionTarget] = useState(null) // { idea, decision: 'Approved' | 'Rejected' }
  const [decisionNote, setDecisionNote] = useState('')
  const [deciding, setDeciding] = useState(false)

  useEffect(() => {
    if (routeProjectId) setSelectedId(routeProjectId)
  }, [routeProjectId])

  const loadIdeas = useCallback(async (pid) => {
    const targetId = pid || selectedId
    if (!targetId) {
      setIdeas([])
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const list = await ideasAPI.listByProject(targetId)
      setIdeas(list || [])
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load idea suggestions.'))
    } finally {
      setLoading(false)
    }
  }, [selectedId])

  useEffect(() => {
    let active = true
    projectsAPI
      .list({ include_archived: false })
      .then((list) => {
        if (!active) return
        setProjects(list || [])
        const chosen = routeProjectId || queryProjectId || (list && list[0]?.id) || ''
        if (chosen) {
          setSelectedId(chosen)
          loadIdeas(chosen)
        } else {
          setLoading(false)
        }
      })
      .catch((err) => {
        if (active) {
          setError(extractErrorMessage(err, 'Failed to load projects.'))
          setLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [routeProjectId]) // eslint-disable-line react-hooks/exhaustive-deps

  useRealtimeSync(selectedId || null, ['idea_suggested', 'idea_decided'], () => {
    if (selectedId) loadIdeas(selectedId)
  })

  const handleProjectChange = async (pid) => {
    setSelectedId(pid)
    await loadIdeas(pid)
  }

  const handleCreate = async (e) => {
    e.preventDefault()
    if (!selectedId || submitting) return
    if (form.title.trim().length < 2) {
      setFormErr('Idea title must be at least 2 characters.')
      return
    }
    if (form.description.trim().length < 5) {
      setFormErr('Idea description must be at least 5 characters.')
      return
    }
    setSubmitting(true)
    setFormErr('')
    setMsg('')
    try {
      await ideasAPI.create(selectedId, {
        title: form.title.trim(),
        description: form.description.trim(),
      })
      setForm({ title: '', description: '' })
      setCreateOpen(false)
      await loadIdeas(selectedId)
      setMsg('Idea suggestion submitted successfully.')
    } catch (err) {
      setFormErr(extractErrorMessage(err, 'Failed to submit idea suggestion.'))
    } finally {
      setSubmitting(false)
    }
  }

  const handleConfirmDecision = async (e) => {
    e.preventDefault()
    if (!decisionTarget || deciding) return
    setDeciding(true)
    setError('')
    setMsg('')
    try {
      await ideasAPI.decide(selectedId, decisionTarget.idea.id, {
        decision: decisionTarget.decision,
        decision_note: decisionNote.trim(),
      })
      const decidedLabel = decisionTarget.decision
      setDecisionTarget(null)
      setDecisionNote('')
      await loadIdeas(selectedId)
      setMsg(`Idea marked as ${decidedLabel}.`)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to record idea decision.'))
    } finally {
      setDeciding(false)
    }
  }

  const filteredIdeas = useMemo(() => {
    if (statusFilter === 'All') return ideas
    return ideas.filter((i) => i.status === statusFilter)
  }, [ideas, statusFilter])

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          {routeProjectId && (
            <Link
              to={`/projects/${routeProjectId}`}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-900 mb-1.5"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back to Project Overview
            </Link>
          )}
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
              <Lightbulb className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-slate-900">Two-Way Idea Suggestions</h1>
              <p className="text-sm text-slate-500">
                Freelancers and Clients can propose new project ideas and Approve or Reject incoming suggestions.
              </p>
            </div>
          </div>
        </div>

        {selectedId && (
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/projects/${selectedId}/messages`} className="btn-secondary text-xs">
              Open Project Chat →
            </Link>
            <button
              type="button"
              onClick={() => {
                setForm({ title: '', description: '' })
                setFormErr('')
                setCreateOpen(true)
              }}
              className="btn-primary text-xs"
            >
              <Plus className="h-4 w-4" />
              Suggest New Idea
            </button>
          </div>
        )}
      </div>

      {!routeProjectId && (
        <ProjectSelectorBar
          projects={projects}
          selectedId={selectedId}
          onChange={handleProjectChange}
          emptyActionTo={isFreelancer ? '/freelancer/requests' : '/find-freelancers'}
          emptyActionLabel={isFreelancer ? 'Review Incoming Requests' : 'Find Freelancers'}
        />
      )}

      {msg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{msg}</span>
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {selectedId && (
        <div className="flex flex-wrap items-center gap-2">
          {['All', 'Pending', 'Approved', 'Rejected'].map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusFilter(tab)}
              className={`rounded-xl px-3.5 py-1.5 text-xs font-semibold transition ${
                statusFilter === tab
                  ? 'bg-navy-900 text-white'
                  : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}
            >
              {tab} (
              {tab === 'All' ? ideas.length : ideas.filter((i) => i.status === tab).length})
            </button>
          ))}
        </div>
      )}

      {loading ? (
        <div className="saas-card p-10 text-center text-sm text-slate-500">Loading project ideas...</div>
      ) : !selectedId ? (
        <EmptyState
          icon={Lightbulb}
          title="Select a project to view ideas"
          description="Both Clients and Freelancers can suggest improvements inside any assigned project."
        />
      ) : filteredIdeas.length === 0 ? (
        <EmptyState
          icon={Lightbulb}
          title="No idea suggestions yet"
          description="Propose a new feature, UX enhancement, or workflow idea for your project partner to review."
          action={
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="btn-primary text-xs"
            >
              <Plus className="h-4 w-4" />
              Suggest First Idea
            </button>
          }
        />
      ) : (
        <div className="space-y-4">
          {filteredIdeas.map((idea) => {
            const isReceiver =
              idea.submitted_by_id !== user?.id && idea.submitted_by_role !== userRole
            const canDecide = isReceiver && idea.status === 'Pending'

            return (
              <div key={idea.id} className="saas-card p-5 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold text-slate-900">{idea.title}</h2>
                      <StatusBadge status={idea.status} />
                    </div>
                    <p className="text-xs text-slate-500">
                      Suggested by <strong className="text-slate-700">{idea.submitted_by_name}</strong> (
                      <span className="capitalize">{idea.submitted_by_role}</span>) ·{' '}
                      {formatDateTime(idea.created_at)}
                    </p>
                  </div>

                  {canDecide ? (
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          setDecisionNote('')
                          setDecisionTarget({ idea, decision: 'Approved' })
                        }}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 transition"
                      >
                        <ThumbsUp className="h-3.5 w-3.5" />
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setDecisionNote('')
                          setDecisionTarget({ idea, decision: 'Rejected' })
                        }}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-700 transition"
                      >
                        <ThumbsDown className="h-3.5 w-3.5" />
                        Reject
                      </button>
                    </div>
                  ) : (
                    idea.status === 'Pending' && (
                      <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-600 shrink-0">
                        Awaiting {idea.target_role} review
                      </span>
                    )
                  )}
                </div>

                <p className="text-sm text-slate-700 leading-relaxed whitespace-pre-wrap">{idea.description}</p>

                {idea.status !== 'Pending' && idea.decided_by_name && (
                  <div className="rounded-xl bg-slate-50 border border-slate-200/80 px-3.5 py-2.5 text-xs text-slate-700">
                    <strong>
                      {idea.status} by {idea.decided_by_name}
                    </strong>{' '}
                    ({formatDateTime(idea.decided_at)})
                    {idea.decision_note ? `: ${idea.decision_note}` : ''}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {/* Suggest Idea Modal */}
      <Modal
        open={createOpen}
        onClose={() => !submitting && setCreateOpen(false)}
        title="Suggest a Project Idea"
        subtitle="Propose an idea for your project partner to Approve or Reject."
      >
        <form noValidate onSubmit={handleCreate} className="space-y-4">
          {formErr && (
            <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700">
              {formErr}
            </div>
          )}
          <div>
            <label htmlFor="idea-title" className="block text-xs font-semibold text-slate-700 mb-1">
              Idea Title *
            </label>
            <input
              id="idea-title"
              type="text"
              value={form.title}
              onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
              placeholder="e.g., Add order tracking timeline on customer page"
              className="input-field"
            />
          </div>
          <div>
            <label htmlFor="idea-description" className="block text-xs font-semibold text-slate-700 mb-1">
              Description *
            </label>
            <textarea
              id="idea-description"
              rows={4}
              value={form.description}
              onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
              placeholder="Explain what the idea is and how it helps the project..."
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2.5">
            <button type="button" onClick={() => setCreateOpen(false)} className="btn-secondary text-xs">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary text-xs">
              <Lightbulb className="h-4 w-4" />
              {submitting ? 'Submitting...' : 'Submit Idea'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Approve / Reject Idea Modal */}
      <Modal
        open={Boolean(decisionTarget)}
        onClose={() => !deciding && setDecisionTarget(null)}
        title={`${decisionTarget?.decision || ''} "${decisionTarget?.idea?.title || ''}"`}
        subtitle="Record your decision and notify the sender immediately."
        maxWidth="max-w-md"
      >
        <form onSubmit={handleConfirmDecision} className="space-y-4">
          <div>
            <label htmlFor="idea-decision-note" className="block text-xs font-semibold text-slate-700 mb-1">
              Decision Note (Optional)
            </label>
            <textarea
              id="idea-decision-note"
              rows={3}
              value={decisionNote}
              onChange={(e) => setDecisionNote(e.target.value)}
              placeholder="Share brief feedback on why you approved or rejected this idea..."
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setDecisionTarget(null)} className="btn-secondary text-xs">
              Cancel
            </button>
            <button
              type="submit"
              disabled={deciding}
              className={`rounded-xl px-4 py-2 text-xs font-semibold text-white transition ${
                decisionTarget?.decision === 'Approved'
                  ? 'bg-emerald-600 hover:bg-emerald-700'
                  : 'bg-rose-600 hover:bg-rose-700'
              }`}
            >
              {deciding ? 'Saving...' : `Confirm ${decisionTarget?.decision || ''}`}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
