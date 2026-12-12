import React, { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft,
  CheckCircle2,
  MessageCircleQuestion,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import { briefAPI, clarificationsAPI, projectsAPI } from '../services/api'
import ProjectSelectorBar from '../components/common/ProjectSelectorBar'
import StatusBadge from '../components/common/StatusBadge'
import EmptyState from '../components/common/EmptyState'
import { extractErrorMessage, formatDateTime } from '../utils/formatters'

export default function ClarificationsPage() {
  const { id: routeProjectId } = useParams()
  const [searchParams] = useSearchParams()
  const queryProjectId = searchParams.get('projectId') || ''
  const { user } = useAuth()
  const isFreelancer = String(user?.role || '').trim().toLowerCase() === 'freelancer'

  const [projects, setProjects] = useState([])
  const [selectedId, setSelectedId] = useState(routeProjectId || queryProjectId || '')
  const [items, setItems] = useState([])
  const [briefQuestions, setBriefQuestions] = useState([])
  const [draftQuestions, setDraftQuestions] = useState([{ question: '', context: '' }])
  const [answerDrafts, setAnswerDrafts] = useState({})
  const [clarifyDrafts, setClarifyDrafts] = useState({})
  const [followUpDrafts, setFollowUpDrafts] = useState({})
  const [applyDrafts, setApplyDrafts] = useState({})
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const loadProjectData = async (pid) => {
    if (!pid) {
      setItems([])
      return
    }
    const [list, briefRes] = await Promise.all([
      clarificationsAPI.listByProject(pid),
      briefAPI.get(pid).catch(() => null),
    ])
    setItems(list)
    setBriefQuestions(briefRes?.current_brief?.questions_for_client || [])
  }

  useEffect(() => {
    setLoading(true)
    projectsAPI
      .list({ include_archived: false })
      .then(async (projList) => {
        setProjects(projList)
        const smartProj = projList.find((p) => (p.pending_clarifications_count || 0) > 0)
        const activeId = routeProjectId || queryProjectId || selectedId || smartProj?.id || projList[0]?.id || ''
        setSelectedId(activeId)
        if (activeId) await loadProjectData(activeId)
      })
      .catch((err) => setError(extractErrorMessage(err)))
      .finally(() => setLoading(false))
  }, [routeProjectId])

  useRealtimeSync(selectedId || null, () => {
    if (selectedId) loadProjectData(selectedId).catch(() => {})
  })

  const handleProjectChange = async (pid) => {
    setSelectedId(pid)
    setLoading(true)
    setMsg('')
    setError('')
    try {
      await loadProjectData(pid)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const handleSendQuestions = async (e) => {
    e.preventDefault()
    const valid = draftQuestions.filter((q) => q.question.trim().length >= 3)
    if (valid.length === 0) {
      setError('Enter at least one question (minimum 3 characters).')
      return
    }
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await clarificationsAPI.create(selectedId, valid)
      setDraftQuestions([{ question: '', context: '' }])
      setMsg('Clarification questions sent to the client.')
      await loadProjectData(selectedId)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const handleImportAIQuestions = () => {
    if (!briefQuestions.length) return
    const existingSet = new Set(items.map((i) => i.question.trim().toLowerCase()))
    const fresh = briefQuestions
      .filter((q) => q.trim() && !existingSet.has(q.trim().toLowerCase()))
      .map((q) => ({ question: q, context: 'Generated from AI Project Brief' }))
    if (fresh.length === 0) {
      setMsg('All AI brief questions have already been sent.')
      return
    }
    setDraftQuestions(fresh)
  }

  const handleAnswerSubmit = async (clarificationId) => {
    const answerText = (answerDrafts[clarificationId] || '').trim()
    if (!answerText) return
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await clarificationsAPI.answer(selectedId, clarificationId, answerText)
      setAnswerDrafts((prev) => ({ ...prev, [clarificationId]: '' }))
      setMsg('Answer submitted and freelancer notified.')
      await loadProjectData(selectedId)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const handleClientRequestClarification = async (clarificationId) => {
    const text = (clarifyDrafts[clarificationId] || '').trim()
    if (!text) return
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await clarificationsAPI.requestClarification(selectedId, clarificationId, text)
      setClarifyDrafts((prev) => ({ ...prev, [clarificationId]: '' }))
      setMsg('Clarification request sent back to the freelancer.')
      await loadProjectData(selectedId)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const handleFreelancerFollowUp = async (clarificationId) => {
    const text = (followUpDrafts[clarificationId] || '').trim()
    if (!text) return
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await clarificationsAPI.followUp(selectedId, clarificationId, text)
      setFollowUpDrafts((prev) => ({ ...prev, [clarificationId]: '' }))
      setMsg('Follow-up clarification sent to the client.')
      await loadProjectData(selectedId)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const handleApplyToBrief = async (item) => {
    const clarifiedReq = (applyDrafts[item.id] ?? `${item.question} → ${item.answer}`).trim()
    if (!clarifiedReq) return
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await clarificationsAPI.applyToBrief(selectedId, item.id, clarifiedReq)
      setMsg('Project brief updated with clarified requirement (original client request preserved).')
      await loadProjectData(selectedId)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        {routeProjectId && (
          <Link
            to={`/projects/${routeProjectId}`}
            className="mb-1 inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Project
          </Link>
        )}
        <h1 className="text-2xl font-bold text-slate-900">Clarification Questions</h1>
        <p className="text-sm text-slate-500">
          {isFreelancer
            ? 'Send questions to the client, respond to follow-ups, and update the brief with confirmed answers.'
            : 'Answer freelancer questions or request further clarification if a question is unclear.'}
        </p>
      </div>

      {!routeProjectId && (
        <ProjectSelectorBar
          projects={projects}
          selectedId={selectedId}
          onChange={handleProjectChange}
          emptyActionTo={isFreelancer ? '/freelancer/requests' : '/find-freelancers'}
          emptyActionLabel={isFreelancer ? 'Check Incoming Requests' : 'Find Freelancers'}
        />
      )}

      {msg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{msg}</span>
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      {selectedId && isFreelancer && (
        <div className="saas-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold text-slate-900">Send Clarification Questions to Client</h2>
            <div className="flex gap-2">
              {briefQuestions.length > 0 && (
                <button type="button" onClick={handleImportAIQuestions} className="btn-secondary text-xs py-2">
                  <Sparkles className="h-3.5 w-3.5 text-electric-600" />
                  Import AI Brief Questions ({briefQuestions.length})
                </button>
              )}
              <button
                type="button"
                onClick={() => setDraftQuestions([...draftQuestions, { question: '', context: '' }])}
                className="btn-secondary text-xs py-2"
              >
                <Plus className="h-3.5 w-3.5" /> Add Row
              </button>
            </div>
          </div>

          <form onSubmit={handleSendQuestions} className="space-y-3">
            {draftQuestions.map((dq, idx) => (
              <div key={idx} className="grid sm:grid-cols-12 gap-2 items-center">
                <input
                  type="text"
                  placeholder="Question for client..."
                  value={dq.question}
                  onChange={(e) => {
                    const next = [...draftQuestions]
                    next[idx] = { ...next[idx], question: e.target.value }
                    setDraftQuestions(next)
                  }}
                  className="input-field py-2 text-xs sm:col-span-7"
                />
                <input
                  type="text"
                  placeholder="Context / why needed (optional)"
                  value={dq.context}
                  onChange={(e) => {
                    const next = [...draftQuestions]
                    next[idx] = { ...next[idx], context: e.target.value }
                    setDraftQuestions(next)
                  }}
                  className="input-field py-2 text-xs sm:col-span-4"
                />
                <button
                  type="button"
                  aria-label={`Remove draft question ${idx + 1}`}
                  onClick={() => setDraftQuestions(draftQuestions.filter((_, i) => i !== idx))}
                  className="rounded-lg p-1.5 text-slate-400 hover:text-rose-600 justify-self-end"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
            <button type="submit" disabled={busy} className="btn-primary text-xs">
              <Send className="h-3.5 w-3.5" />
              {busy ? 'Sending...' : 'Send Questions to Client'}
            </button>
          </form>
        </div>
      )}

      {loading ? (
        <div className="flex h-40 items-center justify-center">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-electric-600 border-t-transparent" />
        </div>
      ) : selectedId && items.length === 0 ? (
        <EmptyState
          icon={MessageCircleQuestion}
          title="No clarification questions yet"
          description={
            isFreelancer
              ? 'Send questions generated from the AI Brief or ask custom requirement questions above.'
              : 'Your freelancer has not sent any clarification questions for this project yet.'
          }
        />
      ) : (
        <div className="space-y-4">
          {items.map((item) => (
            <div key={item.id} className="saas-card p-5 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={item.status} />
                    <span className="text-xs text-slate-400">
                      Asked by {item.asked_by_name} · {formatDateTime(item.created_at)}
                    </span>
                  </div>
                  <h3 className="mt-2 text-sm font-bold text-slate-900">{item.question}</h3>
                  {item.context && <p className="mt-0.5 text-xs text-slate-500">Context: {item.context}</p>}
                </div>
              </div>

              {/* Conversation Thread */}
              {item.thread?.length > 1 && (
                <div className="space-y-1.5 rounded-xl bg-slate-50 p-3 text-xs">
                  {item.thread.slice(1).map((t, ti) => (
                    <div key={ti} className="flex items-start gap-2">
                      <span className="font-bold uppercase text-[10px] text-slate-500 mt-0.5 shrink-0">
                        {t.sender_role}:
                      </span>
                      <span className="text-slate-700">{t.message}</span>
                    </div>
                  ))}
                </div>
              )}

              {item.answer && (
                <div className="rounded-xl border border-cyanbrand-100 bg-cyanbrand-50/50 p-3.5 text-xs space-y-2">
                  <div className="font-bold text-slate-800">
                    Latest Client Answer ({item.answered_by_name} · {formatDateTime(item.answered_at)}):
                  </div>
                  <p className="text-slate-700 whitespace-pre-wrap">{item.answer}</p>

                  {isFreelancer && item.status === 'answered' && (
                    <div className="pt-2 border-t border-cyanbrand-100 space-y-2">
                      <label className="block text-[11px] font-semibold text-slate-700">
                        Confirmed Requirement Statement to Add to Brief:
                      </label>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          value={applyDrafts[item.id] ?? `${item.question} → ${item.answer}`}
                          onChange={(e) => setApplyDrafts({ ...applyDrafts, [item.id]: e.target.value })}
                          className="input-field py-2 text-xs flex-1"
                        />
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleApplyToBrief(item)}
                          className="btn-primary text-xs py-2 shrink-0"
                        >
                          Update Brief with Clarified Info
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Client Actions: Answer OR Request Further Clarification */}
              {!isFreelancer && (item.status === 'pending' || item.status === 'answered') && (
                <div className="space-y-2 pt-1">
                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      placeholder={item.answer ? 'Update your answer...' : 'Type your answer for the freelancer...'}
                      value={answerDrafts[item.id] || ''}
                      onChange={(e) => setAnswerDrafts({ ...answerDrafts, [item.id]: e.target.value })}
                      className="input-field py-2 text-xs flex-1"
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleAnswerSubmit(item.id)}
                      className="btn-primary text-xs py-2 shrink-0"
                    >
                      Submit Answer
                    </button>
                  </div>

                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      placeholder="Need clarification on this question? Ask freelancer to rephrase..."
                      value={clarifyDrafts[item.id] || ''}
                      onChange={(e) => setClarifyDrafts({ ...clarifyDrafts, [item.id]: e.target.value })}
                      className="input-field py-2 text-xs flex-1"
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleClientRequestClarification(item.id)}
                      className="btn-secondary text-xs py-2 shrink-0"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Request Further Clarification
                    </button>
                  </div>
                </div>
              )}

              {/* Freelancer Action: Send follow-up / additional clarification */}
              {isFreelancer && (
                <div className="flex flex-col sm:flex-row gap-2 pt-1">
                  <input
                    type="text"
                    placeholder={
                      item.status === 'needs_freelancer_clarification'
                        ? 'Reply to client’s clarification request...'
                        : 'Request additional clarification on this item...'
                    }
                    value={followUpDrafts[item.id] || ''}
                    onChange={(e) => setFollowUpDrafts({ ...followUpDrafts, [item.id]: e.target.value })}
                    className="input-field py-2 text-xs flex-1"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleFreelancerFollowUp(item.id)}
                    className="btn-secondary text-xs py-2 shrink-0"
                  >
                    Send Follow-Up
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
