import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import { useEffect } from 'react'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import Players from './pages/Players'
import Backups from './pages/Backups'
import Whitelist from './pages/Whitelist'
import Logs from './pages/Logs'
import Settings from './pages/Settings'
import Login from './pages/Login'
import Recover from './pages/Recover'
import { useStore } from './store/store'

function App() {
  const { initializeStore, error, auth } = useStore()
  const isAuthed = Boolean(auth.token)

  useEffect(() => {
    if (isAuthed) initializeStore()
  }, [isAuthed])

  if (!isAuthed) {
    return (
      <Router>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/recuperar" element={<Recover />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </Router>
    )
  }

  return (
    <Router>
      <Layout>
        {error && (
          <div className="fixed top-4 right-4 bg-red-600 text-white px-6 py-3 rounded-lg shadow-lg">
            {error}
          </div>
        )}
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/players" element={<Players />} />
          <Route path="/whitelist" element={<Whitelist />} />
          <Route path="/backups" element={<Backups />} />
          <Route path="/logs" element={<Logs />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </Router>
  )
}

export default App