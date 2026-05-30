import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
} from 'recharts'
import Navbar from '../components/Navbar'
import api from '../api'

function riskColor(score) {
  if (score >= 70) return 'risk-high'
  if (score >= 40) return 'risk-medium'
  return 'risk-low'
}

export default function UserDetail() {
  const { id } = useParams()
  const [user, setUser]         = useState(null)
  const [timeline, setTimeline] = useState([])
  const [riskTrend, setRiskTrend] = useState([])
  const [alerts, setAlerts]     = useState([])
  const [commands, setCommands] = useState({ commands: [], total: 0, suspicious_total: 0 })
  const [cmdPage, setCmdPage]   = useState(1)
  const [drift, setDrift]       = useState(null)
  const [activeTab, setActiveTab] = useState('timeline')
  const [loading, setLoading]   = useState(true)

  useEffect(() => {
    async function load() {
      try {
        const [uRes, tRes, rRes, aRes, cRes, dRes] = await Promise.all([
          api.get(`/users/${id}`),
          api.get(`/users/${id}/timeline`),
          api.get(`/users/${id}/risk-trend`),
          api.get(`/users/${id}/alerts`),
          api.get(`/users/${id}/commands?page=1&per_page=50`),
          api.get(`/users/${id}/drift`),
        ])
        setUser(uRes.data)
        setTimeline(tRes.data)
        setRiskTrend(rRes.data)
        setAlerts(aRes.data)
        setCommands(cRes.data)
        setDrift(dRes.data)
      } catch (err) {
        console.error('Failed to load user', err)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [id])

  async function loadCommandPage(page) {
    try {
      const res = await api.get(`/users/${id}/commands?page=${page}&per_page=50`)
      setCommands(res.data)
      setCmdPage(page)
    } catch (err) {
      console.error('Failed to load commands page', err)
    }
  }

  if (loading) return <div className="page"><Navbar /><div className="content">Loading...</div></div>
  if (!user) return <div className="page"><Navbar /><div className="content">User not found.</div></div>

  const totalCmdPages = Math.max(1, Math.ceil(commands.total / 50))

  return (
    <div className="page">
      <Navbar />
      <div className="content">
        <Link to="/dashboard" className="back-link">← Back to Dashboard</Link>

        <div className="user-header">
          <div>
            <div className="user-name">{user.username}</div>
            <div style={{ fontSize: 13, color: '#888', marginTop: 4 }}>{user.department} &mdash; {user.email}</div>
          </div>
          <div className={`risk-score-badge ${riskColor(user.risk_score)}`}>
            Risk Score: {user.risk_score}
          </div>
        </div>

        {/* Tabs */}
        <div className="tab-bar">
          {['timeline', 'commands', 'alerts', 'drift'].map((tab) => (
            <button
              key={tab}
              className={`tab-btn${activeTab === tab ? ' tab-active' : ''}`}
              onClick={() => setActiveTab(tab)}
            >
              {tab === 'timeline' && 'Activity Timeline'}
              {tab === 'commands' && `Commands ${commands.total > 0 ? `(${commands.total})` : ''}`}
              {tab === 'alerts'   && `Alerts (${alerts.length})`}
              {tab === 'drift'    && 'Drift Analysis'}
            </button>
          ))}
        </div>

        {/* Risk Score Trend — always visible */}
        <div className="section-card" style={{ marginBottom: 24 }}>
          <h3>Risk Score Trend</h3>
          {riskTrend.length === 0 ? (
            <div className="empty">No trend data available.</div>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={riskTrend}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line type="monotone" dataKey="score" stroke="#e63946" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Tab: Timeline */}
        {activeTab === 'timeline' && (
          <div className="section-card">
            <h3>Activity Timeline</h3>
            {timeline.length === 0 ? (
              <div className="empty">No activity recorded.</div>
            ) : (
              <ul className="timeline">
                {timeline.map((item, i) => (
                  <li key={i} className="timeline-item">
                    <div className="timeline-dot" />
                    <div>
                      <div className="timeline-time">{new Date(item.timestamp).toLocaleString()}</div>
                      <div className="timeline-event">{item.event_type}: {item.description}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Tab: Commands */}
        {activeTab === 'commands' && (
          <div className="table-container">
            <div className="table-header">
              <span className="table-title">Command Activity</span>
              <div style={{ display: 'flex', gap: 16, fontSize: 13, color: '#6b7280' }}>
                <span>Total: <strong>{commands.total}</strong></span>
                <span style={{ color: commands.suspicious_total > 0 ? '#dc2626' : 'inherit' }}>
                  Suspicious: <strong>{commands.suspicious_total}</strong>
                </span>
              </div>
            </div>
            {commands.commands.length === 0 ? (
              <div className="empty">No command logs for this user.</div>
            ) : (
              <>
                <table>
                  <thead>
                    <tr>
                      <th>Timestamp</th>
                      <th>Command</th>
                      <th>Hostname</th>
                      <th>Flag</th>
                    </tr>
                  </thead>
                  <tbody>
                    {commands.commands.map((c) => (
                      <tr key={c.id} style={c.is_suspicious ? { background: '#fff5f5' } : {}}>
                        <td style={{ whiteSpace: 'nowrap', fontSize: 12 }}>
                          {c.timestamp ? new Date(c.timestamp).toLocaleString() : '—'}
                        </td>
                        <td>
                          <code style={{ fontSize: 12, wordBreak: 'break-all' }}>{c.command}</code>
                        </td>
                        <td style={{ fontSize: 12, color: '#6b7280' }}>{c.hostname || '—'}</td>
                        <td>
                          {c.is_suspicious && (
                            <span className="badge badge-critical">Suspicious</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {totalCmdPages > 1 && (
                  <div className="pagination">
                    <button
                      className="btn-page"
                      disabled={cmdPage === 1}
                      onClick={() => loadCommandPage(cmdPage - 1)}
                    >
                      ← Prev
                    </button>
                    <span style={{ fontSize: 13, color: '#6b7280' }}>
                      Page {cmdPage} of {totalCmdPages}
                    </span>
                    <button
                      className="btn-page"
                      disabled={cmdPage === totalCmdPages}
                      onClick={() => loadCommandPage(cmdPage + 1)}
                    >
                      Next →
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* Tab: Drift Analysis */}
        {activeTab === 'drift' && (
          <div className="section-card">
            <h3>Behavioral Drift Analysis</h3>
            {!drift || !drift.available ? (
              <div className="empty">{drift?.reason || 'Drift analysis unavailable.'}</div>
            ) : (
              <>
                {/* Score header */}
                <div style={{ display: 'flex', alignItems: 'center', gap: 24, marginBottom: 24 }}>
                  <div style={{ textAlign: 'center' }}>
                    <div style={{ fontSize: 36, fontWeight: 700, color: drift.composite_score >= 50 ? '#dc2626' : drift.composite_score >= 25 ? '#f59e0b' : '#16a34a' }}>
                      {drift.composite_score}
                    </div>
                    <div style={{ fontSize: 12, color: '#6b7280' }}>Drift Score / 100</div>
                  </div>
                  <div>
                    <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 4 }}>
                      {drift.is_drifted ? '⚠ Significant Behavioral Drift Detected' : '✓ Behavior Within Normal Range'}
                    </div>
                    <div style={{ fontSize: 13, color: '#6b7280' }}>
                      {drift.drifted_count} of {drift.features?.length} features exceed normal thresholds
                    </div>
                    <div style={{ fontSize: 12, color: '#9ca3af', marginTop: 4 }}>
                      Scores compare user vs population baseline (CERT r1 training set)
                    </div>
                  </div>
                </div>

                {/* Radar chart */}
                {drift.radar && drift.radar.length > 0 && (
                  <div style={{ marginBottom: 24 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8, color: '#374151' }}>Key Features — Deviation from Normal (50 = threshold)</div>
                    <ResponsiveContainer width="100%" height={280}>
                      <RadarChart data={drift.radar}>
                        <PolarGrid />
                        <PolarAngleAxis dataKey="feature" tick={{ fontSize: 11 }} />
                        <PolarRadiusAxis angle={30} domain={[0, 100]} tick={{ fontSize: 10 }} tickCount={4} />
                        <Radar
                          name="Drift"
                          dataKey="value"
                          stroke="#e63946"
                          fill="#e63946"
                          fillOpacity={0.3}
                        />
                        <Tooltip formatter={(v) => [`${v.toFixed(1)}`, 'Drift %']} />
                      </RadarChart>
                    </ResponsiveContainer>
                  </div>
                )}

                {/* Per-feature table */}
                <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8, color: '#374151' }}>All Features</div>
                <table>
                  <thead>
                    <tr>
                      <th>Feature</th>
                      <th>Z-Score</th>
                      <th>Threshold</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {drift.features.map((f) => (
                      <tr key={f.name} style={f.drifted ? { background: '#fff5f5' } : {}}>
                        <td style={{ fontWeight: f.drifted ? 600 : 400 }}>{f.label}</td>
                        <td style={{ fontFamily: 'monospace', color: f.z_score > 0 ? (f.drifted ? '#dc2626' : '#374151') : '#9ca3af' }}>
                          {f.z_score > 0 ? '+' : ''}{f.z_score.toFixed(2)}σ
                        </td>
                        <td style={{ color: '#6b7280' }}>±{f.threshold.toFixed(1)}σ</td>
                        <td>
                          {f.drifted
                            ? <span className="badge badge-high">Drifted</span>
                            : <span className="badge badge-open" style={{ background: '#dcfce7', color: '#166534' }}>Normal</span>
                          }
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>
        )}

        {/* Tab: Alerts */}
        {activeTab === 'alerts' && (
          <div className="table-container">
            <div className="table-header">
              <span className="table-title">Anomalies & Alerts ({alerts.length})</span>
            </div>
            {alerts.length === 0 ? (
              <div className="empty">No alerts for this user.</div>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Severity</th>
                    <th>Status</th>
                    <th>Score</th>
                    <th>Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {alerts.map((a) => (
                    <tr key={a.id}>
                      <td>{a.alert_type}</td>
                      <td><span className={`badge badge-${a.severity?.toLowerCase()}`}>{a.severity}</span></td>
                      <td><span className={`badge badge-${a.status?.toLowerCase()}`}>{a.status}</span></td>
                      <td>{a.anomaly_score?.toFixed(3)}</td>
                      <td>{new Date(a.timestamp).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
