import { useEffect, useState } from 'react'
import { Button, LoadingSpinner, EmptyState, TimeAgo } from '../components/Common'
import { ShieldCheck, Trash2, Plus } from 'lucide-react'
import { getWhitelist, addWhitelist, removeWhitelist } from '../services/api'

export default function Whitelist() {
  const [whitelist, setWhitelist] = useState([])
  const [loading, setLoading] = useState(true)
  const [username, setUsername] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = async () => {
    try {
      const data = await getWhitelist()
      setWhitelist(data)
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    const interval = setInterval(load, 15000)
    return () => clearInterval(interval)
  }, [])

  const handleAdd = async () => {
    const name = username.trim()
    if (!name) return
    setBusy(true)
    setError('')
    try {
      await addWhitelist(name)
      setUsername('')
      await load()
    } catch (e) {
      setError(e?.response?.data?.error || 'Error añadiendo a whitelist')
    } finally {
      setBusy(false)
    }
  }

  const handleRemove = async (uuid) => {
    try {
      await removeWhitelist(uuid)
      await load()
    } catch (e) {
      setError(e?.response?.data?.error || 'Error quitando de whitelist')
    }
  }

  if (loading) return <LoadingSpinner />

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <h1 className="text-3xl font-bold">Whitelist</h1>
        <Button onClick={load}>Actualizar</Button>
      </div>

      {error && (
        <div className="bg-red-600/20 text-red-400 border border-red-600/40 rounded-lg p-3">
          {error}
        </div>
      )}

      {/* Add form */}
      <div className="card p-4">
        <div className="flex gap-3">
          <input
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleAdd()}
            className="flex-1 bg-slate-800 border border-slate-700 rounded-lg p-2 text-white"
            placeholder="Nombre de jugador (requiere WHITE_LIST=true)"
          />
          <Button onClick={handleAdd} disabled={busy}>
            <Plus size={16} className="inline mr-1" /> Añadir
          </Button>
        </div>
      </div>

      {whitelist.length === 0 ? (
        <EmptyState message="Whitelist vacía" icon={ShieldCheck} />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-slate-700">
                <th className="text-left py-3 px-4">Nombre</th>
                <th className="text-left py-3 px-4">UUID</th>
                <th className="text-left py-3 px-4">Añadido</th>
                <th className="text-right py-3 px-4">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {whitelist.map((entry) => (
                <tr key={entry.uuid} className="border-b border-slate-800 hover:bg-slate-800/50 transition-colors">
                  <td className="py-3 px-4 font-medium">{entry.name}</td>
                  <td className="py-3 px-4 text-slate-400 font-mono text-xs">{entry.uuid.substring(0, 8)}...</td>
                  <td className="py-3 px-4 text-slate-400"><TimeAgo date={entry.added_at} /></td>
                  <td className="py-3 px-4 text-right">
                    <button
                      onClick={() => handleRemove(entry.uuid)}
                      className="p-2 hover:bg-red-600/20 text-red-400 rounded transition-colors"
                      title="Quitar de whitelist"
                    >
                      <Trash2 size={16} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}