import React, { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft,
  Edit3,
  MessageSquareWarning,
  Plus,
  Send,
  Trash2,
} from 'lucide-react'
import { projectsAPI, proposalsAPI } from '../services/api'
import { useAutoRefreshOnFocus } from '../hooks/useAutoRefreshOnFocus'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import Modal from '../components/common/Modal'
import StatusBadge from '../components/common/StatusBadge'
import EmptyState from '../components/common/EmptyState'
import ScopeImpactCard from '../components/scope/ScopeImpactCard'
import { extractErrorMessage, formatCurrency, formatDateTime } from '../utils/formatters'
import { calculateScopeImpactPreview, validateProposalForm } from '../utils/scopeImpact'

const EMPTY_FORM = {
  title: '',
  description: '',
  reason: '',
  client_benefits: '',
  estimated_days: 3,
  estimated_cost: 2000,
  additional_deliverables: [{ title: '', description: '' }],
  supporting_notes: '',
  ai_suggestion_origin: false,
}

const VALID_PROPOSAL_FILTERS = ['all', 'draft', 'pending_approval', 'approved', 'modification_requested', 'rejected']

export default function ProposalsPage() {
  const { id: routeProjectId } = useParams()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const urlStatus = String(searchParams.get('status') || '').trim().toLowerCase()

  const [projects, setProjects] = useState([])
  const [selectedProjectId, setSelectedProjectId] = useState(routeProjectId || '')
  const [proposals, setProposals] = useState([])
  const [statusFilter, setStatusFilter] = useState(() =>
    VALID_PROPOSAL_FILTERS.includes(urlStatus) ? urlStatus : 'all'
  )
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [modalOpen, setModalOpen] = useState(false)
  const [editingProposal, setEditingProposal] = useState(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [modalError, setModalError] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [busySubmitId, setBusySubmitId] = useState('')

  const loadData = async () => {
    setLoading(true)
    setError('')
    try {
      const projList = await projectsAPI.list({ include_archived: false })
      setProjects(projList)
      if (routeProjectId) {
        setSelectedProjectId(routeProjectId)
        const list = await proposalsAPI.listByProject(routeProjectId)
        setProposals(list)
      } else {
        if (!selectedProjectId && projList.length > 0) {
          setSelectedProjectId(projList[0].id)
        }
        const list = await proposalsAPI.listAll()
        setProposals(list)
      }
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [routeProjectId])

  useAutoRefreshOnFocus(() => {
    loadData()
  }, [routeProjectId])

  useRealtimeSync(routeProjectId || null, () => {
    loadData()
  })

  useEffect(() => {
    const prefill = location.state?.prefillProposal
    if (prefill) {
      setEditingProposal(null)
      setForm({
        ...EMPTY_FORM,
        ...prefill,
        additional_deliverables: prefill.additional_deliverables?.length
          ? prefill.additional_deliverables
          : [{ title: '', description: '' }],
      })
      setModalOpen(true)
      window.history.replaceState({}, document.title)
    }
  }, [location.state])

  const activeProject = useMemo(
    () => projects.find((p) => p.id === (routeProjectId || selectedProjectId)) || projects[0],
    [projects, routeProjectId, selectedProjectId]
  )

  // Live local preview for Scope Impact Analyzer inside the create/edit modal
  const liveImpactPreview = useMemo(
    () => calculateScopeImpactPreview(activeProject, form),
    [activeProject, form]
  )

  const openCreate = () => {
    setEditingProposal(null)
    setModalError('')
    setFieldErrors({})
    setForm(EMPTY_FORM)
    setModalOpen(true)
  }

  const openEdit = (p) => {
    setEditingProposal(p)
    setModalError('')
    setFieldErrors({})
    setSelectedProjectId(p.project_id)
    setForm({
      title: p.title,
      description: p.description,
      reason: p.reason,
      client_benefits: p.client_benefits,
      estimated_days: p.estimated_days,
      estimated_cost: p.estimated_cost,
      additional_deliverables: p.additional_deliverables?.length
        ? p.additional_deliverables
        : [{ title: '', description: '' }],
      supporting_notes: p.supporting_notes || '',
      ai_suggestion_origin: Boolean(p.ai_suggestion_origin),
    })
    setModalOpen(true)
  }

  const handleSave = async (submitImmediately) => {
    if (saving) return
    const pid = routeProjectId || selectedProjectId
    const validation = validateProposalForm(form, pid)
    if (!validation.valid) {
      setFieldErrors(validation.fieldErrors || {})
      setModalError(validation.message)
      return
    }
    setFieldErrors({})
    setSaving(true)
    setModalError('')
    setError('')
    try {
      const payload = {
        ...form,
        title: form.title.trim(),
        description: form.description.trim(),
        reason: form.reason.trim(),
        client_benefits: form.client_benefits.trim(),
        estimated_days: Number(form.estimated_days || 0),
        estimated_cost: Number(form.estimated_cost || 0),
        additional_deliverables: form.additional_deliverables.filter((d) => d.title.trim()),
      }
      if (editingProposal) {
        await proposalsAPI.update(pid, editingProposal.id, payload)
        if (submitImmediately) {
          await proposalsAPI.submit(pid, editingProposal.id)
        }
      } else {
        await proposalsAPI.create(pid, { ...payload, submit_immediately: submitImmediately })
      }
      setModalOpen(false)
      await loadData()
    } catch (err) {
      setModalError(extractErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const handleSubmitDraft = async (p) => {
    if (busySubmitId === p.id) return
    setBusySubmitId(p.id)
    setError('')
    try {
      await proposalsAPI.submit(p.project_id, p.id)
      await loadData()
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusySubmitId('')
    }
  }

  const filteredProposals = proposals.filter(
    (p) => statusFilter === 'all' || p.status === statusFilter
  )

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
          <h1 className="text-2xl font-bold text-slate-900">Smart Feature Proposals</h1>
          <p className="text-sm text-slate-500">
            Propose scope additions during development with transparent cost, deadline, and deliverable impact.
          </p>
        </div>

        <button
          type="button"
          disabled={projects.length === 0}
          onClick={openCreate}
          className="btn-primary"
        >
          <Plus className="h-4 w-4" />
          New Feature Proposal
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-2">
        {['all', 'draft', 'pending_approval', 'approved', 'modification_requested', 'rejected'].map((st) => (
          <button
            key={st}
            type="button"
            onClick={() => setStatusFilter(st)}
            className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
              statusFilter === st
                ? 'bg-navy-900 text-white'
                : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
            }`}
          >
            {st === 'all' ? 'All' : st.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="flex h-48 items-center justify-center">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-electric-600 border-t-transparent" />
        </div>
      ) : filteredProposals.length === 0 ? (
        proposals.length === 0 ? (
          <EmptyState
            icon={Send}
            title="No proposals yet"
            description="Create a Smart Feature Proposal when clients request out-of-scope additions or convert an AI Suggestion."
            action={
              projects.length > 0 ? (
                <button type="button" onClick={openCreate} className="btn-primary">
                  <Plus className="h-4 w-4" />
                  Create Feature Proposal
                </button>
              ) : (
                <Link to="/freelancer/requests" className="btn-primary">
                  View Incoming Requests
                </Link>
              )
            }
          />
        ) : (
          <EmptyState
            icon={Send}
            title="No proposals match this filter"
            description="Switch filters to view feature proposals in other approval stages."
            action={
              <button type="button" onClick={() => setStatusFilter('all')} className="btn-secondary">
                Show All Proposals
              </button>
            }
          />
        )
      ) : (
        <div className="space-y-5">
          {filteredProposals.map((p) => (
            <div key={p.id} className="saas-card p-6 space-y-4">
              <div className="flex flex-col md:flex-row md:items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-lg font-bold text-slate-900">{p.title}</h2>
                    <StatusBadge status={p.status} />
                    {p.ai_suggestion_origin && (
                      <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[10px] font-bold text-amber-700">
                        From AI Suggestion
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Project: <Link to={`/projects/${p.project_id}`} className="font-semibold text-electric-600 hover:underline">{p.project_name}</Link> · Created {formatDateTime(p.created_at)}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {(p.status === 'draft' || p.status === 'modification_requested') && (
                    <>
                      <button type="button" onClick={() => openEdit(p)} className="btn-secondary text-xs py-2">
                        <Edit3 className="h-3.5 w-3.5" />
                        Edit Estimates & Details
                      </button>
                      <button
                        type="button"
                        disabled={busySubmitId === p.id}
                        onClick={() => handleSubmitDraft(p)}
                        className="btn-primary text-xs py-2"
                      >
                        <Send className="h-3.5 w-3.5" />
                        {busySubmitId === p.id
                          ? 'Submitting...'
                          : p.status === 'modification_requested'
                          ? 'Resubmit to Client'
                          : 'Submit for Approval'}
                      </button>
                    </>
                  )}
                </div>
              </div>

              <div className="grid md:grid-cols-3 gap-4 text-xs">
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <div className="font-bold text-slate-700 mb-1">Feature Description</div>
                  <p className="text-slate-600 leading-relaxed">{p.description}</p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <div className="font-bold text-slate-700 mb-1">Reason for Addition</div>
                  <p className="text-slate-600 leading-relaxed">{p.reason}</p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <div className="font-bold text-slate-700 mb-1">Benefits to Client</div>
                  <p className="text-slate-600 leading-relaxed">{p.client_benefits}</p>
                </div>
              </div>

              {p.client_comments && (
                <div className="flex items-start gap-2 rounded-xl border border-cyanbrand-100 bg-cyanbrand-50/60 px-4 py-3 text-xs text-slate-700">
                  <MessageSquareWarning className="h-4 w-4 text-cyanbrand-600 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold">Client Decision Comments ({p.decided_by_name}): </span>
                    {p.client_comments}
                  </div>
                </div>
              )}

              <ScopeImpactCard impact={p.impact_analysis} />
            </div>
          ))}
        </div>
      )}

      {/* Create / Edit Modal */}
      <Modal
        open={modalOpen}
        onClose={() => !saving && setModalOpen(false)}
        title={editingProposal ? 'Edit Feature Proposal' : 'Create Smart Feature Proposal'}
        subtitle="Adjust estimates and preview real-time Scope Impact before submitting to the client."
        maxWidth="max-w-3xl"
      >
        <form
          noValidate
          onSubmit={(e) => {
            e.preventDefault()
            handleSave(true)
          }}
          className="space-y-4"
        >
          {modalError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700"
            >
              {modalError}
            </div>
          )}
          {!routeProjectId && !editingProposal && (
            <div>
              <label htmlFor="proposal-project" className="block text-xs font-semibold text-slate-700 mb-1">
                Project
              </label>
              <select
                id="proposal-project"
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                className="input-field"
              >
                {projects.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.name} ({formatCurrency(proj.budget, proj.currency)} · {proj.duration_days}d)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label htmlFor="proposal-title" className="block text-xs font-semibold text-slate-700 mb-1">
              Feature Title
            </label>
            <input
              id="proposal-title"
              type="text"
              required
              aria-invalid={Boolean(fieldErrors.title)}
              aria-describedby={fieldErrors.title ? 'proposal-title-error' : undefined}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              placeholder="e.g., AI Chatbot Assistant"
              className="input-field"
            />
            {fieldErrors.title && (
              <p id="proposal-title-error" className="mt-1 text-xs text-rose-600">
                {fieldErrors.title}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="proposal-description" className="block text-xs font-semibold text-slate-700 mb-1">
              Feature Description
            </label>
            <textarea
              id="proposal-description"
              rows={2}
              required
              aria-invalid={Boolean(fieldErrors.description)}
              aria-describedby={fieldErrors.description ? 'proposal-description-error' : undefined}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="input-field"
            />
            {fieldErrors.description && (
              <p id="proposal-description-error" className="mt-1 text-xs text-rose-600">
                {fieldErrors.description}
              </p>
            )}
          </div>

          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="proposal-reason" className="block text-xs font-semibold text-slate-700 mb-1">
                Reason for Adding
              </label>
              <textarea
                id="proposal-reason"
                rows={2}
                required
                aria-invalid={Boolean(fieldErrors.reason)}
                aria-describedby={fieldErrors.reason ? 'proposal-reason-error' : undefined}
                value={form.reason}
                onChange={(e) => setForm({ ...form, reason: e.target.value })}
                className="input-field"
              />
              {fieldErrors.reason && (
                <p id="proposal-reason-error" className="mt-1 text-xs text-rose-600">
                  {fieldErrors.reason}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="proposal-benefits" className="block text-xs font-semibold text-slate-700 mb-1">
                Benefits to Client
              </label>
              <textarea
                id="proposal-benefits"
                rows={2}
                required
                aria-invalid={Boolean(fieldErrors.client_benefits)}
                aria-describedby={fieldErrors.client_benefits ? 'proposal-benefits-error' : undefined}
                value={form.client_benefits}
                onChange={(e) => setForm({ ...form, client_benefits: e.target.value })}
                className="input-field"
              />
              {fieldErrors.client_benefits && (
                <p id="proposal-benefits-error" className="mt-1 text-xs text-rose-600">
                  {fieldErrors.client_benefits}
                </p>
              )}
            </div>
          </div>

          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="proposal-days" className="block text-xs font-semibold text-slate-700 mb-1">
                Estimated Additional Time (Days)
              </label>
              <input
                id="proposal-days"
                type="number"
                min="0"
                aria-invalid={Boolean(fieldErrors.estimated_days)}
                aria-describedby={fieldErrors.estimated_days ? 'proposal-days-error' : undefined}
                value={form.estimated_days}
                onChange={(e) => setForm({ ...form, estimated_days: e.target.value })}
                className="input-field"
              />
              {fieldErrors.estimated_days && (
                <p id="proposal-days-error" className="mt-1 text-xs text-rose-600">
                  {fieldErrors.estimated_days}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="proposal-cost" className="block text-xs font-semibold text-slate-700 mb-1">
                Estimated Additional Cost ({activeProject?.currency || '₹'})
              </label>
              <input
                id="proposal-cost"
                type="number"
                min="0"
                step="any"
                aria-invalid={Boolean(fieldErrors.estimated_cost)}
                aria-describedby={fieldErrors.estimated_cost ? 'proposal-cost-error' : undefined}
                value={form.estimated_cost}
                onChange={(e) => setForm({ ...form, estimated_cost: e.target.value })}
                className="input-field"
              />
              {fieldErrors.estimated_cost && (
                <p id="proposal-cost-error" className="mt-1 text-xs text-rose-600">
                  {fieldErrors.estimated_cost}
                </p>
              )}
            </div>
          </div>

          {/* Additional Deliverables */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-semibold text-slate-700">Additional Deliverables</label>
              <button
                type="button"
                onClick={() =>
                  setForm({
                    ...form,
                    additional_deliverables: [...form.additional_deliverables, { title: '', description: '' }],
                  })
                }
                className="text-xs font-semibold text-electric-600 hover:underline inline-flex items-center gap-1"
              >
                <Plus className="h-3.5 w-3.5" /> Add Deliverable
              </button>
            </div>
            <div className="space-y-2">
              {form.additional_deliverables.map((d, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <input
                    type="text"
                    aria-label={`Deliverable ${idx + 1} title`}
                    placeholder="Deliverable title (e.g. Chatbot UI)"
                    value={d.title}
                    onChange={(e) => {
                      const next = [...form.additional_deliverables]
                      next[idx] = { ...next[idx], title: e.target.value }
                      setForm({ ...form, additional_deliverables: next })
                    }}
                    className="input-field py-2 text-xs"
                  />
                  <input
                    type="text"
                    aria-label={`Deliverable ${idx + 1} description`}
                    placeholder="Short description"
                    value={d.description}
                    onChange={(e) => {
                      const next = [...form.additional_deliverables]
                      next[idx] = { ...next[idx], description: e.target.value }
                      setForm({ ...form, additional_deliverables: next })
                    }}
                    className="input-field py-2 text-xs"
                  />
                  <button
                    type="button"
                    aria-label={`Remove deliverable row ${idx + 1}`}
                    onClick={() =>
                      setForm({
                        ...form,
                        additional_deliverables: form.additional_deliverables.filter((_, i) => i !== idx),
                      })
                    }
                    className="p-1.5 text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div>
            <label htmlFor="proposal-notes" className="block text-xs font-semibold text-slate-700 mb-1">
              Supporting Notes
            </label>
            <input
              id="proposal-notes"
              type="text"
              value={form.supporting_notes}
              onChange={(e) => setForm({ ...form, supporting_notes: e.target.value })}
              placeholder="Optional implementation or dependency notes..."
              className="input-field"
            />
          </div>

          {/* Live Scope Impact Preview */}
          {liveImpactPreview && <ScopeImpactCard impact={liveImpactPreview} compact />}

          <div className="flex flex-wrap justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => handleSave(false)}
              className="btn-secondary"
            >
              Save as Draft
            </button>
            <button
              type="submit"
              disabled={saving}
              className="btn-primary"
            >
              <Send className="h-4 w-4" />
              {saving ? 'Submitting...' : 'Submit for Client Approval'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
