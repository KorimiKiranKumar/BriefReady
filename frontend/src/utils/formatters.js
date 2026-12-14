export function formatCurrency(amount, currency = '₹') {
  const num = Number(amount || 0)
  return `${currency}${num.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
}

export function formatDate(isoStr) {
  if (!isoStr) return 'Not specified'
  const d = new Date(isoStr)
  if (Number.isNaN(d.getTime())) return isoStr
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

export function formatDateTime(isoStr) {
  if (!isoStr) return '—'
  const d = new Date(isoStr)
  if (Number.isNaN(d.getTime())) return isoStr
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function extractErrorMessage(err, fallback = 'Something went wrong. Please try again.') {
  // Backend structured detail message (e.g., 400, 401, 403, 404, 409, 503)
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join(', ')
  }

  // No HTTP response at all (connection refused, CORS failure, timeout, offline)
  if (!err?.response) {
    if (err?.code === 'ECONNABORTED') {
      return 'Request timed out waiting for the BriefReady API. Please try again in a moment.'
    }
    return 'Cannot connect to the BriefReady backend API. Please verify the API service is running and reachable.'
  }

  // Gateway / proxy / unhandled server error without JSON detail
  const status = err.response.status
  if (status === 502 || status === 504 || (status === 500 && !detail)) {
    return 'Backend server is not responding. Please try again shortly.'
  }
  if (status === 503) {
    return 'Service temporarily unavailable. Please verify database connectivity.'
  }

  return err?.message || fallback
}
