import { FormEvent, useEffect, useState } from 'react'
import { Copy, KeyRound, Network, Pencil, Plus, RefreshCw, Server, Trash2 } from 'lucide-react'
import { api, post, put, remove } from '../api'
import { PageHeader } from '../components/Shell'
import { Badge, Empty, Loading, Modal, Notice, Toggle } from '../components/UI'
import { Client } from '../types'

export default function ClientsPage() {
  const [items, setItems] = useState<Client[] | null>(null)
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Client | null>(null)
  const [revealed, setRevealed] = useState('')
  const [notice, setNotice] = useState('')
  const load = () => api<Client[]>('/api/admin/clients').then(setItems)
  useEffect(() => { void load() }, [])

  const rotate = async (id: number) => {
    if (!confirm('Rotate this key? The previous key will stop working immediately.')) return
    const result = await post<any>(`/api/admin/clients/${id}/rotate-key`)
    setRevealed(result.api_key)
    await load()
  }

  const removeItem = async (item: Client) => {
    if (!confirm(`Delete client "${item.name}"?`)) return
    try {
      await remove(`/api/admin/clients/${item.id}`)
      setNotice('Client deleted.')
      await load()
    } catch (error: any) { setNotice(`Delete failed: ${error.message}`) }
  }

  return <>
    <PageHeader eyebrow="CALLING SYSTEMS" title="Clients" description="Issue one isolated identity to every application that calls the gateway." action={<button className="button primary" onClick={() => setOpen(true)}><Plus size={17}/>Add client</button>}/>
    {notice && <Notice type={notice.includes('failed') ? 'danger' : 'success'}>{notice}</Notice>}
    {revealed && <SecretReveal value={revealed} onClose={() => setRevealed('')}/>}
    {!items ? <Loading/> : items.length === 0 ? <Empty title="No clients registered" text="Create an identity for n8n, Jira or another internal application."/> : <div className="card-grid">
      {items.map(item => <article className="entity-card" key={item.id}>
        <header><div className="entity-icon violet"><Server/></div><div><h3>{item.name}</h3><span>{item.description || 'Internal application'}</span></div><Badge tone={item.enabled ? 'success' : 'neutral'}>{item.enabled ? 'Active' : 'Disabled'}</Badge></header>
        <div className="client-key"><div><small>KEY PREFIX</small><code>{item.api_key_prefix}••••••••</code></div><KeyRound size={19}/></div>
        <div className="entity-meta"><span><Network size={15}/>{item.allowed_ips.length ? `${item.allowed_ips.length} IP rule(s)` : 'Any source IP'}</span><span>Created {new Date(item.created_at).toLocaleDateString()}</span></div>
        <footer className="card-actions"><button className="button subtle" onClick={() => { setEditing(item); setOpen(true) }}><Pencil size={15}/>Edit</button><button className="button subtle" onClick={() => rotate(item.id)}><RefreshCw size={15}/>Rotate key</button><button className="button danger-outline" onClick={() => removeItem(item)}><Trash2 size={15}/>Delete</button></footer>
      </article>)}
    </div>}
    {open && <ClientForm item={editing} onClose={() => { setOpen(false); setEditing(null) }} onSaved={key => { setOpen(false); setEditing(null); if (key) setRevealed(key); void load() }}/>}
  </>
}

function ClientForm({ item, onClose, onSaved }: { item:Client|null; onClose:()=>void; onSaved:(key?:string)=>void }) {
  const [name, setName] = useState(item?.name || '')
  const [description, setDescription] = useState(item?.description || '')
  const [ips, setIps] = useState(item?.allowed_ips.join('\n') || '')
  const [enabled, setEnabled] = useState(item?.enabled ?? true)
  const [error, setError] = useState('')
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const body = { name, description, allowed_ips: ips.split('\n').map(value => value.trim()).filter(Boolean), enabled }
      if (item) { await put(`/api/admin/clients/${item.id}`, body); onSaved() }
      else { const result = await post<Client>('/api/admin/clients', body); onSaved(result.api_key) }
    } catch (err: any) { setError(err.message) }
  }
  return <Modal title={item ? 'Edit client' : 'Register client'} subtitle={item ? 'The current client key stays valid.' : 'A high-entropy API key will be shown once.'} onClose={onClose}>
    <form className="form-grid" onSubmit={submit}>
      {error && <div className="form-error span-2">{error}</div>}
      <label>Name<input value={name} onChange={event => setName(event.target.value)} placeholder="n8n production" required/></label>
      <label>Description<input value={description} onChange={event => setDescription(event.target.value)} placeholder="Automation workflows"/></label>
      <label className="span-2">Allowed IPs or CIDRs<textarea rows={4} value={ips} onChange={event => setIps(event.target.value)} placeholder={'192.168.10.25\n192.168.20.0/24'}/><small>One entry per line. Leave empty to allow any source.</small></label>
      <div className="span-2"><Toggle checked={enabled} onChange={setEnabled} label="Client enabled"/></div>
      <div className="form-actions span-2"><button type="button" className="button subtle" onClick={onClose}>Cancel</button><button className="button primary">{item ? 'Save changes' : 'Create client'}</button></div>
    </form>
  </Modal>
}

function SecretReveal({ value, onClose }: { value:string; onClose:()=>void }) {
  const [copied, setCopied] = useState(false)
  return <Notice><div className="secret-reveal"><div><strong>Copy this client key now</strong><code>{value}</code><small>It will not be displayed again.</small></div><button className="button subtle" onClick={() => { navigator.clipboard.writeText(value); setCopied(true) }}><Copy size={15}/>{copied ? 'Copied' : 'Copy'}</button><button className="icon-button" onClick={onClose}>×</button></div></Notice>
}
