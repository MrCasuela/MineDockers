import { useEffect, useState } from 'react'
import { ShieldCheck, ShieldOff, Copy, RefreshCw } from 'lucide-react'
import { Button, useCountdown, formatWait, authError } from './Common'
import { get2fa, setup2fa, enable2fa, disable2fa, regenerateRecovery } from '../services/api'

const inputCls = 'w-full bg-slate-800 border border-slate-700 rounded-lg px-4 py-2 text-white'

function RecoveryCodes({ codes, onDone }) {
  const [copied, setCopied] = useState(false)
  const text = codes.join('\n')
  return (
    <div className="space-y-3">
      <p className="text-yellow-400 text-sm">
        Guarda estos códigos en un lugar seguro (gestor de contraseñas o papel). Cada uno sirve una sola vez
        si pierdes el teléfono. <strong>No se volverán a mostrar.</strong>
      </p>
      <div className="grid grid-cols-2 gap-2 bg-slate-800 rounded-lg p-4 font-mono text-sm">
        {codes.map((c) => <span key={c}>{c}</span>)}
      </div>
      <div className="flex gap-2">
        <Button
          variant="secondary"
          onClick={async () => {
            try { await navigator.clipboard.writeText(text); setCopied(true) } catch { /* http sin clipboard */ }
          }}
        >
          <span className="flex items-center gap-2"><Copy size={16} />{copied ? 'Copiados' : 'Copiar'}</span>
        </Button>
        <Button onClick={onDone}>Ya los guardé</Button>
      </div>
    </div>
  )
}

// 2FA TOTP: protege cambio y recuperación de contraseña (V36)
export default function TwoFactorCard({ onChange }) {
  const [status, setStatus] = useState(null)
  const [step, setStep] = useState('idle') // idle | password | scan | codes | manage
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [setup, setSetup] = useState(null)
  const [codes, setCodes] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  const [wait, startWait] = useCountdown()

  const refresh = () => get2fa()
    .then((s) => { setStatus(s); onChange?.(!!s.enabled) })
    .catch(() => setStatus(null))
  useEffect(() => { refresh() }, [])

  const reset = () => { setStep('idle'); setPassword(''); setCode(''); setSetup(null); setMsg(null) }

  const run = async (fn) => {
    setBusy(true)
    setMsg(null)
    try {
      await fn()
    } catch (err) {
      const { text, retryAfter } = authError(err)
      if (retryAfter) startWait(retryAfter)
      setMsg({ ok: false, text })
    } finally {
      setBusy(false)
    }
  }

  const blocked = busy || wait > 0

  return (
    <div className="card">
      <h2 className="text-xl font-bold mb-2 flex items-center gap-2">
        {status?.enabled ? <ShieldCheck size={20} className="text-green-400" /> : <ShieldOff size={20} className="text-slate-400" />}
        Verificación en dos pasos (2FA)
      </h2>
      <p className="text-slate-400 text-sm mb-4">
        Con una app TOTP (Google Authenticator, Aegis, 2FAS). Se pide para cambiar la contraseña y para
        recuperarla si la olvidas. El inicio de sesión sigue siendo usuario y contraseña.
      </p>

      {status === null && <p className="text-slate-500 text-sm">Cargando...</p>}

      {status && !status.enabled && step === 'idle' && (
        <Button onClick={() => setStep('password')}>Activar 2FA</Button>
      )}

      {step === 'password' && (
        <div className="space-y-3 max-w-md">
          <label className="block text-sm font-medium">Confirma tu contraseña</label>
          <input type="password" className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} />
          <div className="flex gap-2">
            <Button
              disabled={blocked || !password}
              onClick={() => run(async () => {
                const res = await setup2fa(password)
                setSetup(res)
                setPassword('')
                setStep('scan')
              })}
            >
              Continuar
            </Button>
            <Button variant="secondary" onClick={reset}>Cancelar</Button>
          </div>
        </div>
      )}

      {step === 'scan' && setup && (
        <div className="space-y-4 max-w-md">
          <p className="text-sm">1. Escanea el código con tu app de autenticación:</p>
          {setup.qr_svg ? (
            <img
              alt="Código QR 2FA"
              className="bg-white p-3 rounded-lg w-56 h-56"
              src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(setup.qr_svg)}`}
            />
          ) : (
            <p className="text-yellow-400 text-sm">QR no disponible: usa la clave manual.</p>
          )}
          <p className="text-xs text-slate-400">
            ¿No puedes escanear? Clave manual: <code className="text-slate-200 break-all">{setup.secret}</code>
          </p>
          <p className="text-sm">2. Escribe el código de 6 dígitos que muestra la app:</p>
          <input
            className={`${inputCls} font-mono tracking-widest`}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
            placeholder="123456"
          />
          <div className="flex gap-2">
            <Button
              disabled={blocked || code.length !== 6}
              onClick={() => run(async () => {
                const res = await enable2fa(code)
                setCodes(res.recovery_codes)
                setCode('')
                setSetup(null)
                setStep('codes')
                refresh()
              })}
            >
              Activar
            </Button>
            <Button variant="secondary" onClick={reset}>Cancelar</Button>
          </div>
        </div>
      )}

      {step === 'codes' && codes && (
        <RecoveryCodes codes={codes} onDone={() => { setCodes(null); reset() }} />
      )}

      {status?.enabled && step === 'idle' && (
        <div className="space-y-3">
          <p className="text-green-400 text-sm">
            Activo · {status.recovery_remaining} códigos de recuperación disponibles
          </p>
          {status.recovery_remaining <= 3 && (
            <p className="text-yellow-400 text-sm">Te quedan pocos códigos: genera nuevos.</p>
          )}
          <Button variant="secondary" onClick={() => setStep('manage')}>Gestionar</Button>
        </div>
      )}

      {step === 'manage' && (
        <div className="space-y-3 max-w-md">
          <p className="text-sm text-slate-400">Confirma con tu contraseña y un código 2FA actual.</p>
          <input type="password" placeholder="Contraseña" className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} />
          <input
            className={`${inputCls} font-mono tracking-widest`}
            placeholder="Código 2FA"
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
          />
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={blocked || !password || code.length !== 6}
              onClick={() => run(async () => {
                const res = await regenerateRecovery(password, code)
                setPassword(''); setCode('')
                setCodes(res.recovery_codes)
                setStep('codes')
                refresh()
              })}
            >
              <span className="flex items-center gap-2"><RefreshCw size={16} />Nuevos códigos de recuperación</span>
            </Button>
            <Button
              variant="danger"
              disabled={blocked || !password || code.length !== 6}
              onClick={() => run(async () => {
                await disable2fa(password, code)
                reset()
                setMsg({ ok: true, text: '2FA desactivado' })
                refresh()
              })}
            >
              Desactivar 2FA
            </Button>
            <Button variant="secondary" onClick={reset}>Cancelar</Button>
          </div>
        </div>
      )}

      {wait > 0 && (
        <p className="text-sm text-red-400 mt-3">Demasiados intentos fallidos. Reintenta en {formatWait(wait)}.</p>
      )}
      {msg && wait === 0 && (
        <p className={`text-sm mt-3 ${msg.ok ? 'text-green-400' : 'text-red-400'}`}>{msg.text}</p>
      )}
    </div>
  )
}
