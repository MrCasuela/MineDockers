import axios from 'axios'

const API_BASE = '/api'

const api = axios.create({
  baseURL: API_BASE,
  timeout: 10000,
})

// Token JWT en localStorage → header Authorization (V9)
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('panel_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// 401 → limpiar sesión y redirigir a login (V9)
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && error.response.status === 401) {
      localStorage.removeItem('panel_token')
      localStorage.removeItem('panel_user')
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

// Auth endpoints
export const login = (username, password) =>
  api.post('/login', { username, password }).then(r => r.data)
export const logout = () => api.post('/logout').then(r => r.data)
export const me = () => api.get('/me').then(r => r.data)

// Server endpoints
export const getServerInfo = () => api.get('/server/info').then(r => r.data)
export const getServerStatus = () => api.get('/server/status').then(r => r.data)
export const getServerStats = () => api.get('/server/stats').then(r => r.data)
export const getServerMemory = () => api.get('/server/memory').then(r => r.data)

export const startServer = () => api.post('/server/start').then(r => r.data)
export const stopServer = (force = false) => api.post('/server/stop', { force }).then(r => r.data)
export const restartServer = (delay = 10) => api.post('/server/restart', { delay }).then(r => r.data)
export const executeCommand = (command) => api.post('/server/command', { command }).then(r => r.data)

// Players endpoints
export const getPlayers = () => api.get('/players').then(r => r.data)
export const getPlayer = (uuid) => api.get(`/players/${uuid}`).then(r => r.data)
export const kickPlayer = (uuid, reason = 'Kicked by admin') => 
  api.post(`/players/${uuid}/kick`, { reason }).then(r => r.data)
export const banPlayer = (uuid, reason = 'Banned by admin') => 
  api.post(`/players/${uuid}/ban`, { reason }).then(r => r.data)
export const unbanPlayer = (uuid) =>
  api.post(`/players/${uuid}/unban`).then(r => r.data)
export const opPlayer = (uuid) =>
  api.post(`/players/${uuid}/op`).then(r => r.data)
export const deopPlayer = (uuid) =>
  api.post(`/players/${uuid}/deop`).then(r => r.data)

// Logs endpoints
export const getLogs = (limit = 100, type = null) => 
  api.get('/logs', { params: { limit, type } }).then(r => r.data)
export const downloadLogs = () => 
  api.get('/logs/download', { responseType: 'blob' })
    .then(r => {
      const url = window.URL.createObjectURL(new Blob([r.data]))
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', 'server-logs.txt')
      document.body.appendChild(link)
      link.click()
      link.parentElement.removeChild(link)
    })

// Backups endpoints
export const getBackups = () => api.get('/backups').then(r => r.data)
export const createBackup = (name = null) =>
  api.post('/backups/create', { name }, { timeout: 300000 }).then(r => r.data)
// restart=true: detiene el servidor, restaura y lo vuelve a encender (V30)
export const restoreBackup = (backupId, restart = false) =>
  api.post(`/backups/${encodeURIComponent(backupId)}/restore`, { restart }, { timeout: 600000 }).then(r => r.data)
export const deleteBackup = (backupId) => api.delete(`/backups/${encodeURIComponent(backupId)}/delete`).then(r => r.data)

// Bans endpoints
// source: 'minecraft' (sincronizado con banned-players.json) | 'panel-cache' (V33)
export const getBans = () => api.get('/bans').then(r => ({
  bans: r.data,
  source: r.headers['x-bans-source'] || 'panel-cache',
}))

// Whitelist endpoints (V20)
export const getWhitelist = () => api.get('/whitelist').then(r => r.data)
export const addWhitelist = (username) => api.post('/whitelist', { username }).then(r => r.data)
export const removeWhitelist = (uuid) => api.delete(`/whitelist/${uuid}`).then(r => r.data)

// Red / Duck DNS (V31)
export const getNetwork = () => api.get('/network').then(r => r.data)
export const checkNetwork = () => api.post('/network/check', null, { timeout: 20000 }).then(r => r.data)

// Settings endpoints (V23)
export const changePassword = (current, new_password, code = '') =>
  api.post('/settings/password', { current, new_password, code }).then(r => r.data)

// Recuperación + 2FA TOTP (V36)
export const recoverPassword = (username, code, new_password) =>
  api.post('/auth/recover', { username, code, new_password }).then(r => r.data)
export const get2fa = () => api.get('/auth/2fa').then(r => r.data)
export const setup2fa = (password) => api.post('/auth/2fa/setup', { password }).then(r => r.data)
export const enable2fa = (code) => api.post('/auth/2fa/enable', { code }).then(r => r.data)
export const disable2fa = (password, code) =>
  api.post('/auth/2fa/disable', { password, code }).then(r => r.data)
export const regenerateRecovery = (password, code) =>
  api.post('/auth/2fa/recovery-codes', { password, code }).then(r => r.data)

export default api
