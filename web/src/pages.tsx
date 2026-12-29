import { useEffect, useState } from 'react'
import {
  Activity,
  ArrowRight,
  Box,
  ChevronDown,
  ClipboardCheck,
  Database,
  FileSearch,
  History,
  RefreshCw,
  Server,
} from 'lucide-react'
import { BarChart, Bar, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, Change, Dashboard, Detail, Match, openIncident, Performance, Report, stamp } from './api'
import { Severity, Status } from './overview'

function HistoryList({ items }: { items: Match[] }) {
  return (
    <section className="card">
      <div className="sectionhead">
        <h2>Historical matches</h2>
        <History size={17} />
      </div>
      {!items.length && <p className="empty">No similar prior resolutions</p>}
      {items.map((i) => (
        <button className="match" key={i.id} onClick={() => openIncident(i.id)}>
          <div>
            <strong>{i.resource}</strong>
            <em>{Math.round(i.similarity * 100)}% match</em>
          </div>
          <small>
            {i.category} · {stamp(i.at)}
          </small>
          <p>{i.resolution}</p>
        </button>
      ))}
    </section>
  )
}
export function Investigation({ id, d, refresh }: { id?: string; d: Dashboard; refresh: () => void }) {
  const [e, set] = useState<Detail>()
  const [ranked, rank] = useState<Change[]>([])
  const [matches, history] = useState<Match[]>([])
  const [report, show] = useState<Report>()
  const [error, fail] = useState('')
  const [busy, run] = useState(false)
  const [resolving, resolve] = useState(false)
  const [note, write] = useState('')
  const base = 'incidents/' + encodeURIComponent(id || '')
  useEffect(() => {
    if (!id) return
    Promise.all([api<Detail>(base), api<Change[]>(base + '/rankings'), api<Match[]>(base + '/history')])
      .then(([detail, order, items]) => {
        set(detail)
        rank(order)
        history(items)
      })
      .catch((err) => fail(err.message))
  }, [base])
  async function investigate() {
    run(true)
    fail('')
    try {
      show(await api<Report>(base + '/investigate', 'POST'))
    } catch (err) {
      fail(String(err))
    } finally {
      run(false)
    }
  }
  async function transition(status: string) {
    try {
      set(await api<Detail>(base, 'PATCH', { status, resolution: note }))
      resolve(false)
      refresh()
    } catch (err) {
      fail(String(err))
    }
  }
  if (!id || !e)
    return (
      <section className="card empty">
        {error ||
          (!id
            ? 'No active incidents. Select a historical incident to investigate.'
            : 'Loading incident…')}{' '}
        <a className="link" href="#incidents">
          Browse incidents
        </a>
      </section>
    )
  const timeline = [
    ...e.changes.map((c) => ({
      at: c.at,
      title: `${c.name} · revision ${c.revision}`,
      detail: `${c.namespace} / ${c.image}${c.config ? ' · Configuration changed' : ''}`,
    })),
    { at: e.at, title: e.category, detail: e.evidence.join(' · ') },
    ...(e.resolved ? [{ at: e.resolved, title: 'Resolved', detail: e.resolution }] : []),
  ].sort((a, b) => b.at - a.at)
  return (
    <div className="stack">
      <section className="card pad">
        <div className="flex flex-wrap gap-3 items-center">
          <Severity level={e.severity} />
          <Status status={e.status} />
          <code>{e.id}</code>
          <span className="grow" />
          <label className="picker">
            <select
              aria-label="Select incident"
              value={e.id}
              onChange={(event) => openIncident(event.target.value)}
            >
              {[e, ...d.active.filter((a) => a.id !== e.id)].map((a) => (
                <option value={a.id} key={a.id}>
                  {a.resource} · {a.category}
                </option>
              ))}
            </select>
            <ChevronDown size={15} />
          </label>
        </div>
        <h3>{e.category}</h3>
        <code>
          {e.cluster} / {e.namespace} / {e.resource}
        </code>
        <div className="actions">
          <button className="primary" disabled={busy} onClick={investigate}>
            <FileSearch size={17} />
            {busy ? 'Investigating…' : report ? 'Regenerate report' : 'Generate report'}
          </button>
          {e.status === 'Open' && (
            <button className="outline" onClick={() => transition('Investigating')}>
              Start investigation
            </button>
          )}
          {!e.resolved && (
            <button className="outline" onClick={() => resolve(!resolving)}>
              {resolving ? 'Cancel' : 'Resolve'}
            </button>
          )}
        </div>
        {resolving && (
          <form
            onSubmit={(ev) => {
              ev.preventDefault()
              transition('Resolved')
            }}
          >
            <textarea
              required
              placeholder="Describe the verified resolution"
              value={note}
              maxLength={2000}
              onChange={(ev) => write(ev.target.value)}
            />
            <button className="primary" disabled={!note.trim()}>
              Save resolution
            </button>
          </form>
        )}
        {e.resolution && <p className="note">{e.resolution}</p>}
        {error && <p className="error">{error}</p>}
      </section>
      {report && (
        <section className="card pad report">
          <div className="flex items-center gap-2">
            <ClipboardCheck size={18} />
            <h2>Investigation report</h2>
            <span className="grow" />
            <small>{report.method}</small>
          </div>
          <p>{report.summary}</p>
          <h4>Probable root cause</h4>
          <p>{report.cause}</p>
          <h4>Supporting evidence</h4>
          {report.evidence.map((s, i) => (
            <p key={i}>{s}</p>
          ))}
          <h4>Recommended resolution</h4>
          <p>{report.resolution}</p>
          {report.matches.length > 0 && (
            <div className="actions">
              {report.matches.map((m) => (
                <a className="link" key={m.id} href={'#investigation/' + m.id}>
                  {m.id}
                  <ArrowRight size={13} />
                </a>
              ))}
            </div>
          )}
        </section>
      )}
      <div className="invest">
        <div className="stack">
          <section className="card pad">
            <h2>Diagnostic evidence</h2>
            <pre>{e.evidence.join('\n')}</pre>
            <small>
              {e.source} · {e.kind} · {stamp(e.at)}
            </small>
          </section>
          <section className="card">
            <div className="sectionhead">
              <h2>Root-cause candidates</h2>
              <small>XGBoost · score</small>
            </div>
            {ranked.slice(0, 8).map((c, i) => (
              <details className="candidate" key={i} open={i === 0}>
                <summary>
                  <b>{i + 1}</b>
                  <span>{c.name}</span>
                  <code>{c.score?.toFixed(3)}</code>
                  <ChevronDown size={15} />
                </summary>
                <div>
                  <p>
                    {c.namespace} · revision {c.revision} · {e.at - c.at}s before detection
                  </p>
                  <code>{c.image}</code>
                  <p>
                    {Math.round(c.availability * 100)}% available · +{c.restarts} restarts ·{' '}
                    {c.config ? 'Configuration changed' : 'No configuration delta observed'}
                  </p>
                </div>
              </details>
            ))}
            {!ranked.length && <p className="empty">No prior deployment changes</p>}
          </section>
          <HistoryList items={matches} />
        </div>
        <section className="card">
          <div className="sectionhead">
            <h2>Incident timeline</h2>
            <Activity size={17} />
          </div>
          <div className="timeline">
            {timeline.map((t, i) => (
              <details key={i} open={!i}>
                <summary>
                  <time>{stamp(t.at)}</time>
                  <span>{t.title}</span>
                </summary>
                <p>{t.detail}</p>
              </details>
            ))}
          </div>
        </section>
      </div>
    </div>
  )
}
export function Models() {
  const [m, set] = useState<Performance>()
  const [error, fail] = useState('')
  useEffect(() => {
    api<Performance>('model')
      .then(set)
      .catch((err) => fail(err.message))
  }, [])
  if (!m) return <p>{error || 'Loading evaluation…'}</p>
  const data = ['Top-1', 'Top-3', 'MRR', 'NDCG@5'].map((metric, i) => {
    const key = ['top1', 'top3', 'mrr', 'ndcg5'][i]
    return { metric, XGBoost: m.xgboost[key], Recency: m.recency[key], Rule: m.rule[key] }
  })
  const position = Array.from({ length: 8 }, (_, i) => ({
    metric: `#${i + 1}`,
    XGBoost: m.positions.xgboost.filter((n) => n === i + 1).length,
    Recency: m.positions.recency.filter((n) => n === i + 1).length,
    Rule: m.positions.rule.filter((n) => n === i + 1).length,
  }))
  const fmt = (v: number, i: number) => (i < 2 ? `${(v * 100).toFixed(1)}%` : v.toFixed(4))
  return (
    <div className="stack">
      <section className="card pad">
        <div className="flex flex-wrap items-center gap-3">
          <h2>XGBoost learning to rank</h2>
          <code className="namespace">{m.version}</code>
        </div>
        <p className="note">
          {m.data} · {m.train} training incidents · {m.test} held out · seed {m.seed}
        </p>
        <div className="model-key">
          <span>XGBoost</span>
          <span>Recency baseline</span>
          <span>Owner rule</span>
        </div>
      </section>
      <div className="split">
        {['Ranking performance', 'True cause by predicted rank'].map((title, i) => (
          <section key={title} className="card">
            <div className="sectionhead">
              <h2>{title}</h2>
            </div>
            <div className="bars">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={i ? position : data} barCategoryGap="24%">
                  <CartesianGrid vertical={false} strokeDasharray="4 4" />
                  <XAxis dataKey="metric" axisLine={false} tickLine={false} />
                  <YAxis width={34} axisLine={false} tickLine={false} />
                  <Tooltip cursor={{ fill: '#f1f3ef' }} />
                  <Bar dataKey="XGBoost" fill="#237e77" radius={[3, 3, 0, 0]} />
                  <Bar dataKey="Recency" fill="#da8a4c" radius={[3, 3, 0, 0]} />
                  <Bar dataKey="Rule" fill="#527999" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
        ))}
      </div>
      <section className="card">
        <div className="sectionhead">
          <h2>Evaluation results</h2>
        </div>
        <div className="scroll">
          <table className="eval">
            <thead>
              <tr>
                <th>Metric</th>
                <th>XGBoost</th>
                <th>Recency</th>
                <th>Rule</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r, i) => (
                <tr key={i}>
                  <td>{r.metric}</td>
                  <td>{fmt(r.XGBoost, i)}</td>
                  <td>{fmt(r.Recency, i)}</td>
                  <td>{fmt(r.Rule, i)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
export function Health({ d }: { d: Dashboard }) {
  const [checks, set] = useState<Record<string, string>>({})
  const [busy, start] = useState(false)
  const [error, fail] = useState('')
  function probe() {
    start(true)
    fail('')
    api<Record<string, string>>('health')
      .then(set)
      .catch((err) => fail(err.message))
      .finally(() => start(false))
  }
  useEffect(probe, [d.now])
  return (
    <div className="stack">
      <section className="card">
        <div className="sectionhead">
          <h2>Service checks</h2>
          <button className="link" disabled={busy} onClick={probe}>
            <RefreshCw className={busy ? 'animate-spin' : ''} size={15} />
            Check now
          </button>
        </div>
        <p className="healthnote">
          {d.replay
            ? 'Lightweight mode · SQLite persistence and synthetic replay'
            : 'Full integration · ' + d.cluster}
          {d.snapshot.at &&
            ` · ${d.snapshot.healthy}/${d.snapshot.total} deployments available · ${stamp(d.snapshot.at)}`}
        </p>
        {error && <p className="error">{error}</p>}
        {Object.entries(checks)
          .sort((a, b) => b[1].localeCompare(a[1]))
          .map(([key, state]) => (
            <div className="service" key={key}>
              {['Redis', 'PostgreSQL', 'SQLite'].includes(key) ? (
                <Database size={17} />
              ) : key === 'Kubernetes' ? (
                <Box size={17} />
              ) : (
                <Server size={17} />
              )}
              <strong>{key}</strong>
              <span className="grow" />
              <Status status={state} />
            </div>
          ))}
      </section>
    </div>
  )
}
