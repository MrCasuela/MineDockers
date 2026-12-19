import { useEffect, useState } from 'react'
import { useStore } from '../store/store'
import { Button, LoadingSpinner, EmptyState, TimeAgo } from '../components/Common'
import Modal from '../components/Modal'
import { Users, Ban, LogOut, ShieldCheck, ShieldOff, Undo2, AlertTriangle, RefreshCw } from 'lucide-react'

export default function Players() {
  const {
    players, bans, bansSource, loading, fetchPlayers, fetchBans,
    kickPlayer, banPlayer, unbanPlayer, opPlayer, deopPlayer,
  } = useStore()
  const [modalOpen, setModalOpen] = useState(false)
  const [selectedPlayer, setSelectedPlayer] = useState(null)
  const [action, setAction] = useState(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState(null)
  const [unbanError, setUnbanError] = useState(null)

  useEffect(() => {
    const refresh = () => { fetchPlayers(); fetchBans() }
    refresh()
    const interval = setInterval(refresh, 10000)
    return () => clearInterval(interval)
  }, [])

  const openAction = (player, kind) => {
    setSelectedPlayer(player)
    setAction(kind)
    setReason('')
    setActionError(null)
    setModalOpen(true)
  }

  const closeModal = () => {
    if (busy) return
    setModalOpen(false)
    setActionError(null)
  }

  // Éxito solo si Minecraft confirmó; si no, el mensaje del backend queda en el modal (V32)
  const handleConfirm = async () => {
    if (!selectedPlayer || busy) return
    setBusy(true)
    setActionError(null)
    try {
      if (action === 'kick') {
        await kickPlayer(selectedPlayer.uuid, reason || 'Kicked by admin')
      } else {
        await banPlayer(selectedPlayer.uuid, reason || 'Banned by admin')
      }
      setModalOpen(false)
      setReason('')
    } catch (err) {
      setActionError(err?.response?.data?.error || 'No se pudo completar la acción')
    } finally {
      setBusy(false)
    }
  }

  const handleUnban = async (uuid, name) => {
    if (!window.confirm(`¿Desbanear a ${name}?`)) return
    setUnbanError(null)
    try {
      await unbanPlayer(uuid)
    } catch (err) {
      setUnbanError(`${name}: ${err?.response?.data?.error || 'No se pudo desbanear'}`)
    }
  }

  if (loading) return <LoadingSpinner />

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <h1 className="text-3xl font-bold">Jugadores</h1>
        <Button onClick={() => { fetchPlayers(); fetchBans() }}>Actualizar</Button>
      </div>

      {players.length === 0 ? (
        <EmptyState message="Sin jugadores registrados" icon={Users} />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-slate-700">
                <th className="text-left py-3 px-4">Nombre</th>
                <th className="text-left py-3 px-4">UUID</th>
                <th className="text-left py-3 px-4">Estado</th>
                <th className="text-left py-3 px-4">Playtime</th>
                <th className="text-left py-3 px-4">Último Acceso</th>
                <th className="text-right py-3 px-4">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {players.map(player => {
                const online = player.status === 'online'
                const banned = !!player.banned
                return (
                  <tr key={player.uuid} className="border-b border-slate-800 hover:bg-slate-800/50 transition-colors">
                    <td className="py-3 px-4 font-medium">
                      <div className="flex items-center gap-2">
                        {player.name}
                        {!!player.is_op && (
                          <span className="px-1.5 py-0.5 rounded text-xs font-bold bg-yellow-500/20 text-yellow-400">OP</span>
                        )}
                        {banned && (
                          <span className="px-1.5 py-0.5 rounded text-xs font-bold bg-red-500/20 text-red-400">BANEADO</span>
                        )}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-slate-400 font-mono text-xs">
                      {player.uuid.substring(0, 8)}...
                    </td>
                    <td className="py-3 px-4">
                      <span className={`px-3 py-1 rounded-full text-xs font-medium ${
                        online
                          ? 'bg-green-600/20 text-green-400'
                          : 'bg-slate-700/50 text-slate-400'
                      }`}>
                        {online ? 'En Línea' : 'Offline'}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-slate-400">
                      {player.playtime ? `${Math.floor(player.playtime / 60)}h` : '-'}
                    </td>
                    <td className="py-3 px-4 text-slate-400">
                      {player.last_join ? <TimeAgo date={player.last_join} /> : '-'}
                    </td>
                    <td className="py-3 px-4 text-right">
                      <div className="flex justify-end gap-2">
                        {player.is_op ? (
                          <button
                            onClick={() => deopPlayer(player.uuid)}
                            className="p-2 hover:bg-yellow-600/20 text-yellow-400 rounded transition-colors"
                            title="Quitar Operador"
                          >
                            <ShieldOff size={16} />
                          </button>
                        ) : (
                          <button
                            onClick={() => opPlayer(player.uuid)}
                            className="p-2 hover:bg-green-600/20 text-green-400 rounded transition-colors"
                            title="Dar Operador"
                          >
                            <ShieldCheck size={16} />
                          </button>
                        )}
                        <button
                          onClick={() => openAction(player, 'kick')}
                          disabled={!online}
                          className="p-2 hover:bg-orange-600/20 text-orange-400 rounded transition-colors disabled:opacity-30 disabled:cursor-not-allowed disabled:hover:bg-transparent"
                          title={online ? 'Expulsar' : 'Solo jugadores en línea'}
                        >
                          <LogOut size={16} />
                        </button>
                        {banned ? (
                          <button
                            onClick={() => handleUnban(player.uuid, player.name)}
                            className="p-2 hover:bg-blue-600/20 text-blue-400 rounded transition-colors"
                            title="Desbanear"
                          >
                            <Undo2 size={16} />
                          </button>
                        ) : (
                          <button
                            onClick={() => openAction(player, 'ban')}
                            className="p-2 hover:bg-red-600/20 text-red-400 rounded transition-colors"
                            title="Banear"
                          >
                            <Ban size={16} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Baneados (V32) */}
      <div className="card">
        <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
          <Ban size={20} className="text-red-400" />
          Baneados
          <span className="text-sm font-normal text-slate-400">({bans.length})</span>
        </h2>
        {bansSource === 'minecraft' ? (
          <p className="text-xs text-slate-500 mb-3 flex items-center gap-1">
            <RefreshCw size={12} />
            Sincronizado con el servidor (incluye bans hechos desde la consola o dentro del juego)
          </p>
        ) : bansSource === 'panel-cache' && (
          <p className="text-sm text-amber-400 mb-3 flex items-center gap-1">
            <AlertTriangle size={14} />
            No se pudo leer la lista del servidor; se muestra la última conocida.
          </p>
        )}
        {unbanError && (
          <p className="text-sm text-red-400 mb-3 flex items-center gap-1">
            <AlertTriangle size={14} />
            {unbanError}
          </p>
        )}
        {bans.length === 0 ? (
          <p className="text-slate-400 text-sm">No hay jugadores baneados.</p>
        ) : (
          <div className="space-y-2">
            {bans.map(ban => (
              <div key={ban.uuid} className="flex items-center justify-between p-3 bg-slate-800 rounded-lg gap-4">
                <div className="min-w-0">
                  <p className="font-medium">{ban.name}</p>
                  <p className="text-sm text-slate-400 truncate">
                    {ban.reason || 'Sin razón'} · <TimeAgo date={sqlUtc(ban.banned_at)} />
                    {ban.banned_by && ` · por ${banSourceLabel(ban.banned_by)}`}
                    {!ban.is_permanent && ban.expires_at && (
                      <> · vence <TimeAgo date={sqlUtc(ban.expires_at)} /></>
                    )}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  onClick={() => handleUnban(ban.uuid, ban.name)}
                  className="flex items-center gap-2 shrink-0"
                >
                  <Undo2 size={16} />
                  Desbanear
                </Button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Action Modal */}
      <Modal
        isOpen={modalOpen}
        title={action === 'kick' ? `Expulsar a ${selectedPlayer?.name}` : `Banear a ${selectedPlayer?.name}`}
        onClose={closeModal}
        onConfirm={handleConfirm}
        confirmText={busy ? 'Enviando…' : (action === 'kick' ? 'Expulsar' : 'Banear')}
        confirmDisabled={busy}
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium mb-2">Razón</label>
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-lg p-2 text-white"
              placeholder="Ingresa una razón (opcional)"
              maxLength={200}
              rows="3"
            />
          </div>
          {actionError && (
            <div className="flex items-start gap-2 bg-red-900/30 border border-red-500/40 rounded-lg p-3">
              <AlertTriangle size={16} className="text-red-400 mt-0.5 shrink-0" />
              <p className="text-sm text-red-300">{actionError}</p>
            </div>
          )}
        </div>
      </Modal>
    </div>
  )
}

// '2026-12-16 22:23:48' (UTC de SQLite) → ISO para Date
function sqlUtc(value) {
  return value ? value.replace(' ', 'T') + 'Z' : null
}

// source de banned-players.json: 'Rcon' = panel/RCON, 'Server' = consola; si no, el jugador que baneó
function banSourceLabel(source) {
  if (source === 'Rcon') return 'panel (RCON)'
  if (source === 'Server') return 'consola'
  return source
}
