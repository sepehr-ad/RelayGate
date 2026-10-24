import { Fragment, useEffect, useState } from 'react'
import { ChevronDown, ChevronRight, RefreshCw, Search } from 'lucide-react'
import { api } from '../api'
import { PageHeader } from '../components/Shell'
import { Badge, Loading } from '../components/UI'
import { RequestLog } from '../types'

function Shape({ shape }: { shape: Record<string, string> | null }) {
  if (!shape) return <span className="muted">Unavailable for this request</span>
  const entries = Object.entries(shape)
  if (!entries.length) return <span className="muted">No fields</span>
  return <div className="shape-list">{entries.map(([name, type]) => <span key={name}><code>{name}</code><small>{type}</small></span>)}</div>
}

export default function RequestsPage() {
  const [items, setItems] = useState<RequestLog[] | null>(null)
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [expanded, setExpanded] = useState<number | null>(null)
  const load = () => api<RequestLog[]>(`/api/admin/logs/requests?limit=250${status ? `&status=${status}` : ''}`).then(setItems)
  useEffect(() => { void load() }, [status])
  const filtered = (items || []).filter(item => [item.route_slug, item.client_name, item.provider_name, item.request_id].some(value => value.toLowerCase().includes(query.toLowerCase())))

  return <>
    <PageHeader eyebrow="OBSERVABILITY" title="Request logs" description="Inspect provider outcomes and request field types. Message content and credentials are never stored here." action={<button className="button subtle" onClick={() => { void load() }}><RefreshCw size={16}/>Refresh</button>}/>
    <div className="filter-bar"><div className="search-box"><Search size={17}/><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search request, route, client or provider"/></div><select value={status} onChange={event => setStatus(event.target.value)}><option value="">All outcomes</option><option value="success">Success</option><option value="failed">Failed</option><option value="rejected">Rejected</option></select></div>
    {!items ? <Loading/> : <section className="panel table-panel"><div className="table-wrap"><table><thead><tr><th>Time</th><th>Request ID</th><th>Route</th><th>Client</th><th>Provider</th><th>Recipient</th><th>Status</th><th>Provider HTTP</th><th>Details</th></tr></thead><tbody>
      {filtered.map(item => <Fragment key={item.id}>
        <tr><td>{new Date(item.created_at).toLocaleString()}</td><td><code title={item.request_id}>{item.request_id.slice(0, 8)}</code></td><td className="mono">{item.route_slug}</td><td>{item.client_name}</td><td>{item.provider_name}</td><td className="mono">{item.receptor_masked || '—'}</td><td><Badge tone={item.status === 'success' ? 'success' : 'danger'}>{item.status}</Badge></td><td>{item.provider_status || '—'}</td><td><button className="button subtle" aria-expanded={expanded === item.id} onClick={() => setExpanded(expanded === item.id ? null : item.id)}>{expanded === item.id ? <ChevronDown size={15}/> : <ChevronRight size={15}/>}Inspect</button></td></tr>
        {expanded === item.id && <tr className="request-detail-row"><td colSpan={9}><div className="request-detail">
          <div className="detail-facts"><div><small>REQUEST ID</small><code>{item.request_id}</code></div><div><small>SOURCE IP</small><code>{item.source_ip}</code></div><div><small>GATEWAY HTTP</small><strong>{item.http_status}</strong></div><div><small>PROVIDER HTTP</small><strong>{item.provider_status || '—'}</strong></div><div><small>RESPONSE CHECK</small><strong>{item.response_check || '—'}</strong></div><div><small>PROVIDER MESSAGE ID</small><code>{item.provider_message_id || '—'}</code></div><div><small>ERROR CODE</small><code>{item.error_code || '—'}</code></div><div><small>LATENCY</small><strong>{item.latency_ms} ms</strong></div></div>
          <div className="detail-shapes"><div><h4>Incoming fields</h4><Shape shape={item.request_shape}/></div><div><h4>Provider fields</h4><Shape shape={item.outbound_shape}/></div><div><h4>Missing mapped inputs</h4>{item.missing_fields?.length ? <div className="shape-list">{item.missing_fields.map(name => <span key={name}><code>{name}</code></span>)}</div> : <span className="muted">None recorded</span>}</div></div>
          <p>Field names and types only. No message body, OTP, credential or raw provider response is saved.</p>
        </div></td></tr>}
      </Fragment>)}
    </tbody></table></div><div className="table-footer">Showing {filtered.length} of {items.length} recent requests</div></section>}
  </>
}
