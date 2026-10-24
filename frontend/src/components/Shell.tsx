import { ReactNode } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { Activity, Cable, Gauge, KeyRound, LogOut, Route as RouteIcon, ScrollText, Settings, ShieldCheck, UsersRound } from 'lucide-react'
import { post } from '../api'
import { User } from '../types'

const navigation = [
  { to: '/', label: 'Overview', icon: Gauge },
  { to: '/providers', label: 'Providers', icon: Cable },
  { to: '/clients', label: 'Clients', icon: UsersRound },
  { to: '/routes', label: 'Routes', icon: RouteIcon },
  { to: '/requests', label: 'Request logs', icon: Activity },
  { to: '/audit', label: 'Audit trail', icon: ScrollText },
  { to: '/security', label: 'Security', icon: ShieldCheck },
]

export default function Shell({ user, children }: { user:User; children:ReactNode }) {
  const navigate = useNavigate()
  const logout = async () => { await post('/api/auth/logout'); navigate('/login') }
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><KeyRound size={21}/></div><div><strong>RelayGate</strong><span>CONTROL PLANE</span></div></div>
      <nav>{navigation.map(item => <NavLink key={item.to} to={item.to} end={item.to === '/'} className={({isActive}) => isActive ? 'active' : ''}><item.icon size={18}/><span>{item.label}</span></NavLink>)}</nav>
      <div className="sidebar-footer">
        <div className="runtime-status"><span className="status-pulse"/><div><strong>Gateway online</strong><small>Runtime healthy</small></div></div>
        <div className="user-chip"><div className="avatar">{user.username.slice(0,2).toUpperCase()}</div><div><strong>{user.username}</strong><small>{user.role}</small></div><button className="icon-button" onClick={logout} aria-label="Sign out"><LogOut size={17}/></button></div>
      </div>
    </aside>
    <main className="workspace">{children}</main>
  </div>
}

export function PageHeader({ eyebrow, title, description, action }: { eyebrow:string; title:string; description:string; action?:ReactNode }) {
  return <header className="page-header"><div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{description}</p></div>{action && <div>{action}</div>}</header>
}
