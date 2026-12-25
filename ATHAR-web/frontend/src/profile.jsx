import { useState } from 'react'
import * as api from './api'
import { ChangePasswordForm, useAuth } from './auth'
import { ErrorPanel, Layout, RoleBadge } from './layout'

function ChangeUsernameForm({ onDone }) {
  const { user, setUser } = useAuth()
  const [username, setUsername] = useState(user.username)
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const me = await api.changeUsername(username.trim(), password)
      setPassword('')
      setBusy(false)
      onDone()
      setUser(me)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      {error && <ErrorPanel message={error} />}
      <label className="field">
        <span>New username</span>
        <input value={username} onChange={(e) => setUsername(e.target.value)} required autoComplete="username"
          pattern="[A-Za-z0-9_.\-]{3,32}" title="3–32 letters, digits, dot, dash or underscore" />
        <small>3–32 letters, digits, dot, dash or underscore. You will sign in with the new name.</small>
      </label>
      <label className="field">
        <span>Current password</span>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password" required maxLength={128} />
        <small>Needed to confirm it's you.</small>
      </label>
      <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Change username'}</button>
    </form>
  )
}

export default function ProfilePage() {
  const { user } = useAuth()
  const [message, setMessage] = useState('')

  return (
    <Layout>
      <section className="page-head">
        <h1>Profile</h1>
        <p className="muted">Your account details. Only an administrator can change your role.</p>
      </section>

      {message && <p className="success-panel" role="status">{message}</p>}

      <section className="detail-section profile-card">
        <span className="avatar avatar-lg" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
        <dl className="profile-facts">
          <div><dt>Username</dt><dd>{user.username}</dd></div>
          <div><dt>Role</dt><dd><RoleBadge role={user.role} /></dd></div>
          <div>
            <dt>Access</dt>
            <dd className="muted">
              {user.role === 'admin'
                ? 'Analysis, account management and the activity log'
                : 'Analysis: diseases, rankings, explanations and literature'}
            </dd>
          </div>
        </dl>
      </section>

      <div className="detail-grid">
        <section className="detail-section">
          <h2>Username</h2>
          <p className="section-sub">Change the name you sign in with.</p>
          <ChangeUsernameForm onDone={() => setMessage('Username changed.')} />
        </section>
        <section className="detail-section">
          <h2>Password</h2>
          <p className="section-sub">Changing your password signs you out everywhere else.</p>
          <ChangePasswordForm onDone={() => setMessage('Password changed.')} />
        </section>
      </div>
    </Layout>
  )
}
