import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowRight, CheckCircle2, Download, Inbox, Paperclip, XCircle } from 'lucide-react'
import { projectRequestsAPI } from '../services/api'
import { useRealtimeSync } from '../hooks/useRealtimeSync'
import Modal from '../components/common/Modal'
import StatusBadge from '../components/common/StatusBadge'
import EmptyState from '../components/common/EmptyState'
import { extractErrorMessage, formatCurrency, formatDate, formatDateTime } from '../utils/formatters'

const VALID_REQUEST_FILTERS = ['all', 'pending', 'accepted', 'rejected']

export default function FreelancerRequestsPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const urlStatus = String(searchParams.get('status') || '').trim().toLowerCase()
  const [requests, setRequests] = useState([])
  const [statusFilter, setStatusFilter] = useState(() =>
    VALID_REQUEST_FILTERS.includes(urlStatus) ? urlStatus : 'all'
  )
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState('')

  const [rejectTarget, setRejectTarget] = useState(null)
  const [rejectReason, setRejectReason] = useState('')
  const [modalError, setModalError] = useState('')

  const load = async () => {
    setLoading(true)
    try {
      const list = await projectRequestsAPI.list()
      setRequests(list)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  useRealtimeSync(null, () => {
    projectRequestsAPI.list().then(setRequests).catch(() => {})
  })

  const handleAccept = async (req) => {
    if (busyId) return
    setBusyId(req.id)
    setError('')
    try {
      const res = await projectRequestsAPI.accept(req.id)
      navigate(`/projects/${res.project.id}`)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setBusyId('')
    }
  }

  const handleRejectConfirm = async (e) => {
    e.preventDefault()
    if (!rejectTarget || busyId) return
    setBusyId(rejectTarget.id)
    setModalError('')
    setError('')
    try {
      await projectRequestsAPI.reject(rejectTarget.id, rejectReason)
      setRejectTarget(null)
      setRejectReason('')
      await load()
    } catch (err) {
      setModalError(extractErrorMessage(err))
    } finally {
      setBusyId('')
    }
  }

  const handleDownload = async (reqId, att) => {
    try {
      const blob = await projectRequestsAPI.downloadAttachment(reqId, att.id)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = att.filename
      a.click()
      window.URL.revokeObjectURL(url)
    } catch (err) {
      setError(extractErrorMessage(err))
    }
  }

  const filtered = requests.filter((r) => statusFilter === 'all' || r.status === statusFilter)

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Incoming Project Requests</h1>
        <p className="text-sm text-slate-500">
          Review client requests sent specifically to you. Accepting assigns the project to your workspace.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      <div className="flex flex-wrap gap-2">
        {['all', 'pending', 'accepted', 'rejected'].map((st) => (
          <button
            key={st}
            type="button"
            onClick={() => setStatusFilter(st)}
            className={`rounded-xl px-3.5 py-1.5 text-xs font-semibold transition ${
              statusFilter === st
                ? 'bg-navy-900 text-white'
                : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
            }`}
          >
            {st.charAt(0).toUpperCase() + st.slice(1)} (
            {st === 'all' ? requests.length : requests.filter((r) => r.status === st).length})
          </button>
        ))}
      </div>

      {loading ? (
        <div className="flex h-48 items-center justify-center">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-electric-600 border-t-transparent" />
        </div>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={Inbox}
          title="No incoming project requests"
          description="Keep your Freelancer Profile complete with skills, portfolio, and availability so clients can select you."
          action={
            <Link to="/profile" className="btn-secondary">
              Update My Profile
            </Link>
          }
        />
      ) : (
        <div className="space-y-4">
          {filtered.map((r) => (
            <div key={r.id} className="saas-card p-6 space-y-4">
              <div className="flex flex-col md:flex-row md:items-start justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h2 className="text-lg font-bold text-slate-900">{r.project_title}</h2>
                    <StatusBadge status={r.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    Client: <strong className="text-slate-800">{r.client_name}</strong>
                    {r.client_company ? ` (${r.client_company})` : ''} · {r.client_email} · Received{' '}
                    {formatDateTime(r.created_at)}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  <div className="text-right text-xs mr-2">
                    <div className="font-bold text-slate-900">
                      {formatCurrency(
                        r.current_project_budget != null ? r.current_project_budget : r.budget,
                        r.currency
                      )}
                    </div>
                    {r.current_project_budget != null && r.current_project_budget !== r.budget && (
                      <div className="text-[11px] text-slate-400">
                        Initial: {formatCurrency(r.budget, r.currency)}
                      </div>
                    )}
                    <div className="text-slate-500">
                      Due {formatDate(r.current_project_deadline || r.expected_deadline)} ({r.duration_days}d)
                    </div>
                  </div>

                  {r.status === 'pending' && (
                    <>
                      <button
                        type="button"
                        disabled={busyId === r.id}
                        onClick={() => handleAccept(r)}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 transition"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        {busyId === r.id ? 'Accepting...' : 'Accept Request'}
                      </button>
                      <button
                        type="button"
                        disabled={Boolean(busyId)}
                        onClick={() => {
                          setModalError('')
                          setRejectTarget(r)
                        }}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700 transition"
                      >
                        <XCircle className="h-4 w-4" />
                        Reject
                      </button>
                    </>
                  )}

                  {r.status === 'accepted' && r.project_id && (
                    <Link to={`/projects/${r.project_id}/brief-generator`} className="btn-primary text-xs py-2">
                      Generate AI Brief
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  )}
                </div>
              </div>

              <div className="grid md:grid-cols-2 gap-4 text-xs">
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <div className="font-bold text-slate-700 mb-1">Project Description</div>
                  <p className="text-slate-600">{r.project_description}</p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <div className="font-bold text-slate-700 mb-1">Detailed Requirements</div>
                  <p className="text-slate-600 whitespace-pre-wrap">{r.detailed_requirements}</p>
                </div>
              </div>

              <div className="flex flex-wrap gap-4 text-xs">
                {r.required_skills?.length > 0 && (
                  <div>
                    <span className="font-bold text-slate-700">Required Skills: </span>
                    <span className="text-slate-600">{r.required_skills.join(', ')}</span>
                  </div>
                )}
                {r.expected_deliverables?.length > 0 && (
                  <div>
                    <span className="font-bold text-slate-700">Expected Deliverables: </span>
                    <span className="text-slate-600">{r.expected_deliverables.join(' · ')}</span>
                  </div>
                )}
              </div>

              {r.attachments?.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {r.attachments.map((att) => (
                    <button
                      key={att.id}
                      type="button"
                      onClick={() => handleDownload(r.id, att)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Paperclip className="h-3.5 w-3.5 text-electric-600" />
                      {att.filename}
                      <Download className="h-3 w-3 text-slate-400" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Reject Modal */}
      <Modal
        open={Boolean(rejectTarget)}
        onClose={() => !busyId && setRejectTarget(null)}
        title={`Decline "${rejectTarget?.project_title || ''}"`}
        subtitle="Rejected requests will not create an active project."
        maxWidth="max-w-md"
      >
        <form onSubmit={handleRejectConfirm} className="space-y-4">
          {modalError && (
            <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700">
              {modalError}
            </div>
          )}
          <div>
            <label htmlFor="decline-reason" className="block text-xs font-semibold text-slate-700 mb-1">
              Reason for declining (optional)
            </label>
            <textarea
              id="decline-reason"
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g., Currently at full capacity or outside core stack..."
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2.5">
            <button type="button" onClick={() => setRejectTarget(null)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={Boolean(busyId)}
              className="rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-rose-700"
            >
              Confirm Decline
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
