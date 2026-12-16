import { useEffect, useState } from 'react'
import { useStore } from '../store/store'
import { Button, LoadingSpinner, EmptyState, TimeAgo } from '../components/Common'
import Modal from '../components/Modal'
import { Database, Trash2, Upload, Plus, AlertTriangle, CheckCircle } from 'lucide-react'

export default function Backups() {
  const { backups, server, loading, fetchBackups, createBackup, restoreBackup, deleteBackup } = useStore()
  const [modalOpen, setModalOpen] = useState(false)
  const [selectedBackup, setSelectedBackup] = useState(null)
  const [action, setAction] = useState(null)
  const [backupName, setBackupName] = useState('')
  const [restoreError, setRestoreError] = useState(null)
  const [restoreRestart, setRestoreRestart] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [restoreDone, setRestoreDone] = useState(null)

  const serverOnline = server?.status === 'online'

  useEffect(() => {
    fetchBackups()
    const interval = setInterval(fetchBackups, 15000)
    return () => clearInterval(interval)
  }, [])

  const handleCreate = async () => {
    await createBackup(backupName || null)
    setModalOpen(false)
    setBackupName('')
  }

  const handleRestoreConfirm = async () => {
    if (!selectedBackup || restoring) return
    setRestoreError(null)
    setRestoring(true)
    try {
      const data = await restoreBackup(selectedBackup.id, serverOnline && restoreRestart)
      setRestoreDone({ name: selectedBackup.name, safety: data?.result?.safety_backup })
      setModalOpen(false)
    } catch (err) {
      const msg = err?.response?.data?.error || 'Error al restaurar el backup'
      setRestoreError(msg)
    } finally {
      setRestoring(false)
    }
  }

  const handleOpenRestore = (backup) => {
    setSelectedBackup(backup)
    setRestoreError(null)
    setRestoreRestart(false)
    setRestoreDone(null)
    setAction('restore')
    setModalOpen(true)
  }

  const handleDelete = async (backup) => {
    if (window.confirm('¿Eliminar este backup? Esta acción no se puede deshacer.')) {
      await deleteBackup(backup.id)
    }
  }

  // Modales — siempre montados, independiente del estado de backups
  const modals = (
    <>
      <Modal
        isOpen={modalOpen && action === 'create'}
        title="Crear Nuevo Backup"
        onClose={() => { setModalOpen(false); setBackupName('') }}
        onConfirm={handleCreate}
        confirmText="Crear"
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium mb-2">Nombre (opcional)</label>
            <input
              type="text"
              value={backupName}
              onChange={(e) => setBackupName(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-lg p-2 text-white"
              placeholder="Ej: backup-importante"
            />
          </div>
        </div>
      </Modal>

      <Modal
        isOpen={modalOpen && action === 'restore'}
        title={`Restaurar ${selectedBackup?.name}`}
        onClose={() => { if (!restoring) { setModalOpen(false); setRestoreError(null) } }}
        onConfirm={handleRestoreConfirm}
        confirmText={restoring ? 'Restaurando…' : 'Restaurar'}
        confirmDisabled={restoring || (serverOnline && !restoreRestart)}
      >
        <div className="space-y-4">
          <p className="text-slate-300">
            Reemplaza el mundo completo y los datos del panel (jugadores, bans, whitelist).
            La contraseña del panel se mantiene.
          </p>
          <p className="text-sm text-orange-400">
            Antes se guarda el estado actual como <code>pre-restore-…</code>.
          </p>
          {serverOnline && (
            <label className="flex items-start gap-2 bg-amber-900/20 border border-amber-500/40 rounded-lg p-3 cursor-pointer">
              <input
                type="checkbox"
                checked={restoreRestart}
                onChange={(e) => setRestoreRestart(e.target.checked)}
                disabled={restoring}
                className="mt-1"
              />
              <span className="text-sm text-amber-300">
                El servidor está online: detenerlo, restaurar y volver a encenderlo.
                Los jugadores conectados serán desconectados.
              </span>
            </label>
          )}
          {restoring && (
            <p className="text-sm text-slate-400">
              Restaurando… puede tardar unos minutos según el tamaño del mundo.
            </p>
          )}
          {restoreError && (
            <div className="flex items-start gap-2 bg-red-900/30 border border-red-500/40 rounded-lg p-3">
              <AlertTriangle size={16} className="text-red-400 mt-0.5 shrink-0" />
              <p className="text-sm text-red-300">{restoreError}</p>
            </div>
          )}
        </div>
      </Modal>
    </>
  )

  if (loading) return <LoadingSpinner />

  const header = (
    <div className="flex justify-between items-center">
      <div>
        <h1 className="text-3xl font-bold">Backups</h1>
        {serverOnline && (
          <p className="text-sm text-amber-400 flex items-center gap-1 mt-1">
            <AlertTriangle size={14} />
            Servidor online — restaurar lo detendrá y volverá a encender
          </p>
        )}
        {restoreDone && (
          <p className="text-sm text-green-400 flex items-center gap-1 mt-1">
            <CheckCircle size={14} />
            {restoreDone.name} restaurado{restoreDone.safety ? ` (respaldo previo: ${restoreDone.safety})` : ''}
          </p>
        )}
      </div>
      <Button
        id="btn-create-backup"
        onClick={() => {
          setAction('create')
          setModalOpen(true)
        }}
        className="flex items-center gap-2"
      >
        <Plus size={16} />
        Crear Backup
      </Button>
    </div>
  )

  if (backups.length === 0) {
    return (
      <div className="space-y-6">
        {header}
        <EmptyState message="No hay backups disponibles" icon={Database} />
        {modals}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {header}

      <div className="space-y-3">
        {backups.map(backup => (
          <div key={backup.id} className="card flex items-center justify-between">
            <div className="flex-1">
              <h3 className="font-semibold text-lg">{backup.name}</h3>
              <p className="text-sm text-slate-400">
                <TimeAgo date={backup.created_at} /> • {backup.size_mb}MB
              </p>
            </div>
            <div className="flex gap-3">
              <Button
                id={`btn-restore-${backup.id}`}
                variant="secondary"
                onClick={() => handleOpenRestore(backup)}
                className="flex items-center gap-2"
              >
                <Upload size={16} />
                Restaurar
              </Button>
              <Button
                id={`btn-delete-${backup.id}`}
                variant="danger"
                onClick={() => handleDelete(backup)}
                className="flex items-center gap-2"
              >
                <Trash2 size={16} />
                Eliminar
              </Button>
            </div>
          </div>
        ))}
      </div>

      {modals}
    </div>
  )
}
