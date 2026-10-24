import { FormEvent, useEffect, useState } from 'react'
import { Check, Pencil, Plus, RefreshCw, Shield, Trash2, Webhook } from 'lucide-react'
import { api, post, put, remove } from '../api'
import { PageHeader } from '../components/Shell'
import { Badge, Empty, Loading, Modal, Notice, Toggle } from '../components/UI'
import { Provider } from '../types'

export default function ProvidersPage() {
  const [items, setItems] = useState<Provider[] | null>(null)
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Provider | null>(null)
  const [notice, setNotice] = useState('')
  const load = () => api<Provider[]>('/api/admin/providers').then(setItems)
  useEffect(() => { void load() }, [])

  const test = async (id: number) => {
    const result = await post<any>(`/api/admin/providers/${id}/test`)
    setNotice(result.success ? 'Configuration is valid. Run a route to test the provider.' : `Validation failed: ${result.error_code}`)
  }
  const removeItem = async (item: Provider) => {
    if (!confirm(`Delete provider "${item.name}"?`)) return
    try { await remove(`/api/admin/providers/${item.id}`); setNotice('Provider deleted.'); await load() } catch (error: any) { setNotice(`Delete failed: ${error.message}`) }
  }

  return <>
    <PageHeader eyebrow="EXTERNAL APIS" title="Providers" description="Store a provider endpoint and its encrypted credential once." action={<button className="button primary" onClick={() => setOpen(true)}><Plus size={17}/>Add provider</button>}/>
    {notice && <Notice type={notice.includes('failed') ? 'danger' : 'success'}>{notice}</Notice>}
    {!items ? <Loading/> : items.length === 0 ? <Empty title="No providers configured" text="Add an HTTPS API provider, then map a controlled route."/> : <div className="card-grid">
      {items.map(item => <article className="entity-card" key={item.id}>
        <header><div className="entity-icon blue"><Webhook/></div><div><h3>{item.name}</h3><span>Generic HTTPS API</span></div><Badge tone={item.enabled ? 'success' : 'neutral'}>{item.enabled ? 'Active' : 'Disabled'}</Badge></header>
        <div className="endpoint-box"><small>BASE URL</small><code>{item.base_url}</code></div>
        <div className="entity-meta"><span><Shield size={15}/>Credential encrypted</span><span>Updated {new Date(item.updated_at).toLocaleDateString()}</span></div>
        <footer className="card-actions"><button className="button subtle" onClick={() => { setEditing(item); setOpen(true) }}><Pencil size={15}/>Edit</button><button className="button subtle" onClick={() => test(item.id)}><RefreshCw size={15}/>Validate</button><button className="button danger-outline" onClick={() => removeItem(item)}><Trash2 size={15}/>Delete</button></footer>
      </article>)}
    </div>}
    {open && <ProviderForm item={editing} onClose={() => { setOpen(false); setEditing(null) }} onSaved={() => { setOpen(false); setEditing(null); void load() }}/>}
  </>
}

function parseHeaders(value: string): Record<string, string> {
  const parsed = JSON.parse(value)
  if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') throw new Error('Static headers must be a JSON object.')
  if (Object.values(parsed).some(item => typeof item !== 'string')) throw new Error('Every static header value must be text.')
  return parsed as Record<string, string>
}

function ProviderForm({ item, onClose, onSaved }: { item:Provider|null; onClose:()=>void; onSaved:()=>void }) {
  const config = item?.config || {}
  const [name, setName] = useState(item?.name || '')
  const [url, setUrl] = useState(item?.base_url || 'https://')
  const [secret, setSecret] = useState('')
  const [authType, setAuthType] = useState(String(config.auth_type ?? 'header'))
  const [authName, setAuthName] = useState(String(config.auth_name ?? 'Authorization'))
  const [authPrefix, setAuthPrefix] = useState(String(config.auth_prefix ?? 'Bearer '))
  const [staticHeaders, setStaticHeaders] = useState(JSON.stringify(config.static_headers || {}, null, 2))
  const [allowPrivate, setAllowPrivate] = useState(Boolean(config.allow_private))
  const [successField, setSuccessField] = useState(String(config.response_success_field ?? ''))
  const [successValue, setSuccessValue] = useState(String(config.response_success_value ?? ''))
  const [idField, setIdField] = useState(String(config.response_id_field ?? ''))
  const [enabled, setEnabled] = useState(item?.enabled ?? true)
  const [error, setError] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const body = {
        name, kind: 'generic_http', base_url: url, ...(secret ? { secret } : {}), enabled,
        config: { auth_type: authType, auth_name: authName, auth_prefix: authType === 'header' ? authPrefix : '', static_headers: parseHeaders(staticHeaders), allow_private: allowPrivate, response_success_field: successField.trim(), response_success_value: successValue, response_id_field: idField.trim() },
      }
      if (item) await put(`/api/admin/providers/${item.id}`, body)
      else await post('/api/admin/providers', body)
      onSaved()
    } catch (err: any) { setError(err.message) }
  }

  return <Modal title={item ? 'Edit HTTPS provider' : 'Add HTTPS provider'} subtitle="The API credential is encrypted before it is stored." onClose={onClose} wide>
    <form className="form-grid" onSubmit={submit}>
      {error && <div className="form-error span-2">{error}</div>}
      <label>Name<input value={name} onChange={event => setName(event.target.value)} placeholder="Messaging provider" required/></label>
      <label>Base URL<input value={url} onChange={event => setUrl(event.target.value)} placeholder="https://api.example.com" required/></label>
      <label className="span-2">API credential<input type="password" value={secret} onChange={event => setSecret(event.target.value)} autoComplete="new-password" required={!item}/><small>{item ? 'Leave empty to keep the current encrypted credential.' : 'It cannot be viewed again after saving.'}</small></label>
      <label>Credential placement<select value={authType} onChange={event => setAuthType(event.target.value)}><option value="header">HTTP header</option><option value="query">Query parameter</option><option value="path">Route path placeholder</option></select></label>
      {authType !== 'path' && <label>{authType === 'header' ? 'Header name' : 'Query parameter'}<input value={authName} onChange={event => setAuthName(event.target.value)} placeholder={authType === 'header' ? 'Authorization' : 'api_key'} required/></label>}
      {authType === 'path' && <div className="form-hint"><strong>Path credential</strong><small>Use <code>{'{{credential}}'}</code> in the route path.</small></div>}
      {authType === 'header' && <label className="span-2">Credential prefix<input value={authPrefix} onChange={event => setAuthPrefix(event.target.value)} placeholder="Bearer "/><small>Leave empty when the provider needs the raw key, such as <code>apiKey</code>.</small></label>}
      <label className="span-2">Static headers (JSON)<textarea className="mono" rows={4} value={staticHeaders} onChange={event => setStaticHeaders(event.target.value)}/><small>Example: {'{ "accept-language": "fa" }'}. Content-Type is selected on the route.</small></label>
      <label>Success response field<input className="mono" value={successField} onChange={event => setSuccessField(event.target.value)} placeholder="status"/><small>JSON field or dotted path. Empty means HTTP status only.</small></label>
      <label>Expected value<input className="mono" value={successValue} onChange={event => setSuccessValue(event.target.value)} placeholder="success"/><small>Required when a success field is set; exact match.</small></label>
      <label className="span-2">Message ID response field<input className="mono" value={idField} onChange={event => setIdField(event.target.value)} placeholder="referenceID"/><small>Optional JSON field used to display the provider's reference number.</small></label>
      <div className="span-2"><Toggle checked={allowPrivate} onChange={setAllowPrivate} label="Allow a private-network upstream (trusted internal APIs only)"/></div>
      <div className="span-2"><Toggle checked={enabled} onChange={setEnabled} label="Provider enabled"/></div>
      <div className="form-actions span-2"><button type="button" className="button subtle" onClick={onClose}>Cancel</button><button className="button primary"><Check size={16}/>{item ? 'Save changes' : 'Save provider'}</button></div>
    </form>
  </Modal>
}
