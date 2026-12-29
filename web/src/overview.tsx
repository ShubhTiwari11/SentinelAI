import { useMemo, useState, useEffect } from 'react'
import {
  Activity,
  ArrowRight,
  ArrowUpDown,
  Box,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  Clock3,
  GitPullRequest,
  OctagonAlert,
  Search,
  X,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  SortingState,
  useReactTable,
} from '@tanstack/react-table'
import { ago, api, Dashboard, Incident, levels, openIncident, palette, stamp } from './api'

export function Severity({ level }: { level: string }) {
  return (
    <span className={'severity ' + level}>
      <i />
      {level}
    </span>
  )
}
export function Status({ status }: { status: string }) {
  return (
    <span className={'status ' + status}>
      <i />
      {status}
    </span>
  )
}
type View = (level?: string, status?: string) => void
const metrics = [
  ['Active incidents', 'active', CircleAlert, '#d67334'],
  ['Critical incidents', 'critical', OctagonAlert, '#c24e45'],
  ['Resolved', 'resolved', CircleCheck, '#248069'],
  ['Avg. resolution', 'duration', Clock3, '#466f90'],
] as const
function Metrics({ d, view }: { d: Dashboard; view: View }) {
  return (
    <div className="metrics card">
      {metrics.map(([title, key, Icon, color], i) => {
        const number = key === 'resolved' ? d.resolved : d.series.at(-1)![key]
        return (
          <button key={key} onClick={() => view(i === 1 ? 'Critical' : '', i < 2 ? 'Active' : 'Resolved')}>
            <span>
              <Icon size={17} color={color} />
              {title}
            </span>
            <div className="value">
              <strong>
                {i === 3 ? (
                  d.resolved ? (
                    <>
                      {Math.floor(d.duration / 60)}
                      <em>m</em> {d.duration % 60}
                      <em>s</em>
                    </>
                  ) : (
                    '—'
                  )
                ) : (
                  number
                )}
              </strong>
              <div className="spark">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={d.series} margin={{ left: 1, right: 1, top: 3, bottom: 1 }}>
                    <defs>
                      <linearGradient id={key} x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={color} stopOpacity={0.24} />
                        <stop offset="100%" stopColor={color} stopOpacity={0.01} />
                      </linearGradient>
                    </defs>
                    <Area
                      dataKey={key}
                      type="monotone"
                      stroke={color}
                      strokeWidth={1.7}
                      fill={`url(#${key})`}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          </button>
        )
      })}
    </div>
  )
}
const clock = (t: number) =>
  new Date(t * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
function Trend({ d, hours }: { d: Dashboard; hours: number }) {
  const [hidden, hide] = useState('')
  const labels = ['detected', 'resolved']
  const colors = ['#137f78', '#df803f']
  const ticks = d.series.filter((_, i) => i % 4 === 0 || i === d.series.length - 1).map((p) => p.time)
  return (
    <section className="card trend">
      <div className="sectionhead">
        <h2>Incident trends</h2>
        <div className="legend">
          {labels.map((k, i) => (
            <button
              key={k}
              className={k === hidden ? 'muted' : ''}
              onClick={() => hide(hidden === k ? '' : k)}
            >
              <i style={{ borderColor: colors[i], borderStyle: i ? 'dashed' : 'solid' }} />
              {k}
            </button>
          ))}
        </div>
      </div>
      <div className="plot">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={d.series} margin={{ left: 0, right: 18, top: 10, bottom: 4 }}>
            <defs>
              <linearGradient id="trend" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#3bb0a3" stopOpacity=".26" />
                <stop offset="100%" stopColor="#3bb0a3" stopOpacity=".015" />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke="#dfdfd8" strokeDasharray="3 4" />
            <XAxis
              dataKey="time"
              ticks={ticks}
              tickFormatter={(t) =>
                hours > 24
                  ? new Date(t * 1000).toLocaleDateString('en-GB', { month: 'short', day: 'numeric' })
                  : clock(t)
              }
              minTickGap={18}
              axisLine={false}
              tickLine={false}
              tickMargin={10}
            />
            <YAxis width={32} allowDecimals={false} axisLine={false} tickLine={false} tickMargin={9} />
            <Tooltip labelFormatter={(t) => stamp(Number(t))} cursor={{ stroke: '#a4b4ae' }} />
            {labels.map((k, i) => (
              <Area
                key={k}
                type="monotone"
                hide={hidden === k}
                dataKey={k}
                name={i ? 'Resolved' : 'Detected'}
                fill={i ? 'none' : 'url(#trend)'}
                stroke={colors[i]}
                strokeWidth={2.2}
                strokeDasharray={i ? '5 4' : ''}
                isAnimationActive={false}
                activeDot={{ r: 4 }}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </section>
  )
}
function Distribution({ d, view }: { d: Dashboard; view: View }) {
  const [hover, setHover] = useState<number>()
  const items = levels.map((name, i) => ({
    name,
    value: d.active.filter((e) => e.severity === name).length,
    fill: palette[i],
  }))
  return (
    <section className="card distribution">
      <div className="sectionhead">
        <h2>Severity distribution</h2>
      </div>
      <div className="breakdown">
        <div className="ring">
          <PieChart width={170} height={170}>
            <Pie
              data={items}
              dataKey="value"
              innerRadius={57}
              outerRadius={78}
              startAngle={90}
              endAngle={-270}
              paddingAngle={2}
              isAnimationActive={false}
              stroke="none"
              onMouseLeave={() => setHover(undefined)}
              onMouseEnter={(_, i) => setHover(i)}
              onClick={(_, i) => view(levels[i])}
            >
              {items.map((s, i) => (
                <Cell key={s.name} fill={s.fill} opacity={hover === undefined || hover === i ? 1 : 0.45} />
              ))}
            </Pie>
          </PieChart>
          <div>
            <strong>{hover === undefined ? d.active.length : items[hover].value}</strong>
            {hover === undefined ? 'Active' : levels[hover]}
          </div>
        </div>
        <div className="keys">
          {items.map((s, i) => (
            <button
              key={s.name}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(undefined)}
              onClick={() => view(s.name)}
            >
              <i style={{ background: s.fill }} />
              {s.name}
              <strong>{s.value}</strong>
              <small>{Math.round((s.value * 100) / (d.active.length || 1))}%</small>
            </button>
          ))}
        </div>
      </div>
    </section>
  )
}
const helper = createColumnHelper<Incident>()
function Table({ rows, preview = false, now }: { rows: Incident[]; preview?: boolean; now: number }) {
  const [sorting, setSort] = useState<SortingState>([])
  const [page, go] = useState(0)
  useEffect(() => {
    go(0)
  }, [sorting, rows.length])
  const columns = useMemo(
    () => [
      helper.accessor('severity', {
        header: 'Severity',
        sortingFn: (a, b) => levels.indexOf(a.original.severity) - levels.indexOf(b.original.severity),
        cell: (v) => <Severity level={v.getValue()} />,
      }),
      helper.accessor('category', {
        header: 'Incident',
        cell: (v) => (
          <a className="name" href={`#investigation/${v.row.original.id}`}>
            {v.getValue()}
          </a>
        ),
      }),
      helper.accessor('resource', {
        header: 'Resource',
        cell: (v) => (
          <span className="resource">
            <Box size={15} />
            {v.getValue()}
          </span>
        ),
      }),
      helper.accessor('namespace', {
        header: 'Namespace',
        cell: (v) => <span className="namespace">{v.getValue()}</span>,
      }),
      helper.accessor('status', { header: 'Status', cell: (v) => <Status status={v.getValue()} /> }),
      helper.accessor('at', {
        header: 'Detected',
        cell: (v) => <time title={stamp(v.getValue())}>{ago(v.getValue(), now)}</time>,
      }),
    ],
    [now],
  )
  const table = useReactTable({
    columns,
    data: rows,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    state: { sorting },
    onSortingChange: setSort,
  })
  const size = preview ? 5 : 15
  const start = page * size
  return (
    <>
      {!preview && (
        <label className="sort-mobile">
          Sort by
          <select
            aria-label="Sort by"
            onChange={(e) => setSort([{ id: e.target.value, desc: e.target.value === 'at' }])}
          >
            <option value="at">Latest detected</option>
            <option value="severity">Severity</option>
            <option value="resource">Resource</option>
            <option value="category">Incident</option>
          </select>
        </label>
      )}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {table.getFlatHeaders().map((h) => (
                <th key={h.id}>
                  <button onClick={h.column.getToggleSortingHandler()}>
                    {String(h.column.columnDef.header)}
                    {h.column.getIsSorted() ? (
                      <ChevronDown
                        className={h.column.getIsSorted() === 'asc' ? 'rotate-180' : ''}
                        size={13}
                      />
                    ) : (
                      !preview && <ArrowUpDown size={12} />
                    )}
                  </button>
                </th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            {table
              .getRowModel()
              .rows.slice(start, start + size)
              .map((row) => (
                <tr key={row.original.id} onClick={() => openIncident(row.original.id)}>
                  {row.getVisibleCells().map((c) => (
                    <td key={c.id}>{flexRender(c.column.columnDef.cell, c.getContext())}</td>
                  ))}
                  <td>
                    <ChevronRight size={16} />
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      {!rows.length && <div className="empty">No matching incidents</div>}
      {!preview && rows.length > 0 && (
        <div className="pagination">
          {start + 1}–{Math.min(rows.length, start + size)} of {rows.length}
          <button disabled={!page} onClick={() => go(page - 1)} aria-label="Previous page">
            <ChevronLeft size={17} />
          </button>
          <button disabled={start + size >= rows.length} onClick={() => go(page + 1)} aria-label="Next page">
            <ChevronRight size={17} />
          </button>
        </div>
      )}
    </>
  )
}
export function Overview({ d, view, hours }: { d: Dashboard; view: View; hours: number }) {
  return (
    <div className="stack">
      <Metrics d={d} view={view} />
      <div className="charts">
        <Trend d={d} hours={hours} />
        <Distribution d={d} view={view} />
      </div>
      <section className="card">
        <div className="sectionhead">
          <h2>
            Active incidents <b>{d.active.length}</b>
          </h2>
          <button className="link" onClick={() => view()}>
            View all incidents <ArrowRight size={15} />
          </button>
        </div>
        <Table rows={d.active} preview now={d.now} />
      </section>
      <div className="split">
        <section className="card">
          <div className="sectionhead">
            <h2>Recent deployments</h2>
            <GitPullRequest size={18} />
          </div>
          {d.changes.map((c, i) => (
            <details className="item" key={i}>
              <summary>
                <Box size={16} />
                <span>{c.name}</span>
                <code>rev {c.revision}</code>
                <time>{ago(c.at, d.now)}</time>
              </summary>
              <p>
                {c.namespace} · {c.image} · {Math.round(c.availability * 100)}% available · +{c.restarts}{' '}
                restarts
                {d.anomalies.some((a) => a.name === c.name && a.at === c.at) && ' · Isolation Forest outlier'}
              </p>
            </details>
          ))}
          {!d.changes.length && <div className="empty">No revisions observed</div>}
        </section>
        <section className="card">
          <div className="sectionhead">
            <h2>Live activity</h2>
            <Activity size={18} />
          </div>
          {d.activity.map((e, i) => (
            <button key={i} className="item feed" onClick={() => openIncident(e.id)}>
              <Status status={e.action} />
              <span>{e.resource}</span>
              <time>{ago(e.when, d.now)}</time>
            </button>
          ))}
          {!d.activity.length && <div className="empty">No events in this range</div>}
        </section>
      </div>
    </div>
  )
}
export function Incidents({
  d,
  severity,
  status,
  resolvedSince,
  setSeverity,
  setStatus,
}: {
  d: Dashboard
  severity: string
  status: string
  resolvedSince: number
  setSeverity: (s: string) => void
  setStatus: (s: string) => void
}) {
  const [all, set] = useState<Incident[]>([])
  const [q, search] = useState('')
  const [ns, namespace] = useState('')
  const [failed, fail] = useState(false)
  useEffect(() => {
    let active = true
    api<Incident[]>('incidents?cluster=' + encodeURIComponent(d.cluster))
      .then((r) => {
        if (active) {
          set(r)
          fail(false)
        }
      })
      .catch(() => fail(true))
    return () => {
      active = false
    }
  }, [d])
  const rows = all.filter(
    (e) =>
      (!ns || e.namespace === ns) &&
      (!severity || severity === e.severity) &&
      (!resolvedSince || (e.resolved && e.resolved >= resolvedSince)) &&
      (!status || (status === 'Active' ? e.status !== 'Resolved' : status === e.status)) &&
      [e.id, e.category, e.resource, e.namespace].some((f) => f.toLowerCase().includes(q.toLowerCase())),
  )
  function pick(label: string, options: string[], value: string, action: (s: string) => void) {
    return (
      <label className="picker">
        <select aria-label={label} value={value} onChange={(e) => action(e.target.value)}>
          <option value="">{label}</option>
          {options.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <ChevronDown size={15} />
      </label>
    )
  }
  return (
    <section className="card">
      <div className="filters">
        <label className="picker grow">
          <Search size={16} />
          <input placeholder="Filter incidents..." value={q} onChange={(e) => search(e.target.value)} />
        </label>
        {pick('All severities', levels, severity, setSeverity)}
        {pick('All namespaces', [...new Set(all.map((e) => e.namespace))].sort(), ns, namespace)}
        {pick('All statuses', ['Active', 'Open', 'Investigating', 'Resolved'], status, setStatus)}
        {resolvedSince > 0 && <small>Since {stamp(resolvedSince)}</small>}
        {(q || severity || status || ns) && (
          <button
            className="link"
            onClick={() => {
              search('')
              namespace('')
              setStatus('')
              setSeverity('')
            }}
          >
            <X size={15} />
            Clear
          </button>
        )}
      </div>
      {failed ? <div className="empty">Unable to load incidents</div> : <Table rows={rows} now={d.now} />}
    </section>
  )
}
