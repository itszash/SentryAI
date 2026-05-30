import { NavLink, useNavigate } from 'react-router-dom'

export default function Navbar() {
  const navigate = useNavigate()
  const role = localStorage.getItem('role') || 'analyst'
  const email = localStorage.getItem('email') || ''

  function logout() {
    localStorage.clear()
    navigate('/')
  }

  return (
    <nav className="navbar">
      <span className="navbar-brand">SentryAI</span>
      <div className="navbar-links">
        <NavLink to="/dashboard">Dashboard</NavLink>
        <NavLink to="/upload">Upload Data</NavLink>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span className="navbar-user">{email} ({role})</span>
        <button className="btn-logout" onClick={logout}>Logout</button>
      </div>
    </nav>
  )
}
