import { useEffect, useMemo, useState } from 'react'
import { Link, Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom'
import { AccountsPage, ActivityPage } from './admin'
import { createPrediction, getCandidate, getDiseases } from './api'
import { AuthProvider, ForcedPasswordChange, LoginPage, useAuth } from './auth'
import { ErrorPanel, Layout } from './layout'
import ProfilePage from './profile'
import EvidenceExplorer from './EvidenceExplorer'
import CandidateCompare from './CandidateCompare'

const TIER_LABEL = { A: 'Tier A', B: 'Tier B', C: 'Tier C' }
const WARNING_LABEL = {
  few_known_uses: 'Few known uses',
  possible_duplicate_form: 'Possible duplicate form',
  no_shared_genes: 'No shared genes',
}

function Warning({ children }) {
  return (
    <div className="warning" role="note">
      <strong>Research use only</strong>
      <span>{children}</span>
    </div>
  )
}

function Tier({ value }) {
  return <span className={`tier tier-${value?.toLowerCase()}`}>{TIER_LABEL[value] || value}</span>
}

/* ---------------------------------------------------------------- Home */

function Home() {
  const navigate = useNavigate()
  const [diseases, setDiseases] = useState([])
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    getDiseases()
      .then(setDiseases)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [])

  const filtered = useMemo(() => {
    const text = query.trim().toLowerCase()
    if (!text) return diseases
    return diseases.filter((d) => `${d.name} ${d.id}`.toLowerCase().includes(text))
  }, [diseases, query])

  const tiers = ['A', 'B', 'C'].map((t) => ({
    tier: t,
    items: filtered.filter((d) => d.confidence_tier === t),
  }))

  return (
    <Layout>
      <section className="hero">
        <img className="hero-logo" src="/athar-logo-full.png" alt="ATHAR logo" width="110" height="152" />
        <div>
          <h1>Explore research candidates for drug repurposing</h1>
          <p>
            Pick a disease. ATHAR ranks approved, non-withdrawn drugs with a graph neural network
            trained on the OptimusKG knowledge graph, then shows the shared genes that link each
            drug to the disease.
          </p>
        </div>
      </section>

      <section className="picker" aria-labelledby="picker-title">
        <div className="picker-head">
          <div>
            <h2 id="picker-title">Choose a disease</h2>
            <p>
              {loading ? 'Loading diseases…' : `${diseases.length} diseases with explained candidates, grouped by how well the model performed on them during validation.`}
            </p>
          </div>
          <label className="search">
            <span className="sr-only">Search by disease name or ID</span>
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search diseases"
              type="search"
            />
          </label>
        </div>

        {error && <ErrorPanel message={error} />}

        {!loading && !error && filtered.length === 0 && (
          <p className="empty">No disease matches “{query}”. Try a shorter name or an EFO / MONDO ID.</p>
        )}

        {tiers.map(({ tier, items }) => items.length > 0 && (
          <div className="tier-group" key={tier}>
            <div className="tier-group-head">
              <Tier value={tier} />
              <span>{items[0].tier_meaning}</span>
            </div>
            <ul className="disease-grid">
              {items.map((d) => (
                <li key={d.id}>
                  <button type="button" className="disease" onClick={() => navigate(`/results/${d.id}`)}>
                    <strong>{d.name}</strong>
                    <small>{d.id}</small>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>

      <section className="process" aria-label="How ATHAR works">
        <article>
          <span className="step">1</span>
          <h3>Rank</h3>
          <p>A locked model (a blend of R-GCN, DistMult and a similar-diseases rule) scores 3,700 approved drugs and removes ones already known to treat the disease.</p>
        </article>
        <article>
          <span className="step">2</span>
          <h3>Explain</h3>
          <p>For the top 10, ATHAR finds genes the drug acts on that are also linked to the disease.</p>
        </article>
        <article className="pending">
          <span className="step">3</span>
          <h3>Validate</h3>
          <p>For 500 of 1,000 candidates, ATHAR has generated literature-based explanations and automated claim checks. Results require expert review.</p>
        </article>
      </section>

      <Warning>Results are hypotheses for researcher review, not clinical recommendations or proof of effectiveness.</Warning>
    </Layout>
  )
}

/* ------------------------------------------------------------- Results */

function Results() {
  const { diseaseId } = useParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setData(null)
    setError('')
    createPrediction(diseaseId, 10).then(setData).catch((err) => setError(err.message))
  }, [diseaseId])

  return (
    <Layout>
      <section className="page-head">
        <Link className="back" to="/">Back to diseases</Link>
        <h1>{data ? data.disease.name : error ? 'Could not load candidates' : 'Ranking candidates…'}</h1>
        {data && (
          <div className="disease-facts">
            <Tier value={data.disease.confidence_tier} />
            <span>{data.disease.tier_meaning}</span>
            <dl>
              <div><dt>Validation MRR</dt><dd>{data.disease.validation_mrr.toFixed(3)}</dd></div>
              <div><dt>Hidden drugs tested</dt><dd>{data.disease.validation_queries}</dd></div>
              <div><dt>Disease genes in graph</dt><dd>{data.disease.disease_genes.toLocaleString()}</dd></div>
            </dl>
          </div>
        )}
      </section>

      {error && <ErrorPanel message={error} />}

      {data && (
        <>
          <div className="results-card">
            <div className="table-head" aria-hidden="true">
              <span>Candidate</span>
              <span>Model score</span>
              <span>Known uses</span>
              <span>Shared genes</span>
              <span>Flags</span>
            </div>
            {data.candidates.map((c) => (
              <Link className="candidate-row" key={c.id} to={`/candidate/${c.id}`}>
                <div className="candidate-name">
                  <b>{c.rank}</b>
                  <span><strong>{c.drug_name}</strong><small>{c.drug_id}</small></span>
                </div>
                <div className="score">
                  <span>{c.model_score.toFixed(3)}</span>
                  <div className="score-track" aria-hidden="true"><i style={{ width: `${Math.max(4, c.relative_score * 100)}%` }} /></div>
                </div>
                <div><span className="cell-label">Known uses </span>{c.training_indications}</div>
                <div><span className="cell-label">Shared genes </span>{c.shared_gene_paths}</div>
                <div className="flags">
                  {c.confidence_level && <ConfidenceBadge level={c.confidence_level} />}
                  <LiteratureBadge value={c.literature_evidence} />
                  {c.warnings.length === 0 ? (!c.confidence_level && <span className="muted">None</span>) :
                    c.warnings.map((w) => <span key={w.code} className={`flag flag-${w.code}`}>{WARNING_LABEL[w.code] || w.code}</span>)}
                </div>
              </Link>
            ))}
          </div>
          <CandidateCompare candidates={data.candidates} />
          <p className="note">
            Scores are model ranking scores, not probabilities, and only compare drugs inside this list.
            Known uses is how many diseases the drug already treats in the graph; drugs with very few are ranked less reliably.
            Model: {data.model_version}.
          </p>
          <Warning>{data.research_warning}</Warning>
        </>
      )}
    </Layout>
  )
}

/* ------------------------------------------------------------- Phase 5 */

const STATUS_LABEL = {
  supported: 'Supported',
  partially_supported: 'Partially supported',
  unsupported: 'Unsupported',
}
const CLAIM_TYPE = {
  drug_gene: 'Drug and gene',
  gene_disease: 'Gene and disease',
  mechanism: 'Mechanism',
  literature: 'Literature',
  hypothesis: 'Hypothesis',
}
const COMPONENT_LABEL = {
  tier: 'disease tier',
  claim_support: 'claim support',
  direct_literature: 'direct literature',
  warnings: 'review warnings',
  contradiction: 'contradictions',
}

const LITERATURE_LABEL = {
  supported: 'Published evidence',
  mixed: 'Mixed evidence',
  limited: 'Limited evidence',
  contradicted: 'Contradicted',
}

function LiteratureBadge({ value }) {
  if (!LITERATURE_LABEL[value]) return null
  return <span className={`lit lit-${value}`}>{LITERATURE_LABEL[value]}</span>
}

function ConfidenceBadge({ level }) {
  return <span className={`confidence confidence-${level?.toLowerCase()}`}>{level} confidence</span>
}

function Phase5({ data }) {
  if (!data.phase5_status) {
    return (
      <section className="detail-grid">
        <article className="detail-section pending">
          <h2>Written explanation</h2>
          <p>Phase 5 analysis is not available for this candidate. Its ranking and shared-gene paths remain research hypotheses, not validated treatment evidence.</p>
        </article>
        <article className="detail-section pending">
          <h2>Claim validation and literature</h2>
          <p>No claim-level literature review has been generated for this candidate. Do not interpret missing analysis as negative or positive evidence.</p>
        </article>
      </section>
    )
  }

  if (data.phase5_status !== 'ok') {
    return (
      <section className="detail-section pending">
        <h2>Phase 5 analysis incomplete</h2>
        <p>ATHAR could not produce sufficient evidence for a written explanation. This does not establish that the drug is ineffective.</p>
        {data.phase5_notes.map((note, i) => <p key={i}>{note}</p>)}
      </section>
    )
  }

  const counts = data.claims.reduce((acc, c) => ({ ...acc, [c.status]: (acc[c.status] || 0) + 1 }), {})
  const paperUrl = Object.fromEntries(data.literature.map((p) => [p.pmid, p.url]))
  const components = Object.entries(data.confidence?.components || {})
    .filter(([, v]) => v !== 0)
    .map(([k, v]) => `${COMPONENT_LABEL[k] || k} ${v > 0 ? '+' : ''}${v}`)
    .join(', ')

  return (
    <>
      <section className="detail-section">
        <div className="section-title-row">
          <h2>Written explanation</h2>
          {data.confidence && <ConfidenceBadge level={data.confidence.level} />}
        </div>
        <p className="section-sub">
          Generated by a language model using graph facts and retrieved abstracts. Automated claim checks are imperfect; this is not clinically validated evidence.
        </p>
        <p className="explanation">{data.explanation || 'No claim passed validation, so no explanation is shown.'}</p>
        <p className="note">
          {data.claims.length} claims: {counts.supported || 0} supported, {counts.partially_supported || 0} partially supported, {counts.unsupported || 0} unsupported.
          {data.confidence && <> Confidence {data.confidence.points} points ({components || 'no adjustments'}).</>}
          {data.generated_by && <> Model: {data.generated_by}.</>}
        </p>
      </section>

      <section className="detail-section">
        <h2>Claim validation</h2>
        <p className="section-sub">ATHAR applies automated checks to statements against the graph and retrieved abstracts. A 'Supported' label means the automated checker accepted the claim; it is not independent scientific confirmation.</p>
        <ol className="claims">
          {data.claims.map((c) => (
            <li key={c.id} className={`claim claim-${c.status}`}>
              <div className="claim-head">
                <span className={`status status-${c.status}`}>{STATUS_LABEL[c.status] || c.status}</span>
                <span className="claim-type">{CLAIM_TYPE[c.type] || c.type}</span>
                {c.evidence_ids.length > 0 && <span className="claim-ids">{c.evidence_ids.join(', ')}</span>}
              </div>
              <p className="claim-text">{c.text}</p>
              <p className="claim-reason">{c.reason}</p>
              {c.quote && (
                <blockquote>
                  “{c.quote}”
                  {c.quote_pmid && <> <a href={paperUrl[c.quote_pmid] || `https://pubmed.ncbi.nlm.nih.gov/${c.quote_pmid}/`} target="_blank" rel="noopener noreferrer">PMID {c.quote_pmid}</a></>}
                </blockquote>
              )}
            </li>
          ))}
        </ol>
      </section>

      <section className="detail-section">
        <h2>Literature</h2>
        {data.literature.length === 0 ? (
          <p className="empty">No abstracts were included in this Phase 5 result. This does not mean that no relevant research exists.</p>
        ) : (
          <ul className="papers">
            {data.literature.map((p) => (
              <li key={p.pmid}>
                <span className="paper-id">{p.id}</span>
                <span>
                  <a href={p.url} target="_blank" rel="noopener noreferrer">{p.title}</a>
                  <small>{p.source}{p.year ? `, ${p.year}` : ''} · PMID {p.pmid}</small>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

/* ----------------------------------------------------------- Candidate */

function GenePath({ gene, drugName, diseaseName }) {
  const score = gene.disease_gene_evidence_score
  return (
    <article className="gene">
      <div className="gene-path" role="img" aria-label={`${drugName} ${gene.drug_gene_relation.toLowerCase()} ${gene.gene_symbol}, which is ${gene.disease_gene_relation.toLowerCase()} ${diseaseName}`}>
        <span className="node node-drug">{drugName}</span>
        <span className="edge">{gene.drug_gene_relation}</span>
        <span className="node node-gene">{gene.gene_symbol}</span>
        <span className="edge edge-back">{gene.disease_gene_relation}</span>
        <span className="node node-disease">{diseaseName}</span>
      </div>
      <div className="gene-body">
        <p className="gene-name">{gene.gene_name} <small>{gene.gene_id}</small></p>
        <dl className="gene-facts">
          <div>
            <dt>Disease–gene evidence</dt>
            <dd>
              {score == null ? 'Not recorded' : score.toFixed(3)}
              {score != null && <span className="mini-track" aria-hidden="true"><i style={{ width: `${Math.min(100, score * 100)}%` }} /></span>}
            </dd>
          </div>
          <div><dt>Supporting records</dt><dd>{gene.disease_gene_evidence_count ?? 'Not recorded'}</dd></div>
          <div>
            <dt>Mechanism of action</dt>
            <dd>
              {gene.mechanisms_of_action.length ? gene.mechanisms_of_action.join('; ') : 'Not recorded'}
              {gene.mechanism_truncated && <span className="cut" title="This text is cut off in the Phase 4 output file.">…</span>}
            </dd>
          </div>
          <div><dt>Sources</dt><dd>{[...new Set([...gene.drug_sources, ...gene.disease_sources])].join(', ') || 'Not recorded'}</dd></div>
        </dl>
        {gene.relation_conflict && <p className="flag flag-possible_duplicate_form">The source data records a conflict for this relationship.</p>}
      </div>
    </article>
  )
}

function Candidate() {
  const { candidateId } = useParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setData(null)
    setError('')
    getCandidate(candidateId).then(setData).catch((err) => setError(err.message))
  }, [candidateId])

  if (error) return <Layout><ErrorPanel message={error} /></Layout>
  if (!data) return <Layout><section className="page-head"><h1>Loading evidence…</h1></section></Layout>

  return (
    <Layout>
      <section className="detail-head">
        <Link className="back" to={`/results/${data.disease.id}`}>Back to {data.disease.name}</Link>
        <p className="detail-kicker">Candidate {data.rank} of {data.disease.candidate_count} for {data.disease.name}</p>
        <h1>{data.drug_name}</h1>
        <dl className="metric-strip">
          <div><dt>Model score</dt><dd>{data.model_score.toFixed(3)}</dd></div>
          <div><dt>Rank before removing known treatments</dt><dd>{data.rank_all}</dd></div>
          <div><dt>Known uses in graph</dt><dd>{data.training_indications}</dd></div>
          <div><dt>Shared genes</dt><dd>{data.shared_gene_paths}</dd></div>
          <div><dt>Disease confidence</dt><dd><Tier value={data.confidence_tier} /></dd></div>
          {data.confidence && <div><dt>Overall confidence</dt><dd><ConfidenceBadge level={data.confidence.level} /></dd></div>}
          {data.literature_evidence && (
            <div><dt>Published studies in this disease</dt><dd>{LITERATURE_LABEL[data.literature_evidence]
              ? <LiteratureBadge value={data.literature_evidence} /> : <span className="muted">None found</span>}</dd></div>
          )}
        </dl>
        {data.warnings.length > 0 && (
          <ul className="warning-list">
            {data.warnings.map((w) => (
              <li key={w.code}><strong>{WARNING_LABEL[w.code] || w.code}.</strong> {w.message}</li>
            ))}
          </ul>
        )}
      </section>

      <Phase5 data={data} />

      <EvidenceExplorer data={data} />

      <section className="detail-section">
        <h2>Shared genes</h2>
        <p className="section-sub">
          Recorded drug–gene relationships and gene–disease associations in the model's graph, ordered by disease association score. These paths do not prove a therapeutic mechanism.
        </p>
        {data.evidence.length === 0 ? (
          <p className="empty">No shared gene was found for this pair. That is a limit of the graph and method, not proof that no biological link exists.</p>
        ) : (
          <div className="gene-list">
            {data.evidence.map((g) => <GenePath key={g.gene_id} gene={g} drugName={data.drug_name} diseaseName={data.disease.name} />)}
          </div>
        )}
      </section>

      <section className="detail-section limits">
        <h2>Limitations</h2>
        <p>{data.limitation}</p>
      </section>

      <Warning>{data.research_warning}</Warning>
    </Layout>
  )
}

/* ------------------------------------------------------------- Routing */

function Gate() {
  const { user } = useAuth()

  // The server checks every request too; these checks only decide what to show.
  if (user === undefined) return <div className="auth-page"><p className="muted">Loading…</p></div>
  if (user === null) return <LoginPage />
  if (user.must_change_password) return <ForcedPasswordChange />

  const adminOnly = (page) => (user.role === 'admin'
    ? page
    : <Layout><ErrorPanel message="This page is for administrators." /></Layout>)

  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/results/:diseaseId" element={<Results />} />
      <Route path="/candidate/:candidateId" element={<Candidate />} />
      <Route path="/profile" element={<ProfilePage />} />
      <Route path="/admin" element={<Navigate to="/admin/accounts" replace />} />
      <Route path="/admin/accounts" element={adminOnly(<AccountsPage />)} />
      <Route path="/admin/activity" element={adminOnly(<ActivityPage />)} />
      <Route path="*" element={<Layout><ErrorPanel message="This page doesn't exist. Go back to the disease list." /><p><Link className="back" to="/">Back to diseases</Link></p></Layout>} />
    </Routes>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  )
}
