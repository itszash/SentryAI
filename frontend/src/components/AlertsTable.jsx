import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

const SEVERITIES = ['All', 'Critical', 'High', 'Medium', 'Low']
const STATUSES = ['All', 'Open', 'Resolved']

export default function AlertsTable({ alerts = [] }) {
  const navigate = useNavigate()
  const [severity, setSeverity] = useState('All')
  const [status, setStatus] = useState('All')

  const filtered = alerts.filter((a) => {
    const matchSev = severity === 'All' || a.severity === severity
    const matchSta = status === 'All' || a.status === status
    return matchSev && matchSta
  })

  return (
    <div className="table-container">
      <div className="table-header">
        <span className="table-title">Alerts ({filtered.length})</span>
        <div className="filters">
          <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
            {SEVERITIES.map((s) => <option key={s}>{s}</option>)}
          </select>
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty">No alerts match the current filters.</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>User</th>
              <th>Severity</th>
              <th>Type</th>
              <th>Status</th>
              <th>Timestamp</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((alert) => (
              <tr key={alert.id} onClick={() => navigate(`/user/${alert.user_id}`)}>
                <td>{alert.username}</td>
                <td><span className={`badge badge-${alert.severity?.toLowerCase()}`}>{alert.severity}</span></td>
                <td>{alert.alert_type}</td>
                <td><span className={`badge badge-${alert.status?.toLowerCase()}`}>{alert.status}</span></td>
                <td>{new Date(alert.timestamp).toLocaleString()}</td>
                <td>
                  <button className="btn-action" onClick={(e) => { e.stopPropagation(); navigate(`/user/${alert.user_id}`) }}>
                    View
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
