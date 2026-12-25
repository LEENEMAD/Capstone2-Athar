import { useCallback, useEffect, useState } from 'react'
import * as api from './api'
import { useAuth } from './auth'
import { ErrorPanel, Layout, RoleBadge } from './layout'

const CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'

// A random temporary password from the browser's secure random generator.
function tempPassword(length = 14) {
  const values = crypto.getRandomValues(new Uint32Array(length))
  return Array.from(values, (v) => CHARS[v % CHARS.length]).join('')
}

const formatTime = (seconds) => (seconds ? new Date(seconds * 1000).toLocaleString() : 'Never')

/* ------------------------------------------------------------- Accounts */

function TemporaryPassword({ notice, onClose }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="success-panel" role="status">
      <p>
        <strong>{notice.title}</strong> Temporary password for <b>{notice.username}</b>:{' '}
        <code className="secret">{notice.password}</code>
      </p>
      <p className="muted">
        Give it to them privately. They must choose their own password at first sign-in. It will not be shown again.
      </p>
      <div className="row-actions">
        <button type="button" className="btn" onClick={() => navigator.clipboard.writeText(notice.password).then(() => setCopied(true))}>
          {copied ? 'Copied' : 'Copy'}
        </button>
        <button type="button" className="btn" onClick={onClose}>Done</button>
      </div>
    </div>
  )
}

function CreateAccount({ onCreated }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState(() => tempPassword())
  const [role, setRole] = useState('user')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const created = await api.createUser(username.trim(), password, role)
      onCreated(created, password)
      setUsername('')
      setPassword(tempPassword())
      setRole('user')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="detail-section">
      <h2>Create an account</h2>
      <p className="section-sub">There is no sign-up page. Create the account here, then give the person their temporary password.</p>
      {error && <ErrorPanel message={error} />}
      <form className="form form-inline" onSubmit={submit}>
        <label className="field">
          <span>Username</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)} required
            pattern="[A-Za-z0-9_.\-]{3,32}" title="3–32 letters, digits, dot, dash or underscore" autoComplete="off" />
        </label>
        <label className="field">
          <span>Temporary password</span>
          <span className="input-with-button">
            <input value={password} onChange={(e) => setPassword(e.target.value)} required
              minLength={10} maxLength={128} autoComplete="off" spellCheck={false} />
            <button type="button" className="btn" onClick={() => setPassword(tempPassword())}>New</button>
          </span>
        </label>
        <label className="field">
          <span>Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</button>
      </form>
      <p className="note">Users can search diseases and read results. Admins can also manage accounts and read the activity log.</p>
    </section>
  )
}

function Status({ user }) {
  if (!user.is_active) return <span className="pill pill-red">Disabled</span>
  if (user.locked) return <span className="pill pill-amber">Locked</span>
  if (user.must_change_password) return <span className="pill pill-blue">Temporary password</span>
  return <span className="pill pill-green">Active</span>
}

export function AccountsPage() {
  const { user: me } = useAuth()
  const [users, setUsers] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(null)

  const load = useCallback(() => api.listUsers().then(setUsers).catch((err) => setError(err.message)), [])
  useEffect(() => { load() }, [load])

  async function act(action) {
    setError('')
    try {
      await action()
    } catch (err) {
      setError(err.message)
    }
    load()
  }

  const setRole = (u, role) => act(() => api.updateUser(u.id, { role }))

  const toggleActive = (u) => {
    if (u.is_active && !window.confirm(`Disable ${u.username}? They will be signed out and cannot sign in until enabled again.`)) return
    act(() => api.updateUser(u.id, { is_active: !u.is_active }))
  }

  const unlock = (u) => act(() => api.updateUser(u.id, { unlock: true }))

  const reset = (u) => {
    if (!window.confirm(`Reset the password for ${u.username}? They will be signed out.`)) return
    const password = tempPassword()
    act(async () => {
      await api.resetPassword(u.id, password)
      setNotice({ title: 'Password reset.', username: u.username, password })
    })
  }

  return (
    <Layout>
      <section className="page-head">
        <h1>Accounts</h1>
        <p className="muted">Create accounts, set roles, and disable, unlock or reset accounts.</p>
      </section>

      <CreateAccount onCreated={(u, password) => {
        setNotice({ title: 'Account created.', username: u.username, password })
        load()
      }} />

      {notice && <TemporaryPassword notice={notice} onClose={() => setNotice(null)} />}
      {error && <ErrorPanel message={error} />}

      <section className="detail-section">
        <h2>Accounts</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Username</th><th>Role</th><th>Status</th><th>Last sign-in</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const self = u.id === me.id
                return (
                  <tr key={u.id}>
                    <td><strong>{u.username}</strong>{self && <small className="muted"> (you)</small>}</td>
                    <td>
                      {self ? <RoleBadge role={u.role} /> : (
                        <select aria-label={`Role for ${u.username}`} value={u.role} onChange={(e) => setRole(u, e.target.value)}>
                          <option value="user">User</option>
                          <option value="admin">Admin</option>
                        </select>
                      )}
                    </td>
                    <td><Status user={u} /></td>
                    <td className="muted">{formatTime(u.last_login_at)}</td>
                    <td>
                      {!self && (
                        <div className="row-actions">
                          {u.locked && <button type="button" className="btn" onClick={() => unlock(u)}>Unlock</button>}
                          <button type="button" className="btn" onClick={() => reset(u)}>Reset password</button>
                          <button type="button" className={`btn ${u.is_active ? 'btn-danger' : ''}`} onClick={() => toggleActive(u)}>
                            {u.is_active ? 'Disable' : 'Enable'}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>
    </Layout>
  )
}

/* --------------------------------------------------------- Activity log */

const ACTION_LABEL = {
  login: 'Sign-in',
  logout: 'Sign-out',
  change_password: 'Password change',
  change_username: 'Username change',
  reset_password: 'Password reset',
  'create_user:user': 'Account created (user)',
  'create_user:admin': 'Account created (admin)',
  'update_user:role:user': 'Role set to user',
  'update_user:role:admin': 'Role set to admin',
  'update_user:enable': 'Account enabled',
  'update_user:disable': 'Account disabled',
  'update_user:unlock': 'Account unlocked',
}

const OUTCOME_LABEL = {
  success: 'Success',
  wrong_password: 'Wrong password',
  wrong_password_locked: 'Wrong password, account locked',
  unknown_user: 'Unknown username',
  locked: 'Refused, account locked',
  disabled: 'Refused, account disabled',
  rate_limited: 'Too many attempts',
  rejected: 'Rejected',
}

export function ActivityPage() {
  const [entries, setEntries] = useState([])
  const [error, setError] = useState('')
  const [onlyProblems, setOnlyProblems] = useState(false)

  const load = useCallback(() => {
    setError('')
    api.getAuditLog(300).then(setEntries).catch((err) => setError(err.message))
  }, [])
  useEffect(() => { load() }, [load])

  const shown = onlyProblems ? entries.filter((e) => e.outcome !== 'success') : entries

  return (
    <Layout>
      <section className="page-head">
        <h1>Activity log</h1>
        <p className="muted">Sign-ins and account changes, newest first. Passwords are never recorded.</p>
      </section>
      <section className="detail-section">
        <div className="section-title-row">
          <h2>Events</h2>
          <div className="row-actions">
            <label className="check">
              <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
              Failures only
            </label>
            <button type="button" className="btn" onClick={load}>Refresh</button>
          </div>
        </div>
        {error && <ErrorPanel message={error} />}
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Time</th><th>By</th><th>Event</th><th>Account</th><th>Result</th><th>IP</th></tr>
            </thead>
            <tbody>
              {shown.map((e) => (
                <tr key={e.id}>
                  <td className="muted nowrap">{formatTime(e.at)}</td>
                  <td>{e.actor || '—'}</td>
                  <td>{ACTION_LABEL[e.action] || e.action}</td>
                  <td>{e.target || '—'}</td>
                  <td>
                    <span className={`pill ${e.outcome === 'success' ? 'pill-green' : 'pill-red'}`}>
                      {OUTCOME_LABEL[e.outcome] || e.outcome}
                    </span>
                  </td>
                  <td className="muted mono">{e.ip || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="empty">No events yet.</p>}
        </div>
      </section>
    </Layout>
  )
}
