import { useEffect, useState } from 'react'
import { Fingerprint } from 'lucide-react'
import { api } from '../api'
import { PageHeader } from '../components/Shell'
import { Badge, Loading } from '../components/UI'
import { AuditLog } from '../types'

export default function AuditPage(){const[items,setItems]=useState<AuditLog[]|null>(null);useEffect(()=>{api<AuditLog[]>('/api/admin/logs/audit?limit=250').then(setItems)},[]);return <><PageHeader eyebrow="SECURITY RECORD" title="Audit trail" description="A security record of sign-ins, administrative changes and credential operations."/>{!items?<Loading/>:<section className="timeline">{items.map(item=><article className="audit-item" key={item.id}><div className="audit-pin"><Fingerprint size={17}/></div><div className="audit-body"><div><strong>{item.action.replaceAll('.',' ')}</strong><Badge tone="info">{item.entity_type}</Badge></div><p><b>{item.actor}</b> changed {item.entity_type} <code>#{item.entity_id}</code></p><small>{new Date(item.created_at).toLocaleString()} · {item.source_ip}</small></div></article>)}{items.length===0&&<div className="quiet-state">Administrative actions will appear here.</div>}</section>}</>}
