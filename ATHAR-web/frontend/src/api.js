const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

// Called when the session has ended (expired, signed out elsewhere, account disabled).
let onSignedOut = null
export const setSignedOutHandler = (handler) => { onSignedOut = handler }

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      credentials: 'include', // send the HttpOnly session cookie
      headers: { 'Content-Type': 'application/json', ...options.headers },
    })
  } catch {
    throw new ApiError(`Can't reach the ATHAR API at ${API_BASE}. Start the backend, then reload.`, 0)
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    let detail = 'The request was rejected.'
    if (typeof body.detail === 'string') detail = body.detail
    else if (Array.isArray(body.detail) && body.detail[0]?.msg) detail = body.detail[0].msg
    if (response.status === 401 && !path.startsWith('/auth/') && onSignedOut) onSignedOut()
    throw new ApiError(detail, response.status)
  }

  if (response.status === 204) return null
  return response.json()
}

const post = (path, body) => request(path, { method: 'POST', body: JSON.stringify(body) })

/* Data */
export const getDiseases = (search = '') =>
  request(`/diseases?search=${encodeURIComponent(search)}`)

export const createPrediction = (diseaseId, limit = 10) =>
  post('/predictions', { disease_id: diseaseId, limit })

export const getCandidate = (candidateId) =>
  request(`/candidates/${encodeURIComponent(candidateId)}`)

/* Account */
export const getMe = () => request('/auth/me')
export const login = (username, password) => post('/auth/login', { username, password })
export const logout = () => post('/auth/logout', {})
export const changeUsername = (newUsername, currentPassword) =>
  post('/auth/change-username', { new_username: newUsername, current_password: currentPassword })
export const changePassword = (currentPassword, newPassword) =>
  post('/auth/change-password', { current_password: currentPassword, new_password: newPassword })

/* Admin */
export const listUsers = () => request('/admin/users')
export const createUser = (username, password, role) => post('/admin/users', { username, password, role })
export const updateUser = (id, changes) =>
  request(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(changes) })
export const resetPassword = (id, newPassword) =>
  post(`/admin/users/${id}/reset-password`, { new_password: newPassword })
export const getAuditLog = (limit = 200) => request(`/admin/audit?limit=${limit}`)
