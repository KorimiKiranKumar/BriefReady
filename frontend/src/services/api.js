import axios from 'axios'

export function resolveApiBaseUrl(
  rawUrl = import.meta.env.VITE_API_URL,
  isDev = import.meta.env.DEV
) {
  const cleaned = String(rawUrl || '')
    .trim()
    .replace(/\/+$/, '')
    .replace(/\/api$/i, '')
  if (cleaned) {
    if (!/^https?:\/\//i.test(cleaned)) {
      const proto =
        typeof window !== 'undefined' && window.location.protocol === 'https:'
          ? 'https://'
          : 'http://'
      return `${proto}${cleaned}`
    }
    return cleaned
  }
  if (isDev) return ''
  if (
    typeof window !== 'undefined' &&
    !['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
  ) {
    return ''
  }
  return 'http://127.0.0.1:8000'
}

const API_BASE_URL = resolveApiBaseUrl()

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 65000,
  headers: {
    'Content-Type': 'application/json',
    'Cache-Control': 'no-cache',
    Pragma: 'no-cache',
  },
})

function emitApiStatus(status, detail = '') {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('briefready:api-status', { detail: { status, detail } }))
  }
}

export const healthAPI = {
  check: () => api.get('/api/health').then((r) => r.data),
}

api.interceptors.request.use((config) => {
  const token = sessionStorage.getItem('briefready_token') || localStorage.getItem('briefready_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }

  // Emit "waking" if a request stays in-flight > 3.5s (e.g., Render free-tier cold start)
  if (!config._wakeTimer) {
    config._wakeTimer = setTimeout(() => {
      emitApiStatus('waking', 'Waking up backend service (this can take up to ~45s on cold start)...')
    }, 3500)
  }
  return config
})

api.interceptors.response.use(
  (response) => {
    if (response?.config?._wakeTimer) {
      clearTimeout(response.config._wakeTimer)
      response.config._wakeTimer = null
    }
    emitApiStatus('ready')
    return response
  },
  async (error) => {
    const config = error?.config || {}
    if (config._wakeTimer) {
      clearTimeout(config._wakeTimer)
      config._wakeTimer = null
    }

    const reqUrl = config.url || ''
    const status = error?.response?.status
    const method = String(config.method || 'get').toLowerCase()
    const isTransient = !error?.response || status === 502 || status === 503 || status === 504 || error?.code === 'ECONNABORTED'

    // Automatic cold-start retry for idempotent GET requests
    if (method === 'get' && isTransient && (config._retryCount || 0) < 2) {
      config._retryCount = (config._retryCount || 0) + 1
      emitApiStatus('waking', 'Backend service is waking up. Retrying connection automatically...')
      await new Promise((res) => setTimeout(res, config._retryCount * 2000))
      return api(config)
    }

    if (isTransient) {
      emitApiStatus('offline', 'Backend API is temporarily unreachable.')
    }

    if (
      status === 401 &&
      !reqUrl.includes('/api/auth/login') &&
      !reqUrl.includes('/api/auth/demo-login') &&
      !reqUrl.includes('/api/auth/register')
    ) {
      sessionStorage.removeItem('briefready_token')
      sessionStorage.removeItem('briefready_user')
      localStorage.removeItem('briefready_token')
      localStorage.removeItem('briefready_user')
      if (window.location.pathname !== '/login' && window.location.pathname !== '/register') {
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

export const authAPI = {
  register: (data) => api.post('/api/auth/register', data).then((r) => r.data),
  login: (data) => api.post('/api/auth/login', data).then((r) => r.data),
  demoLogin: (role) => api.post('/api/auth/demo-login', { role }).then((r) => r.data),
  me: () => api.get('/api/auth/me').then((r) => r.data),
  updateMe: (data) => api.put('/api/auth/me', data).then((r) => r.data),
  changePassword: (data) => api.post('/api/auth/change-password', data).then((r) => r.data),
}

export const freelancersAPI = {
  list: (params) => api.get('/api/freelancers', { params }).then((r) => r.data),
  get: (id) => api.get(`/api/freelancers/${id}`).then((r) => r.data),
}

export const projectRequestsAPI = {
  list: (params) => api.get('/api/project-requests', { params }).then((r) => r.data),
  create: (data) => api.post('/api/project-requests', data).then((r) => r.data),
  get: (id) => api.get(`/api/project-requests/${id}`).then((r) => r.data),
  accept: (id) => api.post(`/api/project-requests/${id}/accept`).then((r) => r.data),
  reject: (id, rejection_reason = '') =>
    api.post(`/api/project-requests/${id}/reject`, { rejection_reason }).then((r) => r.data),
  downloadAttachment: (requestId, attachmentId) =>
    api
      .get(`/api/project-requests/${requestId}/attachments/${attachmentId}`, { responseType: 'blob' })
      .then((r) => r.data),
}

export const dashboardAPI = {
  getStats: () => api.get('/api/dashboard/stats').then((r) => r.data),
}

export const projectsAPI = {
  list: (params) => api.get('/api/projects', { params }).then((r) => r.data),
  create: (data) => api.post('/api/projects', data).then((r) => r.data),
  get: (id) => api.get(`/api/projects/${id}`).then((r) => r.data),
  sourceRequest: (id) => api.get(`/api/projects/${id}/source-request`).then((r) => r.data),
  update: (id, data) => api.put(`/api/projects/${id}`, data).then((r) => r.data),
  archive: (id) => api.post(`/api/projects/${id}/archive`).then((r) => r.data),
  remove: (id) => api.delete(`/api/projects/${id}`).then((r) => r.data),
}

export const briefAPI = {
  get: (projectId) => api.get(`/api/projects/${projectId}/brief`).then((r) => r.data),
  generate: (projectId, raw_client_request) =>
    api.post(`/api/projects/${projectId}/brief/generate`, { raw_client_request }).then((r) => r.data),
  save: (projectId, payload) => api.put(`/api/projects/${projectId}/brief`, payload).then((r) => r.data),
  shareScope: (projectId) => api.post(`/api/projects/${projectId}/brief/share-scope`).then((r) => r.data),
  decideInitialScope: (projectId, data) =>
    api.post(`/api/projects/${projectId}/brief/decide-initial-scope`, data).then((r) => r.data),
  suggestions: (projectId) => api.post(`/api/projects/${projectId}/brief/suggestions`).then((r) => r.data),
}

export const clarificationsAPI = {
  listAll: () => api.get('/api/clarifications').then((r) => r.data),
  listByProject: (projectId) => api.get(`/api/projects/${projectId}/clarifications`).then((r) => r.data),
  create: (projectId, questions) =>
    api.post(`/api/projects/${projectId}/clarifications`, { questions }).then((r) => r.data),
  answer: (projectId, clarificationId, answer) =>
    api.post(`/api/projects/${projectId}/clarifications/${clarificationId}/answer`, { answer }).then((r) => r.data),
  requestClarification: (projectId, clarificationId, message) =>
    api
      .post(`/api/projects/${projectId}/clarifications/${clarificationId}/request-clarification`, { message })
      .then((r) => r.data),
  followUp: (projectId, clarificationId, message) =>
    api.post(`/api/projects/${projectId}/clarifications/${clarificationId}/follow-up`, { message }).then((r) => r.data),
  applyToBrief: (projectId, clarificationId, clarified_requirement) =>
    api
      .post(`/api/projects/${projectId}/clarifications/${clarificationId}/apply`, { clarified_requirement })
      .then((r) => r.data),
}

export const deliverablesAPI = {
  list: (projectId) => api.get(`/api/projects/${projectId}/deliverables`).then((r) => r.data),
  listProposed: (projectId) => api.get(`/api/projects/${projectId}/deliverables/proposed`).then((r) => r.data),
  create: (projectId, data) => api.post(`/api/projects/${projectId}/deliverables`, data).then((r) => r.data),
  update: (projectId, deliverableId, data) =>
    api.patch(`/api/projects/${projectId}/deliverables/${deliverableId}`, data).then((r) => r.data),
  remove: (projectId, deliverableId) =>
    api.delete(`/api/projects/${projectId}/deliverables/${deliverableId}`).then((r) => r.data),
}

export const proposalsAPI = {
  listAll: (params) => api.get('/api/proposals', { params }).then((r) => r.data),
  listByProject: (projectId) => api.get(`/api/projects/${projectId}/proposals`).then((r) => r.data),
  create: (projectId, data) => api.post(`/api/projects/${projectId}/proposals`, data).then((r) => r.data),
  update: (projectId, proposalId, data) =>
    api.put(`/api/projects/${projectId}/proposals/${proposalId}`, data).then((r) => r.data),
  submit: (projectId, proposalId) =>
    api.post(`/api/projects/${projectId}/proposals/${proposalId}/submit`).then((r) => r.data),
  decide: (projectId, proposalId, data) =>
    api.post(`/api/projects/${projectId}/proposals/${proposalId}/decide`, data).then((r) => r.data),
  impact: (projectId, proposalId) =>
    api.get(`/api/projects/${projectId}/proposals/${proposalId}/impact`).then((r) => r.data),
}

export const versionsAPI = {
  list: (projectId) => api.get(`/api/projects/${projectId}/versions`).then((r) => r.data),
  comparison: (projectId) => api.get(`/api/projects/${projectId}/versions/comparison`).then((r) => r.data),
  compareTwo: (projectId, fromVersion, toVersion) =>
    api
      .get(`/api/projects/${projectId}/versions/compare`, {
        params: { from_version: fromVersion, to_version: toVersion },
      })
      .then((r) => r.data),
}

export const notificationsAPI = {
  list: () => api.get('/api/notifications').then((r) => r.data),
  markRead: (id) => api.patch(`/api/notifications/${id}/read`).then((r) => r.data),
  markAllRead: () => api.post('/api/notifications/read-all').then((r) => r.data),
}

export const activityAPI = {
  listAll: () => api.get('/api/activity').then((r) => r.data),
  listByProject: (projectId) => api.get(`/api/activity/projects/${projectId}`).then((r) => r.data),
}

export const estimationsAPI = {
  getConfig: (params) => api.get('/api/estimates/config', { params }).then((r) => r.data),
  updateConfig: (data) => api.put('/api/estimates/config', data).then((r) => r.data),
  list: (projectId) => api.get(`/api/projects/${projectId}/estimates`).then((r) => r.data),
  latest: (projectId) => api.get(`/api/projects/${projectId}/estimates/latest`).then((r) => r.data),
  generate: (projectId, data) =>
    api.post(`/api/projects/${projectId}/estimates/generate`, data).then((r) => r.data),
}

export const risksAPI = {
  getConfig: (params) => api.get('/api/risks/config', { params }).then((r) => r.data),
  updateConfig: (data) => api.put('/api/risks/config', data).then((r) => r.data),
  list: (projectId) => api.get(`/api/projects/${projectId}/risks`).then((r) => r.data),
  latest: (projectId) => api.get(`/api/projects/${projectId}/risks/latest`).then((r) => r.data),
  analyze: (projectId, data = {}) =>
    api.post(`/api/projects/${projectId}/risks/analyze`, data).then((r) => r.data),
  updateAction: (projectId, riskKey, data) =>
    api.patch(`/api/projects/${projectId}/risks/actions/${encodeURIComponent(riskKey)}`, data).then((r) => r.data),
}

export const messagesAPI = {
  inbox: () => api.get('/api/messages/inbox').then((r) => r.data),
  listByProject: (projectId, markRead = false) =>
    api.get(`/api/projects/${projectId}/messages`, { params: { mark_read: markRead } }).then((r) => r.data),
  send: (projectId, data) => api.post(`/api/projects/${projectId}/messages`, data).then((r) => r.data),
  markRead: (projectId) => api.post(`/api/projects/${projectId}/messages/read`).then((r) => r.data),
  downloadAttachment: (projectId, messageId, attachmentId) =>
    api
      .get(`/api/projects/${projectId}/messages/${messageId}/attachments/${attachmentId}`, {
        responseType: 'blob',
      })
      .then((r) => r.data),
}

export const ideasAPI = {
  listAll: (params) => api.get('/api/ideas', { params }).then((r) => r.data),
  listByProject: (projectId) => api.get(`/api/projects/${projectId}/ideas`).then((r) => r.data),
  create: (projectId, data) => api.post(`/api/projects/${projectId}/ideas`, data).then((r) => r.data),
  decide: (projectId, ideaId, data) =>
    api.post(`/api/projects/${projectId}/ideas/${ideaId}/decide`, data).then((r) => r.data),
}

export default api
