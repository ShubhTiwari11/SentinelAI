import { useEffect, useState, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  Bell,
  BookOpen,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  CircleAlert,
  Clock3,
  ExternalLink,
  LayoutDashboard,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  RefreshCw,
  Repeat2,
  ScanLine,
  Search,
  ShipWheel,
  Telescope,
  X,
} from 'lucide-react'
import { api, Dashboard, Incident, openIncident, ago } from './api'
import { Overview, Incidents, Severity } from './overview'
import { Investigation, Models, Health } from './pages'
import logo from '../sentinel.svg'
import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-sans/700.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import './style.css'

const nav = [
  ['overview', 'Overview', LayoutDashboard],
  ['incidents', 'Incidents', CircleAlert],
  ['investigation', 'Investigation', Telescope],
  ['model', 'Model performance', ChartNoAxesCombined],
  ['health', 'System health', Activity],
] as const
const route = () => location.hash.slice(1).split('/')
function App() {
  const [[page = 'overview', id], setRoute] = useState(route)
  const current = nav.find((n) => n[0] === page) ?? nav[0]
  const [data, setData] = useState<Dashboard>()
  const [hours, setHours] = useState(24)
  const [cluster, setCluster] = useState('')
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [tick, refresh] = useState(0)
  const [panel, setPanel] = useState('')
  const [compact, collapse] = useState(false)
  const [sidebar, toggle] = useState(false)
  const [busy, scanBusy] = useState(false)
  const [q, search] = useState('')
  const [matches, setMatches] = useState<Incident[]>([])
  const input = useRef<HTMLInputElement>(null)
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')
  const [resolvedSince, setResolvedSince] = useState(0)
  function view(level = '', state = 'Active') {
    setResolvedSince(state === 'Resolved' && data ? data.now - hours * 3600 : 0)
    setSeverity(level)
    setStatus(state)
    location.hash = 'incidents'
  }
  useEffect(() => {
    const navigate = () => {
      setRoute(route())
      toggle(false)
      setPanel('')
      window.scrollTo(0, 0)
    }
    const keys = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        setPanel('search')
        input.current?.focus()
      }
      if (e.key === 'Escape') {
        setPanel('')
        toggle(false)
        input.current?.blur()
      }
    }
    window.addEventListener('hashchange', navigate)
    document.addEventListener('keydown', keys)
    const timer = setInterval(() => refresh((v) => v + 1), 10000)
    return () => {
      clearInterval(timer)
      window.removeEventListener('hashchange', navigate)
      document.removeEventListener('keydown', keys)
    }
  }, [])
  useEffect(() => {
    let active = true
    api<Dashboard>(`dashboard?hours=${hours}${cluster ? '&cluster=' + encodeURIComponent(cluster) : ''}`)
      .then((d) => {
        if (active) {
          setData(d)
          setError('')
        }
      })
      .catch(() => {
        if (active) setError('Connection interrupted. Retrying…')
      })
    return () => {
      active = false
    }
  }, [hours, cluster, tick])
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(''), 4000)
    return () => clearTimeout(timer)
  }, [toast])
  useEffect(() => {
    let active = true
    if (panel === 'search' && data)
      api<Incident[]>(`incidents?cluster=${encodeURIComponent(data.cluster)}&q=${encodeURIComponent(q)}`)
        .then((rows) => {
          if (active) setMatches(rows.slice(0, 6))
        })
        .catch(() => setToast('Search unavailable'))
    return () => {
      active = false
    }
  }, [panel, q, data?.cluster])
  if (!data) return <div className="p-8">{error || 'Connecting to SentinelAI…'}</div>
  const d = data
  const change = (name: string) => {
    setPanel('')
    setCluster(name)
    setStatus('')
    setSeverity('')
    location.hash = 'overview'
  }
  async function scan() {
    scanBusy(true)
    try {
      const result = await api<{ message: string }>('scan?cluster=' + encodeURIComponent(d.cluster), 'POST')
      setToast(result.message)
      refresh((v) => v + 1)
    } catch (e) {
      setToast(String(e))
    } finally {
      scanBusy(false)
    }
  }
  const critical = d.active.filter((i) => i.severity === 'Critical')
  return (
    <div
      className={`shell ${compact ? 'compact' : ''} ${sidebar ? 'drawer' : ''}`}
      onClick={() => setPanel('')}
    >
      {sidebar && <button className="shade" onClick={() => toggle(false)} aria-label="Close navigation" />}
      <aside>
        <a className="brand" href="#overview" onClick={() => toggle(false)}>
          <img src={logo} alt="" />
          <span>
            Sentinel<span>AI</span>
          </span>
        </a>
        <nav>
          {nav.map(([key, label, Icon], i) => (
            <div key={key}>
              {i === 0 && <h4>Workspace</h4>}
              {i === 3 && <h4>Platform</h4>}
              <a
                href={'#' + key}
                title={label}
                className={current[0] === key ? 'selected' : ''}
                onClick={() => {
                  toggle(false)
                  if (key === 'incidents') {
                    setSeverity('')
                    setStatus('')
                    setResolvedSince(0)
                  }
                }}
              >
                <Icon size={18} />
                <span>{label}</span>
                {key === 'incidents' && <b>{d.active.length}</b>}
              </a>
            </div>
          ))}
        </nav>
        <div className="sidebase">
          <div className="mode">
            <div>
              {d.replay ? <Repeat2 size={17} /> : <Radar size={17} />}{' '}
              {d.replay ? 'Replay mode' : 'Cluster mode'}
            </div>
            <p>{d.replay ? 'Synthetic incident data' : 'K8sGPT diagnostics'}</p>
          </div>
          <a href="/docs" target="_blank" rel="noreferrer" title="API documentation">
            <BookOpen size={17} />
            <span>API reference</span>
            <ExternalLink size={13} />
          </a>
          <button onClick={() => collapse(!compact)} title="Toggle sidebar">
            {compact ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
            <span>Collapse sidebar</span>
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header>
          <button className="mobile" onClick={() => toggle(true)} aria-label="Open navigation">
            <Menu />
          </button>
          <div className="relative" onClick={(e) => e.stopPropagation()}>
            <button className="cluster" onClick={() => setPanel(panel === 'cluster' ? '' : 'cluster')}>
              <ShipWheel size={22} />
              {d.cluster}
              <ChevronDown size={15} />
            </button>
            {panel === 'cluster' && (
              <div className="popover">
                <h4>Clusters</h4>
                {d.clusters.map((c) => (
                  <button key={c} onClick={() => change(c)}>
                    {c}
                    {c === d.cluster && <Check size={15} />}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div
            className={'global ' + (panel === 'search' ? 'focused' : '')}
            onClick={(e) => e.stopPropagation()}
          >
            <Search
              size={17}
              onClick={() => {
                setPanel('search')
                input.current?.focus()
              }}
            />
            <input
              ref={input}
              value={q}
              onFocus={() => setPanel('search')}
              onChange={(e) => {
                setMatches([])
                search(e.target.value)
              }}
              placeholder="Search incidents..."
              aria-label="Global incident search"
              onKeyDown={(e) => {
                if (e.key === 'Enter' && matches[0]) {
                  openIncident(matches[0].id)
                  setPanel('')
                  input.current?.blur()
                }
              }}
            />
            <kbd>⌘ K</kbd>
            {panel === 'search' && (
              <div className="popover results">
                <h4>{q ? 'Search results' : 'Recent incidents'}</h4>
                {matches.length === 0 && <p>No matches</p>}
                {matches.map((i) => (
                  <button
                    key={i.id}
                    onClick={() => {
                      openIncident(i.id)
                      setPanel('')
                    }}
                  >
                    <span>
                      {i.category}
                      <small>{i.resource}</small>
                    </span>
                    <Severity level={i.severity} />
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="grow" />
          <a
            className={'live ' + (error ? 'offline' : '')}
            href="#health"
            title="API connection · refreshes every 10 seconds"
          >
            <i />
            {error ? 'Offline' : 'Live'}
          </a>
          <div className="relative" onClick={(e) => e.stopPropagation()}>
            <button
              className="bell"
              onClick={() => setPanel(panel === 'alerts' ? '' : 'alerts')}
              aria-label="Critical notifications"
            >
              <Bell size={20} />
              {critical.length > 0 && <i />}
            </button>
            {panel === 'alerts' && (
              <div className="popover alerts">
                <h4>Critical incidents</h4>
                {!critical.length && <p>No critical incidents</p>}
                {critical.map((i) => (
                  <button
                    key={i.id}
                    onClick={() => {
                      openIncident(i.id)
                      setPanel('')
                    }}
                  >
                    <span>
                      {i.category}
                      <small>{i.resource}</small>
                    </span>
                    <small>{ago(i.at)}</small>
                  </button>
                ))}
              </div>
            )}
          </div>
        </header>
        <main>
          {error && <p className="error">{error}</p>}
          <div className="titlebar">
            <div className="flex items-center gap-4">
              <h1>{current[1]}</h1>
              {current[0] === 'overview' && (
                <span className={'condition ' + d.health}>
                  <i />
                  Cluster {d.health.toLowerCase()}
                </span>
              )}
              {d.replay && <small className={compact ? '' : 'replay-mobile'}>Replay</small>}
            </div>
            <div className="flex gap-3">
              {current[0] === 'overview' && (
                <label className="picker">
                  <Clock3 size={16} />
                  <select
                    aria-label="Time range"
                    value={hours}
                    onChange={(e) => setHours(Number(e.target.value))}
                  >
                    {[6, 24, 72, 168].map((h) => (
                      <option value={h} key={h}>
                        Last {h < 48 ? `${h} hours` : `${h / 24} days`}
                      </option>
                    ))}
                  </select>
                  <ChevronDown size={15} />
                </label>
              )}
              {['overview', 'incidents'].includes(current[0]) && (
                <button
                  className="primary"
                  onClick={scan}
                  disabled={busy}
                  title={d.replay ? 'Replay the next synthetic finding' : 'Run K8sGPT'}
                >
                  {busy ? <RefreshCw className="animate-spin" size={17} /> : <ScanLine size={18} />}
                  {busy ? 'Scanning…' : 'Scan cluster'}
                </button>
              )}
            </div>
          </div>
          {current[0] === 'overview' && <Overview d={d} view={view} hours={hours} />}
          {page === 'incidents' && (
            <Incidents
              d={d}
              severity={severity}
              status={status}
              resolvedSince={resolvedSince}
              setSeverity={setSeverity}
              setStatus={(s) => {
                setResolvedSince(0)
                setStatus(s)
              }}
            />
          )}
          {page === 'investigation' && (
            <Investigation
              key={id || d.active[0]?.id}
              id={id || d.active[0]?.id}
              d={d}
              refresh={() => refresh((v) => v + 1)}
            />
          )}
          {page === 'model' && <Models />}
          {page === 'health' && <Health d={d} />}
        </main>
      </div>
      {toast && (
        <button role="status" className="toast" onClick={() => setToast('')}>
          {toast}
          <X size={16} />
        </button>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
