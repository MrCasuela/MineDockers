import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ShieldCheck } from 'lucide-react'
import { recoverPassword } from '../services/api'
import { useCountdown, formatWait, authError } from '../components/Common'

const inputCls =
  'w-full bg-slate-800 border border-slate-700 rounded-lg px-4 py-2 text-white focus:outline-none focus:border-blue-500'

// Olvidé mi contraseña: usuario + código 2FA (o de recuperación) (V36)
export default function Recover() {
  const [username, setUsername] = useState('')
  const [code, setCode] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(null)
  const [loading, setLoading] = useState(false)
  const [wait, startWait] = useCountdown()

  const mismatch = pw2 && pw !== pw2
  const canSubmit = username.trim() && code.trim() && pw.length >= 8 && pw === pw2 && !loading && wait === 0

  const submit = async (e) => {
    e.preventDefault()
    if (!canSubmit) return
    setLoading(true)
    setError('')
    try {
      const res = await recoverPassword(username.trim(), code.trim(), pw)
      setDone(res)
    } catch (err) {
      const { text, retryAfter } = authError(err, 'No se pudo restablecer')
      if (retryAfter) startWait(retryAfter)
      setError(text)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 p-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <div className="inline-flex p-4 rounded-2xl bg-blue-600/10 mb-4">
            <ShieldCheck size={40} className="text-blue-400" />
          </div>
          <h1 className="text-2xl font-bold text-white">Recuperar acceso</h1>
          <p className="text-slate-400 text-sm mt-1">
            Usa el código de tu app de autenticación o uno de tus códigos de recuperación
          </p>
        </div>

        {done ? (
          <div className="card space-y-4">
            <p className="text-green-400">{done.message}</p>
            {typeof done.recovery_remaining === 'number' && done.recovery_remaining <= 3 && (
              <p className="text-yellow-400 text-sm">
                Te quedan {done.recovery_remaining} códigos de recuperación. Genera nuevos en Configuración.
              </p>
            )}
            <Link to="/login" className="block text-center btn-primary">Ir a iniciar sesión</Link>
          </div>
        ) : (
          <form onSubmit={submit} className="card space-y-4">
            <div>
              <label className="block text-sm font-medium mb-2">Usuario</label>
              <input className={inputCls} value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
            </div>
            <div>
              <label className="block text-sm font-medium mb-2">Código 2FA o de recuperación</label>
              <input
                className={`${inputCls} font-mono tracking-widest`}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="123456  o  abcde-fghjk"
                autoComplete="one-time-code"
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-2">Nueva contraseña (mín. 8)</label>
              <input type="password" className={inputCls} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
            </div>
            <div>
              <label className="block text-sm font-medium mb-2">Repite la contraseña</label>
              <input type="password" className={inputCls} value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
              {mismatch && <p className="text-red-400 text-xs mt-1">No coinciden</p>}
            </div>

            {error && (
              <div className="bg-red-600/10 border border-red-600/30 text-red-400 text-sm rounded-lg px-4 py-3">
                {wait > 0 ? `Demasiados intentos fallidos. Podrás reintentar en ${formatWait(wait)}.` : error}
              </div>
            )}

            <button type="submit" disabled={!canSubmit} className="w-full btn-primary disabled:opacity-40 disabled:cursor-not-allowed">
              {loading ? 'Restableciendo...' : wait > 0 ? `Espera ${formatWait(wait)}` : 'Restablecer contraseña'}
            </button>
            <p className="text-center text-sm">
              <Link to="/login" className="text-slate-400 hover:underline">Volver</Link>
            </p>
            <p className="text-xs text-slate-500">
              ¿Sin 2FA o perdiste el teléfono y los códigos? Desde la terminal del servidor:{' '}
              <code className="text-slate-400">docker exec -it -u appuser minecraft-panel python manage.py reset-password</code>
            </p>
          </form>
        )}
      </div>
    </div>
  )
}
