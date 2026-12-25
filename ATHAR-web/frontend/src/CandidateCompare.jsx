import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { getCandidate } from './api'
import './candidate-compare.css'

const MAX_COMPARE = 3

function labelForPhase5(status) {
  if (!status) return 'Not yet generated'
  if (status === 'ok') return 'Analysis completed (automated)'
  if (status === 'insufficient_evidence') return 'Insufficient evidence'
  if (status === 'generation_failed') return 'Generation failed'
  return status.replaceAll('_', ' ')
}

function claimCounts(claims) {
  return (claims || []).reduce((counts, claim) => {
    counts[claim.status] = (counts[claim.status] || 0) + 1
    return counts
  }, {})
}

export default function CandidateCompare({ candidates = [] }) {
  const [selected, setSelected] = useState([])
  const [details, setDetails] = useState([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const requestId = useRef(0)

  useEffect(() => {
    requestId.current += 1
    setSelected([])
    setDetails([])
    setError('')
    setLoading(false)
  }, [candidates])

  const toggle = (id) => {
    requestId.current += 1 // Ignore any pending response from an older selection.
    setLoading(false)
    setDetails([])
    setError('')
    setSelected((current) => current.includes(id)
      ? current.filter((item) => item !== id)
      : current.length < MAX_COMPARE ? [...current, id] : current)
  }

  const compare = async () => {
    if (selected.length < 2) return
    const currentRequest = ++requestId.current
    setLoading(true)
    setDetails([])
    setError('')
    try {
      const results = await Promise.all(selected.map((id) => getCandidate(id)))
      if (currentRequest === requestId.current) setDetails(results)
    } catch (err) {
      if (currentRequest === requestId.current) {
        setError(err?.message || 'Could not load the comparison.')
      }
    } finally {
      if (currentRequest === requestId.current) setLoading(false)
    }
  }

  // A gene shared by multiple candidate drugs is a graph overlap, not proof of efficacy.
  const geneFrequency = new Map()
  details.forEach((candidate) => {
    const unique = new Set((candidate.evidence || []).map((gene) => gene.gene_symbol))
    unique.forEach((symbol) => geneFrequency.set(symbol, (geneFrequency.get(symbol) || 0) + 1))
  })
  const shared = [...geneFrequency.entries()]
    .filter(([, count]) => count >= 2)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))

  const rows = [
    { label: 'Prediction rank', value: (c) => `#${c.rank} of ${c.disease.candidate_count}` },
    { label: 'Model ranking score', value: (c) => Number(c.model_score).toFixed(3) },
    { label: 'Known uses in the graph', value: (c) => c.training_indications },
    { label: 'Shared gene paths', value: (c) => c.shared_gene_paths },
    { label: 'Disease validation tier', value: (c) => c.confidence_tier || 'Not available' },
    { label: 'Phase 5 analysis', value: (c) => labelForPhase5(c.phase5_status) },
    { label: 'Automated confidence', value: (c) => c.confidence?.level || 'Not available' },
    { label: 'Literature assessment', value: (c) => c.literature_evidence?.replaceAll('_', ' ') || 'Not assessed' },
    { label: 'Claims marked supported', value: (c) => c.phase5_status === 'ok' ? (claimCounts(c.claims).supported || 0) : 'Not assessed' },
    { label: 'Claims marked partially supported', value: (c) => c.phase5_status === 'ok' ? (claimCounts(c.claims).partially_supported || 0) : 'Not assessed' },
    { label: 'Warnings', value: (c) => (c.warnings || []).map((w) => w.message).join('; ') || 'None recorded' },
    { label: 'Graph genes', value: (c) => (c.evidence || []).map((g) => g.gene_symbol).join(', ') || 'None recorded' },
  ]

  return (
    <section className="athar-compare" aria-labelledby="athar-compare-title">
      <div className="athar-compare-heading">
        <div>
          <h2 id="athar-compare-title">Compare candidate drugs</h2>
          <p>Select 2 or 3 drugs to compare predictions, graph evidence and available Phase 5 results.</p>
        </div>
        <span className="athar-compare-count" aria-live="polite">{selected.length}/{MAX_COMPARE} selected</span>
      </div>

      <div className="athar-compare-selectors" role="group" aria-label="Select candidate drugs for comparison">
        {candidates.map((candidate) => (
          <label className="athar-compare-choice" key={candidate.id}>
            <input
              type="checkbox"
              checked={selected.includes(candidate.id)}
              disabled={!selected.includes(candidate.id) && selected.length >= MAX_COMPARE}
              onChange={() => toggle(candidate.id)}
            />
            <span>{candidate.drug_name} <small>#{candidate.rank}</small></span>
          </label>
        ))}
      </div>

      <div className="athar-compare-actions">
        <button type="button" onClick={compare} disabled={selected.length < 2 || loading}>
          {loading ? 'Loading comparison…' : 'Compare selected drugs'}
        </button>
        <button type="button" className="athar-compare-clear" onClick={() => {
          requestId.current += 1
          setSelected([])
          setDetails([])
          setError('')
          setLoading(false)
        }} disabled={!selected.length && !details.length}>Clear</button>
      </div>

      {error && <p role="alert" className="athar-compare-error">{error}</p>}
      {details.length > 0 && (
        <div className="athar-compare-output" aria-live="polite">
          <div className="athar-compare-scroll" role="region" aria-label="Candidate comparison results" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">Evidence dimension</th>
                  {details.map((candidate) => <th scope="col" key={candidate.id}>
                    <Link to={`/candidate/${candidate.id}`}>{candidate.drug_name}</Link>
                  </th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {details.map((candidate) => <td key={candidate.id}>{row.value(candidate)}</td>)}
                </tr>)}
              </tbody>
            </table>
          </div>
          <div className="athar-compare-overlap">
            <strong>Shared genes across selected candidates</strong>
            <p>{shared.length
              ? shared.map(([symbol, count]) => `${symbol} (${count} drugs)`).join(', ')
              : 'No shared gene symbols among the selected candidates in the stored graph paths.'}</p>
          </div>
          <p className="athar-compare-note">
            Model scores are ranking scores, not treatment probabilities. Graph links and automated claim labels
            do not independently establish clinical effectiveness. Phase 5 may be unavailable for some candidates.
          </p>
        </div>
      )}
    </section>
  )
}
