import { useEffect, useState } from 'react'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  CircleOff,
  Database,
  Network,
  RefreshCw,
  Router,
  Server,
} from 'lucide-react'

type DeviceType = 'router' | 'switch' | 'server'
type DeviceStatus = 'online' | 'offline'

type Device = {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

type InventoryState =
  | { kind: 'loading' }
  | { kind: 'error' }
  | { kind: 'ready'; devices: Device[]; updatedAt: Date }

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

function DeviceIcon({ type }: { type: DeviceType }) {
  if (type === 'router') return <Router size={16} aria-hidden="true" />
  if (type === 'switch') return <Network size={16} aria-hidden="true" />
  return <Server size={16} aria-hidden="true" />
}

function App() {
  const [inventory, setInventory] = useState<InventoryState>({ kind: 'loading' })
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    async function loadDevices() {
      setInventory({ kind: 'loading' })
      try {
        const response = await fetch('/devices', { signal: controller.signal })
        if (!response.ok) throw new Error('Unable to load devices')
        const data: unknown = await response.json()
        if (!Array.isArray(data) || !data.every(isDevice)) {
          throw new Error('Invalid device response')
        }
        setInventory({ kind: 'ready', devices: data, updatedAt: new Date() })
      } catch {
        if (!controller.signal.aborted) setInventory({ kind: 'error' })
      }
    }

    void loadDevices()
    return () => controller.abort()
  }, [refreshKey])

  const devices = inventory.kind === 'ready' ? inventory.devices : []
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
          <span className="topbar-context"><span className="context-dot" /> INVENTORY</span>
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
          </div>
        </div>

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

        <section className="inventory-section" aria-labelledby="inventory-title">
          <div className="section-heading">
            <div>
              <p className="eyebrow section-eyebrow">DEVICE DIRECTORY</p>
              <h3 id="inventory-title">All devices</h3>
            </div>
            <span className="record-count">{inventory.kind === 'ready' ? `${devices.length} ${devices.length === 1 ? 'record' : 'records'}` : '--'}</span>
          </div>

          {inventory.kind === 'loading' && (
            <div className="state-panel" role="status"><RefreshCw className="loading-icon" size={19} aria-hidden="true" /><span>Loading devices...</span></div>
          )}
          {inventory.kind === 'error' && (
            <div className="state-panel state-error" role="alert">
              <AlertCircle size={20} aria-hidden="true" />
              <div><strong>Unable to load devices</strong><p>Check that the NetPulse API is available, then try again.</p></div>
              <button type="button" className="retry-button" onClick={() => setRefreshKey((key) => key + 1)}>Try again</button>
            </div>
          )}
          {inventory.kind === 'ready' && devices.length === 0 && (
            <div className="state-panel empty-state" role="status"><Database size={20} aria-hidden="true" /><span>No devices found</span></div>
          )}
          {inventory.kind === 'ready' && devices.length > 0 && (
            <div className="table-scroll" role="region" aria-label="Device inventory table" tabIndex={0}>
              <table>
                <thead><tr><th scope="col">Device ID</th><th scope="col">Name</th><th scope="col">Type</th><th scope="col">IP address</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {devices.map((device) => (
                    <tr key={device.device_id}>
                      <td className="device-id">{device.device_id}</td>
                      <td className="device-name">{device.name}</td>
                      <td><span className="device-type"><span className="type-icon"><DeviceIcon type={device.device_type} /></span>{device.device_type}</span></td>
                      <td className="ip-address">{device.ip_address}</td>
                      <td><span className={`status-label ${device.status}`}><span className={`status-dot ${device.status}`} />{device.status}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <footer className="workspace-footer"><span>NETPULSE <span className="footer-separator">/</span> DEVICE INVENTORY</span><span>OPERATIONS WORKSPACE</span></footer>
      </main>
    </div>
  )
}

export default App
