import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  CircleOff,
  Database,
  Eye,
  EyeOff,
  Network,
  LogOut,
  Plus,
  RefreshCw,
  RotateCcw,
  Router,
  Search,
  Server,
} from 'lucide-react'
import AddDeviceForm from './AddDeviceForm'
import type { DeviceType } from './AddDeviceForm'
import { authenticatedFetch, PermissionError } from './api'

type Session = { token: string; username: string; role: 'admin' | 'viewer'; expiresAt: number }

type DeviceStatus = 'online' | 'offline'

type Device = {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

type DeviceAnalytics = {
  device_totals: { total_devices: number; online_count: number; offline_count: number }
  device_type_counts: { device_type: DeviceType; total: number; online: number; offline: number }[]
  alert_totals: { total_alerts: number; repeated_device_count: number }
  alert_counts_by_device: { device_id: string; device_name: string; alert_count: number }[]
  repeated_alert_devices: { device_id: string; device_name: string; alert_count: number }[]
  latest_alerts: { id: number; device_id: string; device_name: string; message: string; timestamp: string }[]
}

type InventoryState =
  | { kind: 'loading' }
  | { kind: 'error'; forbidden?: boolean }
  | { kind: 'ready'; devices: Device[]; updatedAt: Date }

type AnalyticsState =
  | { kind: 'loading' }
  | { kind: 'error'; forbidden?: boolean }
  | { kind: 'ready'; analytics: DeviceAnalytics }

type FilteredInventory = {
  query: string
  refreshKey: number
  state: InventoryState
}

function isDevice(value: unknown): value is Device {
  if (typeof value !== 'object' || value === null) return false
  const device = value as Record<string, unknown>
  return (
    typeof device.device_id === 'string' &&
    typeof device.name === 'string' &&
    (device.device_type === 'router' || device.device_type === 'switch' || device.device_type === 'server') &&
    typeof device.ip_address === 'string' &&
    (device.status === 'online' || device.status === 'offline')
  )
}

async function fetchDevices(signal: AbortSignal, token: string, query = ''): Promise<Device[]> {
  const response = await authenticatedFetch(query ? `/devices?${query}` : '/devices', token, { signal })
  if (!response.ok) throw new Error('Unable to load devices')
  const data: unknown = await response.json()
  if (!Array.isArray(data) || !data.every(isDevice)) {
    throw new Error('Invalid device response')
  }
  return data
}

function isDeviceAnalytics(value: unknown): value is DeviceAnalytics {
  if (typeof value !== 'object' || value === null) return false
  const analytics = value as Record<string, unknown>
  const isCount = (item: unknown): item is number => Number.isInteger(item) && (item as number) >= 0
  const isDeviceCount = (item: unknown): boolean => {
    if (typeof item !== 'object' || item === null) return false
    const row = item as Record<string, unknown>
    return typeof row.device_id === 'string' && typeof row.device_name === 'string' && isCount(row.alert_count)
  }
  const totals = analytics.device_totals as Record<string, unknown> | null
  const alertTotals = analytics.alert_totals as Record<string, unknown> | null
  return (
    totals !== null && typeof totals === 'object' &&
    isCount(totals.total_devices) && isCount(totals.online_count) && isCount(totals.offline_count) &&
    alertTotals !== null && typeof alertTotals === 'object' &&
    isCount(alertTotals.total_alerts) && isCount(alertTotals.repeated_device_count) &&
    Array.isArray(analytics.device_type_counts) && analytics.device_type_counts.every((item) => {
      if (typeof item !== 'object' || item === null) return false
      const row = item as Record<string, unknown>
      return (row.device_type === 'router' || row.device_type === 'switch' || row.device_type === 'server') &&
        isCount(row.total) && isCount(row.online) && isCount(row.offline)
    }) &&
    Array.isArray(analytics.alert_counts_by_device) && analytics.alert_counts_by_device.every(isDeviceCount) &&
    Array.isArray(analytics.repeated_alert_devices) && analytics.repeated_alert_devices.every(isDeviceCount) &&
    Array.isArray(analytics.latest_alerts) && analytics.latest_alerts.every((item) => {
      if (typeof item !== 'object' || item === null) return false
      const row = item as Record<string, unknown>
      return Number.isInteger(row.id) && typeof row.device_id === 'string' &&
        typeof row.device_name === 'string' && typeof row.message === 'string' &&
        typeof row.timestamp === 'string' && !Number.isNaN(Date.parse(row.timestamp))
    })
  )
}

async function fetchDeviceAnalytics(signal: AbortSignal, token: string): Promise<DeviceAnalytics> {
  const response = await authenticatedFetch('/analytics/devices', token, { signal })
  if (!response.ok) throw new Error('Unable to load analytics')
  const data: unknown = await response.json()
  if (!isDeviceAnalytics(data)) throw new Error('Invalid analytics response')
  return data
}

function DeviceIcon({ type }: { type: DeviceType }) {
  if (type === 'router') return <Router size={16} aria-hidden="true" />
  if (type === 'switch') return <Network size={16} aria-hidden="true" />
  return <Server size={16} aria-hidden="true" />
}

function DeviceStatusControl({ device, token, onUpdated }: { device: Device; token: string; onUpdated: () => void }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const requestRef = useRef<AbortController | null>(null)

  useEffect(() => () => requestRef.current?.abort(), [])

  async function changeStatus(status: DeviceStatus) {
    if (pending || status === device.status) return
    const controller = new AbortController()
    requestRef.current = controller
    setPending(true)
    setError('')
    try {
      const response = await authenticatedFetch(`/devices/${encodeURIComponent(device.device_id)}/status`, token, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
        signal: controller.signal,
      })
      if (!response.ok) throw new Error('Status update failed')
      if (!controller.signal.aborted) onUpdated()
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof PermissionError ? 'You do not have permission to change status.' : 'Unable to update status. Try again.')
    } finally {
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <div className="status-control"><select aria-label={`Change status for ${device.name} (${device.device_id})`} value={device.status} disabled={pending} onChange={(event) => void changeStatus(event.target.value as DeviceStatus)}><option value="online">Online</option><option value="offline">Offline</option></select>{error && <span className="status-control-error" role="alert">{error}</span>}</div>
}

function Dashboard({ session, onLogout }: { session: Session; onLogout: () => void }) {
  const [inventory, setInventory] = useState<InventoryState>({ kind: 'loading' })
  const [analyticsState, setAnalyticsState] = useState<AnalyticsState>({ kind: 'loading' })
  const [refreshKey, setRefreshKey] = useState(0)
  const [showAddDevice, setShowAddDevice] = useState(false)
  const [successMessage, setSuccessMessage] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<DeviceStatus | ''>('')
  const [typeFilter, setTypeFilter] = useState<DeviceType | ''>('')
  const [filteredInventory, setFilteredInventory] = useState<FilteredInventory | null>(null)

  const params = new URLSearchParams()
  if (search.trim()) params.set('search', search.trim())
  if (statusFilter) params.set('status', statusFilter)
  if (typeFilter) params.set('device_type', typeFilter)
  const filterQuery = params.toString()
  const hasFilterInput = search !== '' || statusFilter !== '' || typeFilter !== ''

  useEffect(() => {
    const controller = new AbortController()

    async function loadDevices() {
      setInventory({ kind: 'loading' })
      try {
        const devices = await fetchDevices(controller.signal, session.token)
        if (!controller.signal.aborted) setInventory({ kind: 'ready', devices, updatedAt: new Date() })
      } catch (error) {
        if (!controller.signal.aborted) setInventory({ kind: 'error', forbidden: error instanceof PermissionError })
      }
    }

    void loadDevices()
    return () => controller.abort()
  }, [refreshKey, session.token])

  useEffect(() => {
    const controller = new AbortController()

    async function loadAnalytics() {
      setAnalyticsState({ kind: 'loading' })
      try {
        const analytics = await fetchDeviceAnalytics(controller.signal, session.token)
        if (!controller.signal.aborted) setAnalyticsState({ kind: 'ready', analytics })
      } catch (error) {
        if (!controller.signal.aborted) setAnalyticsState({ kind: 'error', forbidden: error instanceof PermissionError })
      }
    }

    void loadAnalytics()
    return () => controller.abort()
  }, [refreshKey, session.token])

  useEffect(() => {
    if (!filterQuery) return
    const controller = new AbortController()

    async function loadFilteredDevices() {
      setFilteredInventory({ query: filterQuery, refreshKey, state: { kind: 'loading' } })
      try {
        const devices = await fetchDevices(controller.signal, session.token, filterQuery)
        if (!controller.signal.aborted) {
          setFilteredInventory({ query: filterQuery, refreshKey, state: { kind: 'ready', devices, updatedAt: new Date() } })
        }
      } catch (error) {
        if (!controller.signal.aborted) setFilteredInventory({ query: filterQuery, refreshKey, state: { kind: 'error', forbidden: error instanceof PermissionError } })
      }
    }

    void loadFilteredDevices()
    return () => controller.abort()
  }, [filterQuery, refreshKey, session.token])

  const devices = inventory.kind === 'ready' ? inventory.devices : []
  const visibleInventory: InventoryState = filterQuery
    ? filteredInventory?.query === filterQuery && filteredInventory.refreshKey === refreshKey
      ? filteredInventory.state
      : { kind: 'loading' }
    : inventory
  const visibleDevices = visibleInventory.kind === 'ready' ? visibleInventory.devices : []
  const onlineCount = devices.filter((device) => device.status === 'online').length
  const offlineCount = devices.filter((device) => device.status === 'offline').length
  const count = (value: number) => (inventory.kind === 'ready' ? value : '--')

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark"><Activity size={21} strokeWidth={2.2} aria-hidden="true" /></span>
            <div>
              <h1>NetPulse</h1>
              <span className="brand-subtitle">NETWORK OPERATIONS</span>
            </div>
          </div>
          <div className="account-actions"><span className="topbar-context"><span className="context-dot" /> {session.username} / {session.role}</span><button className="signout-button" type="button" onClick={onLogout} title="Sign out"><LogOut size={15} aria-hidden="true" /> Sign out</button></div>
        </div>
      </header>

      <main className="workspace">
        <div className="page-heading">
          <div>
            <p className="eyebrow">WORKSPACE <span>/</span> DEVICES</p>
            <h2>Device inventory</h2>
            <p className="page-description">Network assets and their current status</p>
          </div>
          <div className="heading-actions">
            <span className="sync-label" aria-live="polite">
              {inventory.kind === 'ready'
                ? `Updated ${inventory.updatedAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
                : inventory.kind === 'loading' ? 'Updating inventory' : 'Update unavailable'}
            </span>
            <button
              className="icon-button"
              type="button"
              title="Refresh inventory"
              aria-label="Refresh inventory"
              disabled={inventory.kind === 'loading'}
              onClick={() => setRefreshKey((key) => key + 1)}
            >
              <RefreshCw size={17} aria-hidden="true" />
            </button>
            {session.role === 'admin' && <button type="button" className="primary-button" onClick={() => { setSuccessMessage(''); setShowAddDevice(true) }}>
              <Plus size={16} aria-hidden="true" /> Add device
            </button>}
          </div>
        </div>

        {successMessage && <div className="success-message" role="status"><CheckCircle2 size={17} aria-hidden="true" /><span>{successMessage}</span></div>}

        <section className="metrics" aria-label="Inventory summary">
          <article className="metric metric-total">
            <div className="metric-top"><span>Total devices</span><Database size={17} aria-hidden="true" /></div>
            <strong>{count(devices.length)}</strong>
            <span className="metric-caption">Registered assets</span>
          </article>
          <article className="metric metric-online">
            <div className="metric-top"><span>Online devices</span><CheckCircle2 size={17} aria-hidden="true" /></div>
            <strong>{count(onlineCount)}</strong>
            <span className="metric-caption"><span className="status-dot online" /> Online</span>
          </article>
          <article className="metric metric-offline">
            <div className="metric-top"><span>Offline devices</span><CircleOff size={17} aria-hidden="true" /></div>
            <strong>{count(offlineCount)}</strong>
            <span className="metric-caption"><span className="status-dot offline" /> Offline</span>
          </article>
        </section>

        <section className="analytics-grid" aria-label="Device and alert analytics">
          <section className="analytics-section" aria-labelledby="device-analytics-title">
            <div className="analytics-heading">
              <div>
                <p className="eyebrow section-eyebrow">INVENTORY BREAKDOWN</p>
                <h3 id="device-analytics-title">Device analytics</h3>
              </div>
              {analyticsState.kind === 'ready' && <span className="record-count">{analyticsState.analytics.device_totals.total_devices} devices</span>}
            </div>
            {analyticsState.kind === 'loading' && <div className="analytics-state" role="status">Loading device analytics...</div>}
            {analyticsState.kind === 'error' && (
              <div className="analytics-state analytics-error" role="alert">
                <span>{analyticsState.forbidden ? 'You do not have permission to view analytics.' : 'Device analytics are unavailable.'}</span>
                <button type="button" className="retry-button" onClick={() => setRefreshKey((key) => key + 1)}>Retry</button>
              </div>
            )}
            {analyticsState.kind === 'ready' && (
              <>
                <div className="analytics-legend" aria-label="Chart legend">
                  <span><i className="legend-online" /> Online</span>
                  <span><i className="legend-offline" /> Offline</span>
                </div>
                <div className="device-chart">
                  {analyticsState.analytics.device_type_counts.map((row) => {
                    const maxCount = Math.max(1, ...analyticsState.analytics.device_type_counts.map((item) => item.total))
                    const onlineWidth = `${(row.online / maxCount) * 100}%`
                    const offlineWidth = `${(row.offline / maxCount) * 100}%`
                    return (
                      <div className="device-chart-row" key={row.device_type}>
                        <span className="chart-type">{row.device_type}</span>
                        <div className="chart-track" role="img" aria-label={`${row.device_type}: ${row.online} online, ${row.offline} offline`}>
                          <span className="chart-online" style={{ width: onlineWidth }} />
                          <span className="chart-offline" style={{ width: offlineWidth }} />
                        </div>
                        <span className="chart-total">{row.total}</span>
                      </div>
                    )
                  })}
                </div>
              </>
            )}
          </section>

          <section className="analytics-section" aria-labelledby="alert-analytics-title">
            <div className="analytics-heading">
              <div>
                <p className="eyebrow section-eyebrow">EVENT ACTIVITY</p>
                <h3 id="alert-analytics-title">Alert analytics</h3>
              </div>
            </div>
            {analyticsState.kind === 'loading' && <div className="analytics-state" role="status">Loading alert analytics...</div>}
            {analyticsState.kind === 'error' && <div className="analytics-state" role="status">{analyticsState.forbidden ? 'You do not have permission to view alerts.' : 'Alert analytics are unavailable.'}</div>}
            {analyticsState.kind === 'ready' && (
              <>
                <div className="alert-totals">
                  <div><span>Total alerts</span><strong>{analyticsState.analytics.alert_totals.total_alerts}</strong></div>
                  <div><span>Repeated-alert devices</span><strong>{analyticsState.analytics.alert_totals.repeated_device_count}</strong></div>
                </div>
                <div className="alert-detail-grid">
                  <div className="alert-detail">
                    <h4>Repeated alerts</h4>
                    {analyticsState.analytics.repeated_alert_devices.length === 0
                      ? <p className="analytics-empty">No devices have repeated alerts.</p>
                      : (
                        <div className="repeat-list">
                          {analyticsState.analytics.repeated_alert_devices.map((device) => (
                            <div className="repeat-row" key={device.device_id}>
                              <span><strong>{device.device_name}</strong><small>{device.device_id}</small></span>
                              <b>{device.alert_count}</b>
                            </div>
                          ))}
                        </div>
                      )}
                  </div>
                  <div className="alert-detail">
                    <h4>Latest alerts</h4>
                    {analyticsState.analytics.latest_alerts.length === 0
                      ? <p className="analytics-empty">No alerts recorded.</p>
                      : (
                        <div className="latest-list">
                          {analyticsState.analytics.latest_alerts.map((alert) => (
                            <article className="latest-alert" key={alert.id}>
                              <div><strong>{alert.device_name}</strong><time dateTime={alert.timestamp}>{new Date(alert.timestamp).toLocaleString()}</time></div>
                              <p>{alert.message}</p>
                            </article>
                          ))}
                        </div>
                      )}
                  </div>
                </div>
              </>
            )}
          </section>
        </section>

        <section className="inventory-section" aria-labelledby="inventory-title">
          <div className="section-heading">
            <div>
              <p className="eyebrow section-eyebrow">DEVICE DIRECTORY</p>
              <h3 id="inventory-title">All devices</h3>
            </div>
            <span className="record-count" aria-live="polite">{visibleInventory.kind === 'ready' ? `${visibleDevices.length} ${visibleDevices.length === 1 ? 'record' : 'records'}` : '--'}</span>
          </div>

          <div className="filter-bar" role="search" aria-label="Device filters">
            <div className="filter-field filter-search">
              <label htmlFor="device-search">Search</label>
              <div className="search-input"><Search size={16} aria-hidden="true" /><input id="device-search" type="search" placeholder="Name, ID or IP address" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
            </div>
            <div className="filter-field">
              <label htmlFor="status-filter">Status</label>
              <select id="status-filter" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as DeviceStatus | '')}>
                <option value="">All statuses</option><option value="online">Online</option><option value="offline">Offline</option>
              </select>
            </div>
            <div className="filter-field">
              <label htmlFor="type-filter">Device type</label>
              <select id="type-filter" value={typeFilter} onChange={(event) => setTypeFilter(event.target.value as DeviceType | '')}>
                <option value="">All types</option><option value="router">Router</option><option value="switch">Switch</option><option value="server">Server</option>
              </select>
            </div>
            <button type="button" className="clear-filters" disabled={!hasFilterInput} onClick={() => { setSearch(''); setStatusFilter(''); setTypeFilter('') }}>
              <RotateCcw size={14} aria-hidden="true" /> Clear filters
            </button>
          </div>

          {visibleInventory.kind === 'loading' && (
            <div className="state-panel" role="status"><RefreshCw className="loading-icon" size={19} aria-hidden="true" /><span>Loading devices...</span></div>
          )}
          {visibleInventory.kind === 'error' && (
            <div className="state-panel state-error" role="alert">
              <AlertCircle size={20} aria-hidden="true" />
              <div><strong>{visibleInventory.forbidden ? 'Permission denied' : 'Unable to load devices'}</strong><p>{visibleInventory.forbidden ? 'You do not have permission to view devices.' : 'Check that the NetPulse API is available, then try again.'}</p></div>
              <button type="button" className="retry-button" onClick={() => setRefreshKey((key) => key + 1)}>Try again</button>
            </div>
          )}
          {visibleInventory.kind === 'ready' && visibleDevices.length === 0 && (
            <div className="state-panel empty-state" role="status"><Database size={20} aria-hidden="true" /><span>{filterQuery ? 'No devices match your filters.' : 'No devices found'}</span></div>
          )}
          {visibleInventory.kind === 'ready' && visibleDevices.length > 0 && (
            <div className="table-scroll" role="region" aria-label="Device inventory table" tabIndex={0}>
              <table>
                <thead><tr><th scope="col">Device ID</th><th scope="col">Name</th><th scope="col">Type</th><th scope="col">IP address</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {visibleDevices.map((device) => (
                    <tr key={device.device_id}>
                      <td className="device-id">{device.device_id}</td>
                      <td className="device-name">{device.name}</td>
                      <td><span className="device-type"><span className="type-icon"><DeviceIcon type={device.device_type} /></span>{device.device_type}</span></td>
                      <td className="ip-address">{device.ip_address}</td>
                      <td>{session.role === 'admin' ? <DeviceStatusControl device={device} token={session.token} onUpdated={() => setRefreshKey((key) => key + 1)} /> : <span className={`status-label ${device.status}`}><span className={`status-dot ${device.status}`} />{device.status}</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <footer className="workspace-footer"><span>NETPULSE <span className="footer-separator">/</span> DEVICE INVENTORY</span><span>OPERATIONS WORKSPACE</span></footer>
      </main>
      {showAddDevice && (
        <AddDeviceForm
          token={session.token}
          onClose={() => setShowAddDevice(false)}
          onCreated={(name) => {
            setShowAddDevice(false)
            setSuccessMessage(`${name} was added.`)
            setRefreshKey((key) => key + 1)
          }}
        />
      )}
    </div>
  )
}

function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const loginRequest = useRef<AbortController | null>(null)

  useEffect(() => () => loginRequest.current?.abort(), [])

  useEffect(() => {
    if (!session) return
    const expire = (event: Event) => {
      if ((event as CustomEvent<string>).detail === session.token) {
        setSession(null)
        setError('Your session has expired. Sign in again.')
      }
    }
    const timer = window.setTimeout(() => {
      setSession(null)
      setError('Your session has expired. Sign in again.')
    }, Math.max(0, session.expiresAt - Date.now()))
    window.addEventListener('netpulse:expired', expire)
    return () => { window.clearTimeout(timer); window.removeEventListener('netpulse:expired', expire) }
  }, [session])

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setError('')
    const controller = new AbortController()
    loginRequest.current = controller
    try {
      const response = await fetch('/auth/login', {
        method: 'POST',
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim(), password }),
      })
      if (!response.ok) {
        setError(response.status === 401 ? 'Invalid username or password.' : 'Sign in is unavailable. Try again later.')
        return
      }
      const data: unknown = await response.json()
      if (typeof data !== 'object' || data === null) throw new Error('Invalid response')
      const result = data as Record<string, unknown>
      if (typeof result.access_token !== 'string' || typeof result.expires_in !== 'number' || result.expires_in <= 0) {
        throw new Error('Invalid response')
      }
      const profileResponse = await authenticatedFetch('/auth/me', result.access_token, { signal: controller.signal })
      if (!profileResponse.ok) throw new Error('Unable to load profile')
      const profileData: unknown = await profileResponse.json()
      if (typeof profileData !== 'object' || profileData === null) throw new Error('Invalid profile')
      const profile = profileData as Record<string, unknown>
      if (typeof profile.username !== 'string' || (profile.role !== 'admin' && profile.role !== 'viewer') || profile.is_active !== true) throw new Error('Invalid profile')
      if (controller.signal.aborted) return
      setPassword('')
      setShowPassword(false)
      setSession({ token: result.access_token, username: profile.username, role: profile.role, expiresAt: Date.now() + result.expires_in * 1000 })
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof PermissionError ? 'You do not have permission to access your profile.' : 'Unable to sign in to NetPulse. Try again.')
    } finally {
      if (!controller.signal.aborted) setSubmitting(false)
    }
  }

  if (session) return <Dashboard session={session} onLogout={() => { setSession(null); setPassword(''); setError('') }} />
  return (
    <div className="login-shell">
      <header className="login-brand"><span className="brand-mark"><Activity size={21} aria-hidden="true" /></span><span>NetPulse <small>NETWORK OPERATIONS</small></span></header>
      <main className="login-main">
        <div className="login-intro"><p className="eyebrow">OPERATIONS WORKSPACE</p><h1>Sign in</h1><p>Access your network inventory.</p></div>
        <form className="login-form" onSubmit={handleLogin}>
          <div className="form-field"><label htmlFor="login-username">Username</label><input id="login-username" autoComplete="username" maxLength={64} required value={username} onChange={(event) => setUsername(event.target.value)} /></div>
          <div className="form-field"><label htmlFor="login-password">Password</label><div className="password-input"><input id="login-password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" maxLength={1024} required value={password} onChange={(event) => setPassword(event.target.value)} /><button type="button" className="password-toggle" aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword} title={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword((visible) => !visible)}>{showPassword ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}</button></div></div>
          {error && <div className="form-error" role="alert"><AlertCircle size={17} aria-hidden="true" /><span>{error}</span></div>}
          <button type="submit" className="primary-button login-submit" disabled={submitting}>{submitting ? 'Signing in...' : 'Sign in'}</button>
        </form>
      </main>
    </div>
  )
}

export default App
