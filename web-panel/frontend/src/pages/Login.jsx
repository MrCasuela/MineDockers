import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { useStore } from '../store/store'
import { Server } from 'lucide-react'
import { useCountdown, formatWait, authError } from '../components/Common'

export default function Login() {
  const { login } = useStore()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [wait, startWait] = useCountdown()

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!username.trim() || !password || wait > 0) return
    setLoading(true)
    setError('')
    try {
      await login(username, password)
      navigate('/')
    } catch (err) {
      const { text, retryAfter } = authError(err, 'Credenciales inválidas')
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
          <div className="inline-flex p-4 rounded-2xl bg-green-600/10 mb-4">
            <Server size={40} className="text-green-400" />
          </div>
          <h1 className="text-2xl font-bold text-white">MC Panel</h1>
          <p className="text-slate-400 text-sm mt-1">Accede para administrar tu servidor</p>
        </div>

        <form onSubmit={handleSubmit} className="card space-y-4">
          <div>
            <label className="block text-sm font-medium mb-2">Usuario</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-lg px-4 py-2 text-white focus:outline-none focus:border-blue-500"
              placeholder="admin"
              autoFocus
            />
          </div>

          <div>
            <label className="block text-sm font-medium mb-2">Contraseña</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-lg px-4 py-2 text-white focus:outline-none focus:border-blue-500"
              placeholder="••••••••"
            />
          </div>

          {error && (
            <div className="bg-red-600/10 border border-red-600/30 text-red-400 text-sm rounded-lg px-4 py-3">
              {wait > 0 ? `Demasiados intentos fallidos. Podrás reintentar en ${formatWait(wait)}.` : error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || wait > 0}
            className="w-full btn-primary disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {loading ? 'Iniciando sesión...' : wait > 0 ? `Espera ${formatWait(wait)}` : 'Iniciar sesión'}
          </button>

          <p className="text-center text-sm">
            <Link to="/recuperar" className="text-blue-400 hover:underline">¿Olvidaste tu contraseña?</Link>
          </p>
        </form>
      </div>
    </div>
  )
}