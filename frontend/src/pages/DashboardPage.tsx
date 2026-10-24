import { useEffect, useState } from 'react'
import { Activity, Cable, CheckCircle2, Clock3, RefreshCw, Route as RouteIcon, ShieldCheck, XCircle } from 'lucide-react'
import { api } from '../api'
import { Badge, Loading } from '../components/UI'
import { PageHeader } from '../components/Shell'
import { DashboardData } from '../types'

function Metric({ label, value, detail, icon:Icon, tone='green' }: any) {
  return <article className="metric-card"><div className={`metric-icon ${tone}`}><Icon size={20}/></div><div><span>{label}</span><strong>{value}</strong><small>{detail}</small></div></article>
}

export default function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [windowHours, setWindowHours] = useState<0 | 24 | 168 | 720>(24)
  const [refresh, setRefresh] = useState(0)
  const [error, setError] = useState('')
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const periodLabel = {0:'All retained history', 24:'Last 24 hours', 168:'Last 7 days', 720:'Last 30 days'}[windowHours]
  useEffect(() => {
    let active = true
    setData(null)
    setError('')
    const load = () => {
      api<DashboardData>(`/api/admin/dashboard?window_hours=${windowHours}`)
        .then(result => { if (active) { setData(result); setError(''); setUpdatedAt(new Date()) } })
        .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load dashboard') })
    }
    load()
    const interval = window.setInterval(load, 30000)
    return () => { active = false; window.clearInterval(interval) }
  }, [windowHours, refresh])
  const action = <div className="dashboard-controls"><label className="muted" htmlFor="dashboard-period">Period</label><select id="dashboard-period" aria-label="Dashboard period" value={windowHours} onChange={event => setWindowHours(Number(event.target.value) as 0 | 24 | 168 | 720)}><option value={24}>24 hours</option><option value={168}>7 days</option><option value={720}>30 days</option><option value={0}>All time</option></select><button className="button subtle" onClick={() => setRefresh(value => value + 1)}><RefreshCw size={15}/>Refresh</button></div>
  if (!data && !error) return <><PageHeader eyebrow="DASHBOARD" title="RelayGate" description="Secure API routing, credentials and request monitoring." action={action}/><Loading/></>
  if (!data) return <><PageHeader eyebrow="DASHBOARD" title="RelayGate" description="Secure API routing, credentials and request monitoring." action={action}/><div role="alert" className="dashboard-error">{error}</div></>
  const max = Math.max(1, ...data.requests_by_client.map(item=>item.count))
  return <>
    <PageHeader eyebrow="DASHBOARD" title="RelayGate" description="Secure API routing, credentials and request monitoring." action={action}/>
    <div className="dashboard-period-note">{periodLabel} · Updates every 30 seconds{updatedAt ? ` · Updated ${updatedAt.toLocaleTimeString()}` : ''}{error && <span role="alert"> · Refresh failed: {error}</span>}</div>
    <section className="metric-grid">
      <Metric label="Total requests" value={data.total_requests.toLocaleString()} detail={periodLabel} icon={Activity}/>
      <Metric label="Success rate" value={data.success_rate === null ? '—' : `${data.success_rate}%`} detail={`${data.successful_requests} accepted`} icon={CheckCircle2}/>
      <Metric label="Failed" value={data.failed_requests.toLocaleString()} detail="Requires review" icon={XCircle} tone="red"/>
      <Metric label="Average latency" value={data.average_latency_ms === null ? '—' : `${data.average_latency_ms} ms`} detail="Gateway to provider" icon={Clock3} tone="blue"/>
    </section>
    <section className="dashboard-grid">
      <article className="panel traffic-panel"><div className="panel-head"><div><span className="panel-kicker">TRAFFIC DISTRIBUTION</span><h2>Requests by client</h2></div><span className="muted">{periodLabel}</span></div>
        <div className="bar-list">{data.requests_by_client.length ? data.requests_by_client.map((item,index)=><div className="bar-row" key={item.name}><span className="bar-rank">{String(index+1).padStart(2,'0')}</span><strong>{item.name}</strong><div className="bar-track"><span style={{width:`${Math.max(3,item.count/max*100)}%`}}/></div><b>{item.count}</b></div>) : <div className="quiet-state">No requests in this period. Choose another period to view earlier traffic.</div>}</div>
      </article>
      <article className="panel system-panel"><div className="panel-head"><div><span className="panel-kicker">CONFIGURATION</span><h2>Active surface</h2></div></div>
        <div className="system-stat"><div><RouteIcon size={20}/><span>Enabled routes</span></div><strong>{data.active_routes}</strong></div>
        <div className="system-stat"><div><Cable size={20}/><span>Active providers</span></div><strong>{data.active_providers}</strong></div>
        <div className="security-note"><ShieldMark/><div><strong>Secrets protected</strong><span>Provider credentials are encrypted at rest.</span></div></div>
      </article>
    </section>
    <section className="panel recent-panel"><div className="panel-head"><div><span className="panel-kicker">RECENT ACTIVITY</span><h2>Latest gateway requests</h2><small className="muted">Across all dates; cards above use the selected period.</small></div><a href="/requests" className="text-link">View all</a></div>
      <div className="table-wrap"><table><thead><tr><th>Time</th><th>Route</th><th>Client</th><th>Provider</th><th>Status</th><th>Latency</th></tr></thead><tbody>{data.recent_requests.map(item=><tr key={item.id}><td>{new Date(item.created_at).toLocaleString()}</td><td className="mono">{item.route_slug}</td><td>{item.client_name}</td><td>{item.provider_name}</td><td><Badge tone={item.status==='success'?'success':'danger'}>{item.status}</Badge></td><td>{item.latency_ms} ms</td></tr>)}</tbody></table></div>
    </section>
  </>
}

function ShieldMark(){ return <div className="shield-mark"><ShieldCheck size={21}/></div> }
