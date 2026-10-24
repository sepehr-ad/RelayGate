import { ReactNode } from 'react'
import { CheckCircle2, X, AlertCircle, LoaderCircle } from 'lucide-react'

export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'success'|'danger'|'warning'|'neutral'|'info' }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function Modal({ title, subtitle, children, onClose, wide = false }: { title:string; subtitle?:string; children:ReactNode; onClose:()=>void; wide?:boolean }) {
  return <div className="modal-backdrop">
    <section className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
      <header className="modal-head">
        <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
        <button className="icon-button" onClick={onClose} aria-label="Close"><X size={19}/></button>
      </header>
      <div className="modal-body">{children}</div>
    </section>
  </div>
}

export function Empty({ title, text }: { title:string; text:string }) {
  return <div className="empty-state"><div className="empty-glyph">↗</div><h3>{title}</h3><p>{text}</p></div>
}

export function Loading() {
  return <div className="loading"><LoaderCircle className="spin" size={22}/> Loading data…</div>
}

export function Notice({ type = 'success', children }: { type?:'success'|'danger'; children:ReactNode }) {
  return <div className={`notice notice-${type}`}>{type === 'success' ? <CheckCircle2 size={18}/> : <AlertCircle size={18}/>}<span>{children}</span></div>
}

export function Toggle({ checked, onChange, label }: { checked:boolean; onChange:(value:boolean)=>void; label:string }) {
  return <label className="toggle-row"><button type="button" className={`toggle ${checked ? 'on' : ''}`} onClick={() => onChange(!checked)} aria-pressed={checked}><span/></button><span>{label}</span></label>
}
