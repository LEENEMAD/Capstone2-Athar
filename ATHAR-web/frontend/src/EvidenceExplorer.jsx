import { useMemo, useState } from 'react'
import './evidence-explorer.css'

const MAX_VISIBLE = 8
const MIN_SCORES = [0, 0.25, 0.5, 0.75]

function shortName(value, max = 25) {
  const text = String(value || '')
  return text.length <= max ? text : `${text.slice(0, max - 1)}…`
}

function scoreLabel(value) {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toFixed(3)
    : 'Not recorded'
}

function countLabel(value) {
  return value === null || value === undefined ? 'Not recorded' : String(value)
}

export default function EvidenceExplorer({ data }) {
  const evidence = Array.isArray(data?.evidence) ? data.evidence : []
  const [query, setQuery] = useState('')
  const [relation, setRelation] = useState('all')
  const [minScore, setMinScore] = useState(0)
  const [selectedId, setSelectedId] = useState(null)

  const relations = useMemo(() => [...new Set(evidence
    .map((g) => g.drug_gene_relation)
    .filter(Boolean))].sort((a, b) => a.localeCompare(b)), [evidence])

  const filtered = useMemo(() => evidence.filter((g) => {
    const search = query.trim().toLowerCase()
    const matchesSearch = !search || [g.gene_symbol, g.gene_name, g.gene_id]
      .some((v) => String(v || '').toLowerCase().includes(search))
    const matchesRelation = relation === 'all' || g.drug_gene_relation === relation
    const score = typeof g.disease_gene_evidence_score === 'number'
      ? g.disease_gene_evidence_score : null
    // Unscored relationships appear with the default no-threshold filter only.
    const matchesScore = minScore === 0 || (score !== null && score >= minScore)
    return matchesSearch && matchesRelation && matchesScore
  }), [evidence, query, relation, minScore])

  const visible = filtered.slice(0, MAX_VISIBLE)
  const selected = visible.find((g) => g.gene_id === selectedId) || visible[0] || null
  const total = visible.length
  const top = 72
  const bottom = 518
  const geneY = (index) => total === 1 ? (top + bottom) / 2
    : top + (bottom - top) * index / (total - 1)

  return (
    <section className="athar-kge" aria-labelledby="athar-kge-heading">
      <header className="athar-kge-head">
        <div>
          <h2 id="athar-kge-heading">Knowledge Graph explorer</h2>
          <p>Explore stored drug–gene–disease paths, filter gene relationships, and inspect their recorded evidence.</p>
        </div>
        <span className="athar-kge-count">{filtered.length} / {evidence.length} paths</span>
      </header>

      {evidence.length === 0 ? (
        <p className="athar-kge-empty">No shared gene paths were recorded for this drug–disease pair. This does not establish that no biological relationship exists.</p>
      ) : (
        <>
          <div className="athar-kge-filters">
            <label>
              <span>Find a gene</span>
              <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Symbol, name, or identifier" />
            </label>
            <label>
              <span>Drug–gene relationship</span>
              <select value={relation} onChange={(e) => setRelation(e.target.value)}>
                <option value="all">All relationships</option>
                {relations.map((value) => <option value={value} key={value}>{value}</option>)}
              </select>
            </label>
            <label>
              <span>Minimum disease–gene evidence score</span>
              <select value={minScore} onChange={(e) => setMinScore(Number(e.target.value))}>
                {MIN_SCORES.map((score) => <option value={score} key={score}>{score === 0 ? 'Any score (includes unscored)' : `≥ ${score.toFixed(2)}`}</option>)}
              </select>
            </label>
          </div>

          {filtered.length === 0 ? (
            <p className="athar-kge-empty">No paths match these filters. Try a different gene, relationship, or score threshold.</p>
          ) : (
            <>
              <p className="athar-kge-helper">Showing {visible.length} of {filtered.length} matching paths (highest disease–gene evidence score first). Choose a gene below to highlight its path.</p>
              <div className="athar-kge-graph" role="img" aria-label={`Stored knowledge graph paths from ${data.drug_name} through ${visible.length} gene nodes to ${data.disease?.name}. Select a gene using the buttons below to view its details.`}>
                <svg viewBox="0 0 980 580" preserveAspectRatio="xMidYMid meet" aria-hidden="true" focusable="false">
                  <defs>
                    <marker id="athar-kge-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                      <path d="M0 0 L8 4 L0 8 Z" fill="#8795a7" />
                    </marker>
                  </defs>
                  {visible.map((gene, index) => {
                    const y = geneY(index)
                    const active = gene.gene_id === selected?.gene_id
                    return (
                      <g key={gene.gene_id} className={active ? 'athar-kge-path is-active' : 'athar-kge-path'}>
                        <path d={`M222 290 L420 ${y}`} markerEnd="url(#athar-kge-arrow)" />
                        <path d={`M560 ${y} L760 290`} markerEnd="url(#athar-kge-arrow)" />
                        <rect x="420" y={y - 20} width="140" height="40" rx="10" />
                        <text x="490" y={y + 5} textAnchor="middle">{shortName(gene.gene_symbol, 18)}</text>
                      </g>
                    )
                  })}
                  <g className="athar-kge-terminal">
                    <rect x="20" y="252" width="202" height="76" rx="14" />
                    <text x="121" y="280" textAnchor="middle" className="athar-kge-terminal-type">DRUG</text>
                    <text x="121" y="304" textAnchor="middle" className="athar-kge-terminal-name">{shortName(data.drug_name, 27)}</text>
                    <title>{data.drug_name}</title>
                  </g>
                  <g className="athar-kge-terminal">
                    <rect x="760" y="252" width="200" height="76" rx="14" />
                    <text x="860" y="280" textAnchor="middle" className="athar-kge-terminal-type">DISEASE</text>
                    <text x="860" y="304" textAnchor="middle" className="athar-kge-terminal-name">{shortName(data.disease?.name, 26)}</text>
                    <title>{data.disease?.name}</title>
                  </g>
                  <text x="310" y="32" textAnchor="middle" className="athar-kge-column">Drug relationship</text>
                  <text x="490" y="32" textAnchor="middle" className="athar-kge-column">Gene</text>
                  <text x="680" y="32" textAnchor="middle" className="athar-kge-column">Disease association</text>
                </svg>
              </div>
              <div className="athar-kge-gene-list" role="group" aria-label="Choose gene path">
                {visible.map((gene) => (
                  <button type="button" key={gene.gene_id} aria-pressed={selected?.gene_id === gene.gene_id}
                    className={selected?.gene_id === gene.gene_id ? 'is-active' : ''}
                    onClick={() => setSelectedId(gene.gene_id)}>
                    {gene.gene_symbol}
                  </button>
                ))}
              </div>
              {selected && (
                <article className="athar-kge-detail" aria-live="polite">
                  <div className="athar-kge-detail-heading">
                    <div>
                      <h3>{selected.gene_symbol}</h3>
                      <p>{selected.gene_name || 'Gene name not recorded'} · {selected.gene_id}</p>
                    </div>
                    {selected.relation_conflict && <span className="athar-kge-alert">Relationship conflict recorded</span>}
                  </div>
                  <p className="athar-kge-path-text"><strong>{data.drug_name}</strong> — {selected.drug_gene_relation || 'unspecified relation'} → <strong>{selected.gene_symbol}</strong> — {selected.disease_gene_relation || 'graph association'} → <strong>{data.disease?.name}</strong></p>
                  <dl className="athar-kge-metrics">
                    <div><dt>Disease–gene evidence score</dt><dd>{scoreLabel(selected.disease_gene_evidence_score)}</dd></div>
                    <div><dt>Supporting records</dt><dd>{countLabel(selected.disease_gene_evidence_count)}</dd></div>
                    <div><dt>Recorded mechanism</dt><dd>{selected.mechanisms_of_action?.length ? selected.mechanisms_of_action.join('; ') : 'Not recorded'}{selected.mechanism_truncated ? ' (source text truncated)' : ''}</dd></div>
                    <div><dt>Evidence sources</dt><dd>{[...new Set([...(selected.drug_sources || []), ...(selected.disease_sources || [])])].join(', ') || 'Not recorded'}</dd></div>
                  </dl>
                </article>
              )}
            </>
          )}
        </>
      )}
      <p className="athar-kge-disclaimer">Graph links describe relationships in ATHAR's source data. They do not demonstrate causality, clinical benefit, or treatment safety. Scores here are graph-evidence attributes, not drug-efficacy probabilities.</p>
    </section>
  )
}
