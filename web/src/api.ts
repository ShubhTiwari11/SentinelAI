export type Incident = {
  id: string
  at: number
  status: string
  resource: string
  namespace: string
  category: string
  severity: string
  resolved: number | null
  kind: string
  cluster: string
  source: string
}
export type Change = {
  name: string
  at: number
  namespace: string
  revision: string
  image: string
  config: boolean
  availability: number
  restarts: number
  score?: number
}
export type Point = {
  time: number
  detected: number
  resolved: number
  active: number
  critical: number
  duration: number
}
export type Dashboard = {
  cluster: string
  clusters: string[]
  replay: boolean
  now: number
  active: Incident[]
  resolved: number
  series: Point[]
  duration: number
  health: string
  changes: Change[]
  anomalies: Change[]
  activity: (Incident & { when: number; action: string })[]
  snapshot: { at?: number; healthy?: number; total?: number }
}
export type Detail = Incident & { evidence: string[]; changes: Change[]; resolution: string }
export type Match = Pick<Incident, 'id' | 'category' | 'resource' | 'at'> & {
  similarity: number
  resolution: string
}
export type Report = {
  method: string
  summary: string
  cause: string
  resolution: string
  evidence: string[]
  matches: Match[]
}
export type Performance = {
  version: string
  train: number
  test: number
  seed: number
  data: string
  xgboost: Record<string, number>
  recency: Record<string, number>
  rule: Record<string, number>
  positions: { xgboost: number[]; recency: number[]; rule: number[] }
}
export async function api<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch('/api/' + url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok)
    throw new Error((await res.json().catch(() => null))?.detail || `Request failed (${res.status})`)
  return res.json()
}
export const ago = (at: number, now = Date.now() / 1000) => {
  const mins = Math.floor((now - at) / 60)
  return mins < 1
    ? 'Just now'
    : mins < 60
      ? `${mins}m ago`
      : mins < 1440
        ? `${Math.floor(mins / 60)}h ${mins % 60}m ago`
        : `${Math.floor(mins / 1440)}d ago`
}
export const stamp = (at: number) =>
  new Date(at * 1000).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
export const levels = ['Critical', 'High', 'Medium', 'Low']
export const palette = ['#c65041', '#e68139', '#e4b647', '#488d91']
export const openIncident = (id: string) => {
  location.hash = `investigation/${id}`
}
