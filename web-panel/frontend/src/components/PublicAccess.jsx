import { useEffect, useState } from 'react'
import { Globe, Copy, Check, Radar, CheckCircle, XCircle, AlertTriangle } from 'lucide-react'
import { Button } from './Common'
import * as api from '../services/api'

// Tarjeta de acceso público Duck DNS (V31)
export default function PublicAccess() {
  const [net, setNet] = useState(null)
  const [copied, setCopied] = useState(false)
  const [checking, setChecking] = useState(false)
  const [check, setCheck] = useState(null)
  const [checkError, setCheckError] = useState(null)

  useEffect(() => {
    const load = () => api.getNetwork().then(setNet).catch(() => setNet(null))
    load()
    const interval = setInterval(load, 60000)
    return () => clearInterval(interval)
  }, [])

  if (!net) return null

  if (!net.configured) {
    return (
      <div className="card text-sm text-slate-400 flex items-center gap-2">
        <Globe size={16} />
        Acceso público por Duck DNS no configurado (ver <code>TUNNELING.md</code>).
      </div>
    )
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(net.domain)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // clipboard requiere contexto seguro (https/localhost); en LAN por http no está disponible
    }
  }

  const handleCheck = async () => {
    setChecking(true)
    setCheckError(null)
    try {
      setCheck(await api.checkNetwork())
    } catch (err) {
      setCheckError(err?.response?.data?.error || 'No se pudo hacer la prueba')
    } finally {
      setChecking(false)
    }
  }

  const updaterOk = net.updater === 'running'

  return (
    <div className="card">
      <div className="flex justify-between items-start gap-4 flex-wrap">
        <div>
          <h2 className="text-xl font-bold mb-1 flex items-center gap-2">
            <Globe size={20} />
            Acceso Público
          </h2>
          <div className="flex items-center gap-2">
            <span className="font-mono text-lg text-blue-300">{net.domain}</span>
            {window.isSecureContext && (
              <button onClick={handleCopy} className="text-slate-400 hover:text-white" title="Copiar">
                {copied ? <Check size={16} className="text-green-400" /> : <Copy size={16} />}
              </button>
            )}
          </div>
        </div>
        <Button
          variant="secondary"
          onClick={handleCheck}
          disabled={checking}
          className="flex items-center gap-2"
        >
          <Radar size={16} />
          {checking ? 'Probando…' : 'Probar desde internet'}
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mt-4 text-sm">
        <Row label="DNS apunta a" value={net.resolved_ip || 'sin resolver'} ok={net.dns_ok} />
        <Row label="IP pública" value={net.public_ip || 'desconocida'} ok={net.dns_ok} />
        <Row
          label="Actualizador"
          value={net.updater || 'no existe'}
          ok={updaterOk}
          hint={!updaterOk ? 'COMPOSE_PROFILES=duckdns' : null}
        />
      </div>

      {!net.dns_ok && net.resolved_ip && net.public_ip && (
        <p className="text-sm text-amber-400 flex items-center gap-1 mt-3">
          <AlertTriangle size={14} />
          El dominio apunta a otra IP. Revisa el contenedor duckdns (token / subdominio).
        </p>
      )}

      {checkError && (
        <p className="text-sm text-red-400 mt-3">{checkError}</p>
      )}

      {check && (
        <div className={`mt-3 rounded-lg p-3 border text-sm ${check.online
          ? 'bg-green-900/20 border-green-500/40 text-green-300'
          : 'bg-red-900/20 border-red-500/40 text-red-300'}`}
        >
          {check.online ? (
            <p className="flex items-center gap-2">
              <CheckCircle size={16} />
              Alcanzable desde internet · {check.version} · {check.players_online}/{check.players_max} jugadores
            </p>
          ) : (
            <p className="flex items-center gap-2">
              <XCircle size={16} />
              No alcanzable desde internet. Revisa el port forward 25565/TCP y que el servidor esté encendido.
            </p>
          )}
          <p className="text-xs text-slate-400 mt-1">
            vía mcsrvstat.us{check.cached ? ' (resultado en caché, ~1 min)' : ''}
          </p>
        </div>
      )}
    </div>
  )
}

function Row({ label, value, ok, hint }) {
  return (
    <div className="bg-slate-800 rounded-lg p-3">
      <p className="text-slate-400">{label}</p>
      <p className={`font-mono ${ok ? 'text-green-400' : 'text-amber-400'}`}>{value}</p>
      {hint && <p className="text-xs text-slate-500 mt-1">{hint}</p>}
    </div>
  )
}
