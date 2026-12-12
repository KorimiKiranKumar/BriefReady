import React, { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Calculator,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Edit3,
  FileText,
  HelpCircle,
  Lightbulb,
  MessageCircleQuestion,
  MessageSquareQuote,
  Plus,
  RotateCcw,
  Save,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import { briefAPI, deliverablesAPI, projectsAPI } from '../services/api'
import AIBadge from '../components/common/AIBadge'
import EmptyState from '../components/common/EmptyState'
import Modal from '../components/common/Modal'
import ProjectSelectorBar from '../components/common/ProjectSelectorBar'
import StatusBadge from '../components/common/StatusBadge'
import { exportProjectBriefPDF } from '../utils/pdfExport'
import { extractErrorMessage, formatCurrency, formatDate } from '../utils/formatters'

export default function BriefWorkspacePage() {
  const { id: routeProjectId } = useParams()
  const [searchParams] = useSearchParams()
  const preferPendingScope = searchParams.get('pending_scope') === '1'
  const queryProjectId = searchParams.get('projectId') || ''
  const { user } = useAuth()
  const isFreelancer = String(user?.role || '').trim().toLowerCase() === 'freelancer'

  const [projects, setProjects] = useState([])
  const [selectedId, setSelectedId] = useState(routeProjectId || queryProjectId || '')
  const [project, setProject] = useState(null)
  const [briefDoc, setBriefDoc] = useState(null)
  const [deliverables, setDeliverables] = useState([])
  const [proposedDeliverables, setProposedDeliverables] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [copied, setCopied] = useState(false)
  const [showOriginalRequest, setShowOriginalRequest] = useState(false)
  const [newDeliv, setNewDeliv] = useState({ title: '', description: '', category: 'Core' })
  const [editingDelivId, setEditingDelivId] = useState(null)
  const [delivDraft, setDelivDraft] = useState({ title: '', description: '', category: '' })
  const [scopeModal, setScopeModal] = useState(null) // 'approved' | 'revision_requested'
  const [scopeComment, setScopeComment] = useState('')
  const [scopeModalError, setScopeModalError] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const loadWorkspace = async (pid) => {
    if (!pid) {
      setProject(null)
      setBriefDoc(null)
      setDeliverables([])
      setProposedDeliverables([])
      return
    }
    const [proj, delivs, proposed] = await Promise.all([
      projectsAPI.get(pid),
      deliverablesAPI.list(pid),
      deliverablesAPI.listProposed(pid).catch(() => []),
    ])
    setProject(proj)
    setDeliverables(delivs)
    setProposedDeliverables(proposed)
    try {
      const b = await briefAPI.get(pid)
      setBriefDoc(b)
    } catch (err) {
      if (err?.response?.status === 404) {
        setBriefDoc(null)
      } else {
        throw err
      }
    }
  }

  useEffect(() => {
    setLoading(true)
    setError('')
    projectsAPI
      .list({ include_archived: false })
      .then(async (list) => {
        setProjects(list)
        const pendingScopeProj = list.find((p) => p.initial_scope_status === 'pending_client_approval')
        const revisionScopeProj = list.find((p) => p.initial_scope_status === 'revision_requested')
        const smartProj = preferPendingScope ? pendingScopeProj : pendingScopeProj || revisionScopeProj
        const activeId = routeProjectId || queryProjectId || selectedId || smartProj?.id || list[0]?.id || ''
        setSelectedId(activeId)
        if (activeId) await loadWorkspace(activeId)
      })
      .catch((err) => setError(extractErrorMessage(err)))
      .finally(() => setLoading(false))
  }, [routeProjectId])

  useRealtimeSync(selectedId || null, () => {
    if (selectedId) loadWorkspace(selectedId).catch(() => {})
  })

  const handleProjectChange = async (pid) => {
    setSelectedId(pid)
    setLoading(true)
    setMsg('')
    setError('')
    try {
      await loadWorkspace(pid)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const updateListField = (field, index, value) => {
    setBriefDoc((prev) => {
      const next = [...prev.current_brief[field]]
      next[index] = value
      return { ...prev, current_brief: { ...prev.current_brief, [field]: next } }
    })
  }

  const addListItem = (field) => {
    setBriefDoc((prev) => ({
      ...prev,
      current_brief: {
        ...prev.current_brief,
        [field]: [...(prev.current_brief[field] || []), ''],
      },
    }))
  }

  const removeListItem = (field, index) => {
    setBriefDoc((prev) => ({
      ...prev,
      current_brief: {
        ...prev.current_brief,
        [field]: prev.current_brief[field].filter((_, i) => i !== index),
      },
    }))
  }

  const handleSaveChanges = async () => {
    if (!briefDoc || !selectedId) return
    setSaving(true)
    setMsg('')
    setError('')
    try {
      const updated = await briefAPI.save(selectedId, {
        raw_client_request: briefDoc.raw_client_request,
        ai_mode: briefDoc.ai_mode || 'rule_based',
        ai_model: briefDoc.ai_model || 'briefready-nlp-v2',
        brief: briefDoc.current_brief,
      })
      setBriefDoc(updated)
      const freshDelivs = await deliverablesAPI.list(selectedId)
      setDeliverables(freshDelivs)
      setMsg('Project brief changes saved.')
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const handleShareInitialScope = async () => {
    setSaving(true)
    setMsg('')
    setError('')
    try {
      await briefAPI.shareScope(selectedId)
      await loadWorkspace(selectedId)
      setMsg('Finalized brief shared with the client for Initial Scope Agreement.')
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const handleDecideInitialScope = async (e) => {
    e.preventDefault()
    if (!scopeModal || saving) return
    if (scopeModal === 'revision_requested' && !scopeComment.trim()) {
      setScopeModalError('Please provide comments explaining what needs revision.')
      return
    }
    setSaving(true)
    setScopeModalError('')
    setMsg('')
    setError('')
    try {
      await briefAPI.decideInitialScope(selectedId, {
        decision: scopeModal,
        comments: scopeComment,
      })
      setScopeModal(null)
      setScopeComment('')
      await loadWorkspace(selectedId)
      setMsg(
        scopeModal === 'approved'
          ? 'Initial project scope confirmed! Version 1 is now saved and development can begin.'
          : 'Revision request sent to the freelancer.'
      )
    } catch (err) {
      setScopeModalError(extractErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const handleDeliverableStatus = async (d, nextStatus) => {
    if (!isFreelancer) return
    setMsg('')
    setError('')
    try {
      const updated = await deliverablesAPI.update(selectedId, d.id, { status: nextStatus })
      setDeliverables((prev) => prev.map((x) => (x.id === d.id ? updated : x)))
    } catch (err) {
      setError(extractErrorMessage(err))
    }
  }

  const handleSaveDeliverableEdit = async (d) => {
    if (!delivDraft.title.trim()) return
    setMsg('')
    setError('')
    try {
      const updated = await deliverablesAPI.update(selectedId, d.id, delivDraft)
      setDeliverables((prev) => prev.map((x) => (x.id === d.id ? updated : x)))
      setEditingDelivId(null)
    } catch (err) {
      setError(extractErrorMessage(err))
    }
  }

  const handleAddDeliverable = async (e) => {
    e.preventDefault()
    if (!newDeliv.title.trim()) return
    setMsg('')
    setError('')
    try {
      const created = await deliverablesAPI.create(selectedId, newDeliv)
      setDeliverables((prev) => [...prev, created])
      setNewDeliv({ title: '', description: '', category: 'Core' })
    } catch (err) {
      setError(extractErrorMessage(err))
    }
  }

  const handleDeleteDeliverable = async (delivId) => {
    setMsg('')
    setError('')
    try {
      await deliverablesAPI.remove(selectedId, delivId)
      setDeliverables((prev) => prev.filter((x) => x.id !== delivId))
    } catch (err) {
      setError(extractErrorMessage(err))
    }
  }

  const handleCopyBrief = async () => {
    if (!briefDoc) return
    const b = briefDoc.current_brief
    const text = [
      `PROJECT BRIEF: ${project?.name}`,
      `Client: ${project?.client_name} (${project?.client_email})`,
      `Budget: ${formatCurrency(project?.budget, project?.currency)} | Deadline: ${formatDate(project?.deadline)}`,
      '',
      '1. CONFIRMED REQUIREMENTS:',
      ...(b.confirmed_requirements || []).map((x) => `- ${x}`),
      '',
      '2. UNCLEAR REQUIREMENTS:',
      ...(b.unclear_requirements || []).map((x) => `- ${x}`),
      '',
      '3. MISSING INFORMATION:',
      ...(b.missing_information || []).map((x) => `- ${x}`),
      '',
      '4. EXACT ORIGINAL CLIENT QUOTES:',
      ...(b.original_client_quotes || []).map((x) => `"${x}"`),
      '',
      '5. DELIVERABLES CHECKLIST:',
      ...deliverables.map((d) => `[${(d.status || 'pending').toUpperCase()}] ${d.title}`),
      '',
      '6. QUESTIONS FOR CLIENT:',
      ...(b.questions_for_client || []).map((x) => `- ${x}`),
      '',
      '7. SUGGESTED ASSUMPTIONS (UNCONFIRMED):',
      ...(b.suggested_assumptions || []).map((x) => `- ${x}`),
    ].join('\n')
    await navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center">
        <div className="h-9 w-9 animate-spin rounded-full border-4 border-electric-600 border-t-transparent" />
      </div>
    )
  }

  const b = briefDoc?.current_brief || {}
  const sections = [
    { key: 'confirmed_requirements', title: '1. Confirmed Requirements', icon: CheckCircle2, color: 'text-emerald-600' },
    { key: 'unclear_requirements', title: '2. Unclear Requirements', icon: AlertCircle, color: 'text-amber-600' },
    { key: 'missing_information', title: '3. Missing Information', icon: AlertCircle, color: 'text-rose-600' },
    { key: 'original_client_quotes', title: '4. Exact Original Client Quotes', icon: MessageSquareQuote, color: 'text-electric-600' },
    { key: 'questions_for_client', title: '6. Questions to Ask the Client', icon: HelpCircle, color: 'text-cyanbrand-600' },
    { key: 'suggested_assumptions', title: '7. Suggested Assumptions (UNCONFIRMED — Do Not Auto-Apply)', icon: AlertCircle, color: 'text-slate-600', isAssumption: true },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          {routeProjectId && (
            <Link to={`/projects/${routeProjectId}`} className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-900">
              <ArrowLeft className="h-3.5 w-3.5" /> Back to {project?.name}
            </Link>
          )}
          <h1 className="mt-1 text-2xl font-bold text-slate-900">
            {isFreelancer ? 'Project Brief Workspace' : 'Project Brief & Initial Scope'}
          </h1>
          <p className="text-sm text-slate-500">
            {isFreelancer
              ? 'Finalize requirements, share initial scope for client confirmation, and export PDF.'
              : 'Review deliverables, budget, and deadline, and approve the initial project scope (Version 1).'}
          </p>
        </div>

        {briefDoc && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowOriginalRequest((v) => !v)}
              className="btn-secondary text-xs"
            >
              <MessageSquareQuote className="h-4 w-4" />
              {showOriginalRequest ? 'Hide Original Request' : 'Original Client Request'}
            </button>
            <button type="button" onClick={handleCopyBrief} className="btn-secondary text-xs">
              {copied ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
              {copied ? 'Copied!' : 'Copy Brief'}
            </button>
            <button
              type="button"
              onClick={() => exportProjectBriefPDF({ project, briefDoc, deliverables })}
              className="btn-secondary text-xs"
            >
              <Download className="h-4 w-4" />
              Export PDF
            </button>
            <Link to={`/projects/${selectedId}/estimator`} className="btn-secondary text-xs">
              <Calculator className="h-4 w-4 text-electric-600" />
              Feasibility Estimator
            </Link>
            <Link to={`/projects/${selectedId}/risks`} className="btn-secondary text-xs">
              <ShieldAlert className="h-4 w-4 text-rose-600" />
              Risk Analysis
            </Link>
            {isFreelancer && (
              <>
                <Link to={`/projects/${selectedId}/clarifications`} className="btn-secondary text-xs">
                  <MessageCircleQuestion className="h-4 w-4 text-cyanbrand-600" />
                  Clarifications
                </Link>
                <Link to={`/projects/${selectedId}/suggestions`} className="btn-cyan text-xs">
                  <Lightbulb className="h-4 w-4" />
                  AI Suggestions
                </Link>
                <button type="button" disabled={saving} onClick={handleSaveChanges} className="btn-primary text-xs">
                  <Save className="h-4 w-4" />
                  {saving ? 'Saving...' : 'Save Changes'}
                </button>
              </>
            )}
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
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">{msg}</div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      {selectedId && !briefDoc ? (
        <EmptyState
          icon={FileText}
          title="No project brief generated yet"
          description={
            isFreelancer
              ? 'Use the AI Brief Generator to analyze the client request and create the structured brief.'
              : 'The assigned freelancer is preparing the structured project brief.'
          }
          action={
            isFreelancer && (
              <Link to={`/projects/${selectedId}/brief-generator`} className="btn-primary">
                <Sparkles className="h-4 w-4" />
                Open AI Brief Generator
              </Link>
            )
          }
        />
      ) : briefDoc ? (
        <>
          {/* Initial Scope Agreement Banner */}
          <div className="saas-card p-5 border-navy-700/20 bg-gradient-to-r from-navy-900 to-navy-800 text-white">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold">
                    Initial Scope Agreement ({project?.current_version > 0 ? `Version ${project.current_version}` : 'Not Yet Approved'})
                  </span>
                  <StatusBadge status={project?.initial_scope_status || 'not_shared'} />
                </div>
                <p className="mt-1 text-xs text-slate-300">
                  Budget: <strong>{formatCurrency(project?.budget, project?.currency)}</strong> · Deadline:{' '}
                  <strong>{formatDate(project?.deadline)}</strong> ({project?.duration_days} days) · Confirmed Deliverables:{' '}
                  <strong>{deliverables.length}</strong>
                </p>
                {project?.initial_scope_comments && (
                  <p className="mt-1 text-xs text-cyanbrand-100">
                    Client note: &ldquo;{project.initial_scope_comments}&rdquo;
                  </p>
                )}
              </div>

              {isFreelancer && project?.initial_scope_status !== 'approved' && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleShareInitialScope}
                  className="btn-cyan text-xs shrink-0"
                >
                  <Send className="h-4 w-4" />
                  {project?.initial_scope_status === 'pending_client_approval'
                    ? 'Resend Scope for Client Approval'
                    : 'Share Finalized Brief with Client'}
                </button>
              )}

              {!isFreelancer && project?.initial_scope_status === 'pending_client_approval' && (
                <div className="flex flex-wrap gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setScopeComment('')
                      setScopeModalError('')
                      setScopeModal('approved')
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-600 transition"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Confirm Initial Scope (Version 1)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setScopeComment('')
                      setScopeModalError('')
                      setScopeModal('revision_requested')
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/20 transition"
                  >
                    <RotateCcw className="h-4 w-4" />
                    Request Revisions
                  </button>
                </div>
              )}
            </div>
          </div>

          <AIBadge aiMode={briefDoc.ai_mode} aiModel={briefDoc.ai_model} />

          {showOriginalRequest && (
            <div className="saas-card border-electric-200 bg-electric-50/40 p-5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-electric-700 mb-2">
                Original Client Request (Preserved Reference)
              </h3>
              <p className="whitespace-pre-wrap text-sm text-slate-800">{briefDoc.raw_client_request}</p>
            </div>
          )}

          {/* Confirmed Deliverables Checklist */}
          <div className="saas-card p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-slate-900">5. Confirmed Deliverables Checklist</h2>
                <p className="text-xs text-slate-500">
                  {deliverables.filter((d) => (d.status || (d.is_completed ? 'completed' : 'pending')) === 'completed').length} of {deliverables.length} deliverables completed
                </p>
              </div>
            </div>

            <div className="divide-y divide-slate-100">
              {deliverables.map((d) => {
                const status = d.status || (d.is_completed ? 'completed' : 'pending')
                return (
                  <div key={d.id} className="py-3">
                    {editingDelivId === d.id ? (
                      <div className="grid sm:grid-cols-12 gap-2 items-center">
                        <input
                          type="text"
                          value={delivDraft.title}
                          onChange={(e) => setDelivDraft({ ...delivDraft, title: e.target.value })}
                          className="input-field py-1.5 text-xs sm:col-span-4"
                        />
                        <input
                          type="text"
                          value={delivDraft.description}
                          onChange={(e) => setDelivDraft({ ...delivDraft, description: e.target.value })}
                          className="input-field py-1.5 text-xs sm:col-span-4"
                        />
                        <input
                          type="text"
                          value={delivDraft.category}
                          onChange={(e) => setDelivDraft({ ...delivDraft, category: e.target.value })}
                          className="input-field py-1.5 text-xs sm:col-span-2"
                        />
                        <div className="flex gap-1 sm:col-span-2 justify-end">
                          <button
                            type="button"
                            aria-label={`Save deliverable ${d.title}`}
                            onClick={() => handleSaveDeliverableEdit(d)}
                            className="btn-primary py-1.5 px-2.5 text-xs"
                          >
                            <Save className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            aria-label="Cancel deliverable edit"
                            onClick={() => setEditingDelivId(null)}
                            className="btn-secondary py-1.5 px-2.5 text-xs"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`text-sm font-semibold ${
                                status === 'completed' ? 'line-through text-slate-400' : 'text-slate-900'
                              }`}
                            >
                              {d.title}
                            </span>
                            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                              {d.category}
                            </span>
                            {d.source === 'approved_proposal' && (
                              <span className="rounded-full bg-cyanbrand-50 px-2 py-0.5 text-[10px] font-bold text-cyanbrand-600">
                                Added Version {d.version_added || 2}
                              </span>
                            )}
                          </div>
                          {d.description && <p className="mt-0.5 text-xs text-slate-500">{d.description}</p>}
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {isFreelancer ? (
                            <>
                              <select
                                value={status}
                                onChange={(e) => handleDeliverableStatus(d, e.target.value)}
                                className="input-field py-1.5 px-2.5 text-xs w-32"
                              >
                                <option value="pending">Pending</option>
                                <option value="in_progress">In Progress</option>
                                <option value="completed">Completed</option>
                              </select>
                              <button
                                type="button"
                                aria-label={`Edit deliverable ${d.title}`}
                                onClick={() => {
                                  setEditingDelivId(d.id)
                                  setDelivDraft({ title: d.title, description: d.description || '', category: d.category || 'Core' })
                                }}
                                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                              >
                                <Edit3 className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                aria-label={`Delete deliverable ${d.title}`}
                                onClick={() => handleDeleteDeliverable(d.id)}
                                className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </>
                          ) : (
                            <StatusBadge status={status} />
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>

            {isFreelancer && (
              <form onSubmit={handleAddDeliverable} className="pt-4 border-t border-slate-100 grid sm:grid-cols-12 gap-2">
                <input
                  type="text"
                  placeholder="New deliverable title..."
                  value={newDeliv.title}
                  onChange={(e) => setNewDeliv({ ...newDeliv, title: e.target.value })}
                  className="input-field py-2 text-xs sm:col-span-4"
                />
                <input
                  type="text"
                  placeholder="Description (optional)"
                  value={newDeliv.description}
                  onChange={(e) => setNewDeliv({ ...newDeliv, description: e.target.value })}
                  className="input-field py-2 text-xs sm:col-span-5"
                />
                <input
                  type="text"
                  placeholder="Category"
                  value={newDeliv.category}
                  onChange={(e) => setNewDeliv({ ...newDeliv, category: e.target.value })}
                  className="input-field py-2 text-xs sm:col-span-2"
                />
                <button type="submit" className="btn-secondary py-2 text-xs sm:col-span-1">
                  <Plus className="h-4 w-4" />
                </button>
              </form>
            )}

            {proposedDeliverables.length > 0 && (
              <div className="pt-4 border-t border-slate-100">
                <div className="flex items-center gap-2 text-xs font-bold text-amber-700 mb-2">
                  <AlertTriangle className="h-4 w-4" />
                  <span>Proposed / Unconfirmed Deliverables (Not Included Until Client Approval)</span>
                </div>
                <div className="space-y-1.5">
                  {proposedDeliverables.map((pd, i) => (
                    <div key={i} className="flex items-center justify-between rounded-xl bg-amber-50/70 border border-amber-200 px-3 py-2 text-xs">
                      <span>
                        <strong>{pd.title}</strong> — <span className="text-slate-600">Proposal: {pd.proposal_title}</span>
                      </span>
                      <StatusBadge status={pd.proposal_status} />
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Brief Sections */}
          <div className="grid lg:grid-cols-2 gap-5">
            {sections.map((sec) => {
              const Icon = sec.icon
              const items = b[sec.key] || []
              return (
                <div key={sec.key} className={`saas-card p-5 ${sec.isAssumption ? 'border-amber-200/80 bg-amber-50/20' : ''}`}>
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2">
                      <Icon className={`h-4 w-4 ${sec.color}`} />
                      <h3 className="text-sm font-bold text-slate-900">{sec.title}</h3>
                    </div>
                    {isFreelancer && (
                      <button
                        type="button"
                        onClick={() => addListItem(sec.key)}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-electric-600 hover:underline"
                      >
                        <Plus className="h-3.5 w-3.5" /> Add
                      </button>
                    )}
                  </div>

                  <div className="space-y-2">
                    {items.length === 0 ? (
                      <p className="text-xs text-slate-400 italic">None specified.</p>
                    ) : (
                      items.map((item, idx) =>
                        isFreelancer ? (
                          <div key={idx} className="flex items-start gap-2">
                            <input
                              type="text"
                              value={item}
                              onChange={(e) => updateListField(sec.key, idx, e.target.value)}
                              className="input-field py-2 text-xs"
                            />
                            <button
                              type="button"
                              aria-label={`Remove ${sec.title} item ${idx + 1}`}
                              onClick={() => removeListItem(sec.key, idx)}
                              className="mt-1.5 rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        ) : (
                          <div key={idx} className="rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700">
                            • {item}
                          </div>
                        )
                      )
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </>
      ) : null}

      {/* Client Initial Scope Decision Modal */}
      <Modal
        open={Boolean(scopeModal)}
        onClose={() => !saving && setScopeModal(null)}
        title={
          scopeModal === 'approved'
            ? 'Confirm Initial Project Scope (Version 1)'
            : 'Request Revisions to Initial Brief'
        }
        subtitle={
          scopeModal === 'approved'
            ? 'Approving saves this brief as Version 1 and transitions the project into active development.'
            : 'Explain which requirements, deliverables, or terms need clarification before sign-off.'
        }
        maxWidth="max-w-md"
      >
        <form onSubmit={handleDecideInitialScope} className="space-y-4">
          {scopeModalError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700">
              {scopeModalError}
            </div>
          )}
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Comments {scopeModal === 'revision_requested' ? '(Required)' : '(Optional)'}
            </label>
            <textarea
              rows={3}
              required={scopeModal === 'revision_requested'}
              value={scopeComment}
              onChange={(e) => setScopeComment(e.target.value)}
              placeholder="Add your confirmation note or revision instructions..."
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2.5">
            <button type="button" onClick={() => setScopeModal(null)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="btn-primary">
              {saving ? 'Submitting...' : 'Confirm'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
