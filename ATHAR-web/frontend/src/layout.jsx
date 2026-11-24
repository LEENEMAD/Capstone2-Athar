import { NavLink, useLocation } from 'react-router-dom'
import { useAuth } from './auth'

export function Brand() {
  return (
    <NavLink className="brand" to="/" aria-label="ATHAR home">
      <img src="/athar-mark.png" alt="" width="58" height="20" />
      <span className="brand-name">
        <strong lang="ar" dir="rtl">أثر</strong>
        <small>ATHAR</small>
      </span>
    </NavLink>
  )
}

export function RoleBadge({ role }) {
  return <span className={`role role-${role}`}>{role === 'admin' ? 'Admin' : 'User'}</span>
}

const navClass = ({ isActive }) => `nav-link${isActive ? ' active' : ''}`

function Navigation() {
  const { user, signOut } = useAuth()
  const { pathname } = useLocation()
  // The disease list, a disease's results and a candidate page are all part of one analysis.
  const inAnalysis = pathname === '/' || pathname.startsWith('/results') || pathname.startsWith('/candidate')

  return (
    <nav className="nav" aria-label="Main">
      <div className="nav-group">
        <NavLink to="/" className={`nav-link${inAnalysis ? ' active' : ''}`} end>Analysis</NavLink>
        {user?.role === 'admin' && (
          <>
            <NavLink to="/admin/accounts" className={navClass}>Accounts</NavLink>
            <NavLink to="/admin/activity" className={navClass}>Activity log</NavLink>
          </>
        )}
      </div>
      {user && (
        <div className="nav-group nav-user">
          <NavLink to="/profile" className={({ isActive }) => `profile-link${isActive ? ' active' : ''}`}>
            <span className="avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
            <span className="profile-name">{user.username}</span>
            <RoleBadge role={user.role} />
          </NavLink>
          <button type="button" className="nav-link sign-out" onClick={signOut}>Sign out</button>
        </div>
      )}
    </nav>
  )
}

export function Layout({ children }) {
  return (
    <div className="app-shell">
      <header className="topbar">
        <Brand />
        <Navigation />
      </header>
      <main>{children}</main>
      <footer>
        <span lang="ar" dir="rtl">أثر</span>
        <span>ATHAR, an explainable drug-repurposing research platform. Capstone project, Al Hussein Technical University.</span>
      </footer>
    </div>
  )
}

export function ErrorPanel({ message }) {
  return <div className="error-panel" role="alert">{message}</div>
}
