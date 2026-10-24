import { FormEvent, useEffect, useState } from 'react'
import { ArrowRight, Braces, Pencil, Plus, Route as RouteIcon, Trash2 } from 'lucide-react'
import { api, post, put, remove } from '../api'
import { PageHeader } from '../components/Shell'
import { Badge, Empty, Loading, Modal, Notice, Toggle } from '../components/UI'
import { Client, Provider, Route } from '../types'

export default function RoutesPage() {
  const [items, setItems] = useState<Route[] | null>(null)
  const [clients, setClients] = useState<Client[]>([])
  const [providers, setProviders] = useState<Provider[]>([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Route | null>(null)
  const [notice, setNotice] = useState('')
  const load = () => Promise.all([api<Route[]>('/api/admin/routes'), api<Client[]>('/api/admin/clients'), api<Provider[]>('/api/admin/providers')]).then(([routes, clientItems, providerItems]) => { setItems(routes); setClients(clientItems); setProviders(providerItems) })
  useEffect(() => { void load() }, [])
  const clientName = (id: number) => clients.find(item => item.id === id)?.name || `Client #${id}`
  const providerName = (id: number) => providers.find(item => item.id === id)?.name || `Provider #${id}`
  const removeItem = async (item: Route) => {
    if (!confirm(`Delete route "${item.name}"? Request logs will be kept.`)) return
    try { await remove(`/api/admin/routes/${item.id}`); setNotice('Route deleted.'); await load() } catch (error: any) { setNotice(`Delete failed: ${error.message}`) }
  }

  return <>
    <PageHeader eyebrow="CONTROLLED MAPPINGS" title="Routes" description="Map each client request to one approved provider endpoint." action={<button className="button primary" onClick={() => setOpen(true)} disabled={!clients.length || !providers.length}><Plus size={17}/>Create route</button>}/>
    {notice && <Notice type={notice.includes('failed') ? 'danger' : 'success'}>{notice}</Notice>}
    {!items ? <Loading/> : items.length === 0 ? <Empty title="No routes created" text="Add a provider and client first, then create a route."/> : <div className="route-list">
      {items.map(item => <article className="route-card" key={item.id}>
        <div className="route-top"><div className="route-glyph"><RouteIcon size={20}/></div><div><h3>{item.name}</h3><code>{item.method} /v1/routes/{item.slug}</code></div><Badge tone={item.enabled ? 'success' : 'neutral'}>{item.enabled ? 'Enabled' : 'Disabled'}</Badge></div>
        <div className="route-flow"><div><small>CLIENT</small><strong>{clientName(item.client_id)}</strong></div><ArrowRight size={18}/><div><small>METHOD / FORMAT</small><strong>{item.method} · {item.payload_format}</strong></div><ArrowRight size={18}/><div><small>PROVIDER</small><strong>{providerName(item.provider_id)}</strong></div></div>
        <footer><span><Braces size={15}/>{Object.keys(item.input_mapping).length} mapped fields</span><span>Response: {item.response_mode}</span><button className="button subtle route-delete" onClick={() => { setEditing(item); setOpen(true) }}><Pencil size={15}/>Edit</button><button className="button danger-outline" onClick={() => removeItem(item)}><Trash2 size={15}/>Delete</button></footer>
      </article>)}
    </div>}
    {open && <RouteForm item={editing} clients={clients} providers={providers} onClose={() => { setOpen(false); setEditing(null) }} onSaved={() => { setOpen(false); setEditing(null); void load() }}/>}
  </>
}

function parseObject(value: string, label: string): Record<string, unknown> {
  const parsed = JSON.parse(value)
  if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') throw new Error(`${label} must be a JSON object.`)
  return parsed
}

function RouteForm({ item, clients, providers, onClose, onSaved }: { item:Route|null; clients:Client[]; providers:Provider[]; onClose:()=>void; onSaved:()=>void }) {
  const [name, setName] = useState(item?.name || '')
  const [slug, setSlug] = useState(item?.slug || '')
  const [clientId, setClientId] = useState(item?.client_id || clients[0]?.id || 0)
  const [providerId, setProviderId] = useState(item?.provider_id || providers[0]?.id || 0)
  const [method, setMethod] = useState(item?.method || 'POST')
  const [payloadFormat, setPayloadFormat] = useState(item?.payload_format || 'json')
  const [path, setPath] = useState(item?.path || '/send')
  const [mapping, setMapping] = useState(JSON.stringify(item?.input_mapping || {}, null, 2))
  const [fixedValues, setFixedValues] = useState(JSON.stringify(item?.fixed_values || {}, null, 2))
  const [recipientField, setRecipientField] = useState(item?.recipient_field || '')
  const [responseMode, setResponseMode] = useState(item?.response_mode || 'json')
  const [enabled, setEnabled] = useState(item?.enabled ?? true)
  const [error, setError] = useState('')
  const selectMethod = (value: string) => { setMethod(value); if (value === 'GET') setPayloadFormat('query') }
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const inputMapping = parseObject(mapping, 'Input mapping')
      if (Object.values(inputMapping).some(value => typeof value !== 'string')) throw new Error('Every input mapping value must be a field name string.')
      const body = { name, client_id: clientId, provider_id: providerId, operation: 'generic', method, path, input_mapping: inputMapping, fixed_values: parseObject(fixedValues, 'Fixed values'), payload_format: payloadFormat, response_mode: responseMode, recipient_field: recipientField.trim() || null, max_body_bytes: item?.max_body_bytes || 16384, enabled }
      if (item) await put(`/api/admin/routes/${item.id}`, body)
      else await post('/api/admin/routes', { ...body, slug })
      onSaved()
    } catch (err: any) { setError(err.message) }
  }

  return <Modal title={item ? 'Edit route' : 'Create route'} subtitle="The route fixes the provider destination, method, format and values the caller cannot choose." onClose={onClose} wide>
    <form className="form-grid" onSubmit={submit}>
      {error && <div className="form-error span-2">{error}</div>}
      <label>Display name<input value={name} onChange={event => { setName(event.target.value); if (!slug) setSlug(event.target.value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')) }} required/></label>
      <label>Route slug<input className="mono" value={slug} onChange={event => setSlug(event.target.value.toLowerCase())} readOnly={Boolean(item)} required/><small>{item ? 'Endpoint stays stable when editing.' : 'Used in the public gateway URL.'}</small></label>
      <label>Client<select value={clientId} onChange={event => setClientId(Number(event.target.value))}>{clients.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Provider<select value={providerId} onChange={event => setProviderId(Number(event.target.value))}>{providers.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>HTTP method<select value={method} onChange={event => selectMethod(event.target.value)}><option>GET</option><option>POST</option><option>PUT</option><option>PATCH</option><option>DELETE</option></select></label>
      <label>Provider request format<select value={payloadFormat} onChange={event => setPayloadFormat(event.target.value)}><option value="json">JSON body</option><option value="form">Form URL-encoded</option><option value="query">Query parameters</option></select></label>
      <label className="span-2">Upstream path<input className="mono" value={path} onChange={event => setPath(event.target.value)} placeholder="/v1/messages" required/><small>For a path credential, include <code>{'{{credential}}'}</code>; example: <code>/v1/{'{{credential}}'}/send</code>.</small></label>
      <label>Input mapping (JSON)<textarea className="mono" rows={7} value={mapping} onChange={event => setMapping(event.target.value)}/><small>Incoming field → provider field. Arrays are supported for JSON and form routes.</small></label>
      <label>Fixed values (JSON)<textarea className="mono" rows={7} value={fixedValues} onChange={event => setFixedValues(event.target.value)}/><small>Values only the route administrator can set.</small></label>
      <label>Recipient input field<input className="mono" value={recipientField} onChange={event => setRecipientField(event.target.value)} placeholder="mobile"/><small>Optional; only a masked value appears in request logs.</small></label>
      <label>Gateway response<select value={responseMode} onChange={event => setResponseMode(event.target.value)}><option value="json">Standard JSON</option><option value="plain">Plain success/failure</option></select></label>
      <div className="span-2"><Toggle checked={enabled} onChange={setEnabled} label="Route enabled"/></div>
      <div className="route-preview span-2"><small>GATEWAY ENDPOINT</small><code>{method} /v1/routes/{slug || 'route-slug'}</code><small>The caller sends the selected method to this route.</small></div>
      <div className="form-actions span-2"><button type="button" className="button subtle" onClick={onClose}>Cancel</button><button className="button primary">{item ? 'Save changes' : 'Create route'}</button></div>
    </form>
  </Modal>
}
