import { useEffect, useState } from 'react'
import Navbar from '../components/Navbar'
import SummaryCard from '../components/SummaryCard'
import AlertsTable from '../components/AlertsTable'
import api from '../api'

export default function Dashboard() {
  const [summary, setSummary] = useState(null)
  const [alerts, setAlerts] = useState([])
  const [loading, setLoading] = useState(true)
  const [training, setTraining] = useState(false)
  const [trainResult, setTrainResult] = useState(null)

  useEffect(() => {
    async function load() {
      try {
        const [sumRes, alertsRes] = await Promise.all([
          api.get('/dashboard/summary'),
          api.get('/dashboard/alerts')
        ])
        setSummary(sumRes.data)
        setAlerts(alertsRes.data)
      } catch (err) {
        console.error('Failed to load dashboard', err)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  async function trainModel() {
    setTraining(true)
    setTrainResult(null)
    try {
      const res = await api.post('/model/train')
      setTrainResult({ ok: true, msg: `Scored ${res.data.users_scored} users · ${res.data.new_alerts} new alerts · model: ${res.data.model}` })
      // Refresh summary after training
      const sumRes = await api.get('/dashboard/summary')
      setSummary(sumRes.data)
    } catch (err) {
      setTrainResult({ ok: false, msg: err.response?.data?.error || 'Training failed' })
    } finally {
      setTraining(false)
    }
  }

  return (
    <div className="page">
      <Navbar />
      <div className="content">
        <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <h1>Dashboard</h1>
            <p>Overview of monitored users and detected anomalies.</p>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 6 }}>
            <button
              onClick={trainModel}
              disabled={training}
              style={{
                padding: '8px 20px', background: training ? '#9ca3af' : '#1d4ed8',
                color: '#fff', border: 'none', borderRadius: 6, cursor: training ? 'not-allowed' : 'pointer',
                fontWeight: 600, fontSize: 14,
              }}
            >
              {training ? 'Training…' : 'Train Model'}
            </button>
            {trainResult && (
              <div style={{ fontSize: 12, color: trainResult.ok ? '#16a34a' : '#dc2626', maxWidth: 340, textAlign: 'right' }}>
                {trainResult.msg}
              </div>
            )}
          </div>
        </div>

        <div className="cards-row">
          <SummaryCard
            label="Users Monitored"
            value={loading ? '...' : summary?.users_monitored}
            color="blue"
          />
          <SummaryCard
            label="Anomalies Found"
            value={loading ? '...' : summary?.anomalies_found}
            color="orange"
          />
          <SummaryCard
            label="High-Risk Users"
            value={loading ? '...' : summary?.high_risk_users}
            color="red"
          />
          <SummaryCard
            label="Commands Logged"
            value={loading ? '...' : summary?.cmd_total}
            color="blue"
          />
          <SummaryCard
            label="Suspicious Commands"
            value={loading ? '...' : summary?.suspicious_total}
            color="orange"
          />
        </div>

        <AlertsTable alerts={alerts} />
      </div>
    </div>
  )
}
