const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: { 'Content-Type': 'application/json', ...options.headers },
      ...options,
    })
  } catch {
    throw new Error(`Can't reach the ATHAR API at ${API_BASE}. Start the backend, then reload.`)
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = typeof body.detail === 'string' ? body.detail : 'The request was rejected.'
    throw new Error(detail)
  }

  return response.json()
}

export const getDiseases = (search = '') =>
  request(`/diseases?search=${encodeURIComponent(search)}`)

export const createPrediction = (diseaseId, limit = 10) =>
  request('/predictions', {
    method: 'POST',
    body: JSON.stringify({ disease_id: diseaseId, limit }),
  })

export const getCandidate = (candidateId) =>
  request(`/candidates/${encodeURIComponent(candidateId)}`)
