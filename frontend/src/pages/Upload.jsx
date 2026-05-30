import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Navbar from '../components/Navbar'
import api from '../api'

const LOG_TYPES = [
  { key: 'auth',    label: 'Auth Logs',        desc: 'Login/logout events, failed authentications' },
  { key: 'file',    label: 'File Access Logs',  desc: 'File read/write/delete operations' },
  { key: 'command', label: 'Command Logs',      desc: 'System commands and process executions' },
]

const SEVERITY_COLOR = {
  Critical: '#dc2626',
  High:     '#ea580c',
  Medium:   '#d97706',
  Low:      '#16a34a',
}

function AnalysisResult({ analysis }) {
  const navigate = useNavigate()
  if (!analysis) return null

  const { users_scored, new_alerts, alerts, model, note } = analysis

  return (
    <div className="analysis-result">
      <h3>Analysis Complete</h3>

      {note && <p className="analysis-note">{note}</p>}

      <div className="analysis-stats">
        <div className="analysis-stat">
          <span className="stat-number">{users_scored}</span>
          <span className="stat-label">Users Scored</span>
        </div>
        <div className="analysis-stat">
          <span className="stat-number" style={{ color: new_alerts > 0 ? '#dc2626' : '#16a34a' }}>
            {new_alerts}
          </span>
          <span className="stat-label">New Alerts</span>
        </div>
        <div className="analysis-stat">
          <span className="stat-number" style={{ fontSize: '0.75rem', color: '#6b7280' }}>
            {model?.replace('+', ' + ')}
          </span>
          <span className="stat-label">Model Used</span>
        </div>
      </div>

      {alerts && alerts.length > 0 && (
        <div className="analysis-alerts">
          <h4>Generated Alerts</h4>
          <table className="mini-alerts-table">
            <thead>
              <tr>
                <th>User</th>
                <th>Type</th>
                <th>Score</th>
                <th>Severity</th>
              </tr>
            </thead>
            <tbody>
              {alerts.map((a, i) => (
                <tr key={i}>
                  <td>{a.user}</td>
                  <td>{a.type}</td>
                  <td>{a.score}</td>
                  <td>
                    <span
                      className="severity-badge"
                      style={{ background: SEVERITY_COLOR[a.severity] || '#6b7280' }}
                    >
                      {a.severity}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <button className="btn-view-dashboard" onClick={() => navigate('/dashboard')}>
        View Dashboard →
      </button>
    </div>
  )
}

function UploadSection({ logType, onAnalysis }) {
  const [file, setFile]     = useState(null)
  const [status, setStatus] = useState(null)   // null | 'loading' | 'success' | 'error'
  const [message, setMessage] = useState('')

  async function handleUpload() {
    if (!file) return
    setStatus('loading')
    setMessage('Uploading and running analysis...')

    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await api.post(`/upload/${logType.key}`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
      setStatus('success')
      const rows = res.data.rows_processed || 0
      setMessage(`${rows} records ingested.`)
      if (res.data.analysis) {
        onAnalysis(res.data.analysis)
      }
    } catch (err) {
      setStatus('error')
      setMessage(err.response?.data?.message || 'Upload failed. Check file format.')
    }
  }

  return (
    <div className="upload-card">
      <h3>{logType.label}</h3>
      <p>{logType.desc} — accepts CSV or JSON</p>
      <div className="upload-row">
        <input
          type="file"
          accept=".csv,.json"
          onChange={(e) => { setFile(e.target.files[0]); setStatus(null) }}
        />
        <button
          className="btn-upload"
          onClick={handleUpload}
          disabled={!file || status === 'loading'}
        >
          {status === 'loading' ? 'Analysing...' : 'Upload & Analyse'}
        </button>
      </div>
      {status && (
        <div className={`status-msg status-${status}`}>{message}</div>
      )}
      {status === 'success' && file?.errors?.length > 0 && (
        <ul className="upload-errors">
          {file.errors.map((e, i) => <li key={i}>{e}</li>)}
        </ul>
      )}
    </div>
  )
}

export default function Upload() {
  const [analysis, setAnalysis] = useState(null)

  return (
    <div className="page">
      <Navbar />
      <div className="content">
        <div className="page-header">
          <h1>Upload Log Data</h1>
          <p>Upload CSV or JSON files. Anomaly detection runs automatically after each upload.</p>
        </div>
        <div className="upload-sections">
          {LOG_TYPES.map((lt) => (
            <UploadSection key={lt.key} logType={lt} onAnalysis={setAnalysis} />
          ))}
        </div>
        <AnalysisResult analysis={analysis} />
      </div>
    </div>
  )
}
