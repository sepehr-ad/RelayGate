import { FormEvent, useState } from 'react'
import { ArrowRight, KeyRound, LockKeyhole, ShieldCheck } from 'lucide-react'
import { post } from '../api'
import { User } from '../types'

export default function LoginPage({ onLogin }: { onLogin:(user:User)=>void }) {
  const [username, setUsername] = useState('admin')
  const [password, setPassword] = useState('')
  const [otp, setOtp] = useState('')
  const [otpRequired, setOtpRequired] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try { onLogin(await post<User>('/api/auth/login', { username, password, otp: otp || null })) }
    catch (err:any) { if (err.message === 'OTP_REQUIRED') setOtpRequired(true); else setError(err.message) }
    finally { setBusy(false) }
  }

  return <div className="login-page">
    <div className="login-visual">
      <div className="signal-grid"/>
      <div className="login-brand"><div className="brand-mark large"><KeyRound size={25}/></div><strong>RelayGate</strong></div>
      <div className="visual-copy"><span className="eyebrow">SECURE OUTBOUND CONTROL</span><h1>Credentials stay here.<br/>Requests move safely.</h1><p>Route internal services to approved external APIs without exposing provider credentials.</p></div>
      <div className="trust-row"><ShieldCheck size={20}/><span>Encrypted secrets</span><span>•</span><span>Policy-bound routes</span><span>•</span><span>Complete audit trail</span></div>
    </div>
    <div className="login-panel">
      <form className="login-card" onSubmit={submit}>
        <div className="login-icon"><LockKeyhole size={22}/></div>
        <h2>Administrator sign in</h2><p>Use the account created during installation.</p>
        {error && <div className="form-error">{error}</div>}
        <label>Username<input autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} required/></label>
        <label>Password<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required autoFocus/></label>
        {otpRequired && <label>Authenticator code<input className="otp-field" inputMode="numeric" maxLength={6} value={otp} onChange={e=>setOtp(e.target.value.replace(/\D/g,''))} placeholder="000000" required autoFocus/></label>}
        <button className="button primary full" disabled={busy}>{busy ? 'Verifying…' : 'Sign in'}<ArrowRight size={17}/></button>
        <small className="login-note">Access is recorded in the security audit trail.</small>
      </form>
    </div>
  </div>
}
