import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import * as api from './api'
import { ErrorPanel } from './layout'

const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

export function AuthProvider({ children }) {
  // undefined = still checking the session, null = signed out
  const [user, setUser] = useState(undefined)

  useEffect(() => {
    api.setSignedOutHandler(() => setUser(null))
    api.getMe().then(setUser).catch(() => setUser(null))
  }, [])

  const signIn = useCallback(async (username, password) => {
    const me = await api.login(username, password)
    setUser(me)
  }, [])

  const signOut = useCallback(async () => {
    try { await api.logout() } finally { setUser(null) }
  }, [])

  return (
    <AuthContext.Provider value={{ user, setUser, signIn, signOut }}>
      {children}
    </AuthContext.Provider>
  )
}

function AuthCard({ title, intro, children }) {
  return (
    <div className="auth-page">
      <div className="auth-card">
        <img className="auth-logo" src="/athar-logo-full.png" alt="ATHAR logo" width="72" height="100" />
        <h1>{title}</h1>
        {intro && <p className="auth-intro">{intro}</p>}
        {children}
      </div>
      <p className="auth-foot">Research use only. Results are hypotheses for researcher review, not clinical recommendations.</p>
    </div>
  )
}

export function LoginPage() {
  const { signIn } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await signIn(username.trim(), password)
    } catch (err) {
      setError(err.message)
      setPassword('')
      setBusy(false)
    }
  }

  return (
    <AuthCard title="Sign in" intro="ATHAR is for registered researchers. Accounts are created by an administrator.">
      <form className="form" onSubmit={submit}>
        {error && <ErrorPanel message={error} />}
        <label className="field">
          <span>Username</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)}
            autoComplete="username" autoFocus required maxLength={64} />
        </label>
        <label className="field">
          <span>Password</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password" required maxLength={128} />
        </label>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </AuthCard>
  )
}

export function ChangePasswordForm({ onDone }) {
  const { setUser } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setError('')
    if (next.length < 10) return setError('New password must be at least 10 characters.')
    if (next !== confirm) return setError('The two new passwords do not match.')
    setBusy(true)
    try {
      const me = await api.changePassword(current, next)
      setCurrent(''); setNext(''); setConfirm('')
      setBusy(false)
      onDone?.()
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
        <span>Current password</span>
        <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)}
          autoComplete="current-password" required maxLength={128} />
      </label>
      <label className="field">
        <span>New password</span>
        <input type="password" value={next} onChange={(e) => setNext(e.target.value)}
          autoComplete="new-password" required minLength={10} maxLength={128} />
        <small>At least 10 characters, and not containing your username.</small>
      </label>
      <label className="field">
        <span>Repeat new password</span>
        <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
          autoComplete="new-password" required maxLength={128} />
      </label>
      <button className="btn btn-primary" type="submit" disabled={busy}>
        {busy ? 'Saving…' : 'Change password'}
      </button>
    </form>
  )
}

export function ForcedPasswordChange() {
  const { user, signOut } = useAuth()
  return (
    <AuthCard
      title="Choose your password"
      intro={`Welcome, ${user.username}. Your account has a temporary password from an administrator. Choose your own to continue.`}
    >
      <ChangePasswordForm />
      <button type="button" className="link-button auth-alt" onClick={signOut}>Sign out</button>
    </AuthCard>
  )
}
