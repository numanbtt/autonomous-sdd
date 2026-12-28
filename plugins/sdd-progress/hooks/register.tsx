import { atom, read, update } from 'claude-code'
import type { EngineInterface as Engine, Register, Timer } from 'claude-code'

import type { BatchView, GroupView } from '../types'

// Live view of /sdd:autopilot batches. It only reads the newest .sdd/batches/<id>/status.json,
// which `sdd batch run` rewrites every few seconds with each task's step, latest message,
// decisions and pull request.

const PANE = 'sdd-batch'
const TITLE = 'Batch progress'
const POLL_MS = 4000
const STEPS = ['spec', 'design', 'tests', 'develop', 'review', 'finish']

// Change the tag when BatchView's fields change: it declines what an earlier
// version stored, which outlives a reload.
const batch = atom({ plugin: 'sdd-progress', key: 'batch' } as const, null as BatchView, {
  shape: 'batch-1',
})

/** A session inside a task's worktree still reads the batches of the main checkout. */
function mainRoot(root: string): string {
  const norm = root.replace(/\\/g, '/')
  const i = norm.search(/\/\.claude\/worktrees\//)
  return i >= 0 ? norm.slice(0, i) : norm
}

type RawGroup = {
  tickets?: string[]
  state?: string
  detail?: string
  started?: string | null
  ended?: string | null
  resume?: string
  progress?: {
    step?: string
    steps?: Record<string, string>
    step_since?: string
    message?: string
    activity?: string
    decisions?: number
    blocking?: number
    pr?: string | null
  }
}

async function load($: Engine): Promise<BatchView> {
  const dir = `${mainRoot(await $.session.root())}/.sdd/batches`
  if (!(await $.fs.exists(dir))) return null
  let newest: string | undefined
  let newestAt = -1
  for (const entry of await $.fs.list(dir)) {
    if (entry.kind !== 'dir') continue
    const stat = await $.fs.stat(`${dir}/${entry.name}/status.json`).catch(() => undefined)
    if (stat && stat.mtimeMs > newestAt) {
      newest = entry.name
      newestAt = stat.mtimeMs
    }
  }
  if (newest === undefined) return null
  let raw: { batch?: string; started?: string; ended?: string; parallel?: number; groups?: Record<string, RawGroup> }
  try {
    raw = JSON.parse(await $.fs.read(`${dir}/${newest}/status.json`))
  } catch {
    return null // caught mid-write or unreadable: keep the last good view
  }
  const groups: GroupView[] = Object.entries(raw.groups ?? {}).map(([name, g]) => {
    const p = g.progress ?? {}
    return {
      name,
      tickets: g.tickets ?? [],
      state: g.state ?? 'queued',
      step: p.step ?? '',
      steps: p.steps ?? {},
      stepSince: p.step_since,
      message: p.message,
      activity: p.activity,
      decisions: p.decisions ?? 0,
      blocking: p.blocking ?? 0,
      pr: p.pr ?? undefined,
      detail: g.detail,
      resume: g.resume,
      started: g.started ?? undefined,
      ended: g.ended ?? undefined,
    }
  })
  return {
    id: raw.batch ?? newest,
    started: raw.started,
    ended: raw.ended,
    parallel: raw.parallel,
    groups,
    readAt: await $.clock.now(),
  }
}

function minutesSince(iso: string | undefined, now: number): string {
  if (!iso) return ''
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return ''
  const m = Math.max(0, Math.round((now - t) / 60000))
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h${String(m % 60).padStart(2, '0')}`
}

/** Status line: "batch b20300131-1430: 1 done · 1 running (review)". */
function summary(b: NonNullable<BatchView>): string {
  const counts: Record<string, number> = {}
  for (const g of b.groups) counts[g.state] = (counts[g.state] ?? 0) + 1
  const running = b.groups.filter(g => g.state === 'running').map(g => g.step)
  const head = Object.entries(counts)
    .map(([s, n]) => `${n} ${s}`)
    .join(' · ')
  return `batch ${b.id}: ${head}${running.length ? ` (${running.join(', ')})` : ''}`
}

const STATE_COLOR: Record<string, string> = {
  done: 'success',
  running: 'claude',
  queued: 'subtle',
  blocked: 'warning',
  failed: 'error',
}

const STEP_MARK: Record<string, string> = { done: '✓', skipped: '–', todo: '○' }

let timer: Timer | undefined
let lastKey = ''
let openedFor = ''

async function refresh($: Engine): Promise<void> {
  const fresh = await load($)
  if (fresh === null) return
  const key = JSON.stringify({ ...fresh, readAt: 0 })
  if (key !== lastKey) {
    lastKey = key
    await update($, batch, () => fresh)
  }
  const live = !fresh.ended
  $.ui.status(live ? summary(fresh) : undefined)
  // Open the pane by itself once per batch, when a batch is seen running.
  if (live && openedFor !== fresh.id) {
    openedFor = fresh.id
    void $.ui.open({ id: PANE, title: TITLE })
  }
}

async function tick($: Engine): Promise<void> {
  await refresh($).catch(() => undefined)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'batch-status',
      description: 'Show the progress of the latest SDD batch in a pane',
    })
    timer?.cancel()
    await tick($)
    timer = $.clock.every(POLL_MS, () => {
      void tick($)
    })
    return next(e)
  })

  on('command.run', { command: 'batch-status' }, async $ => {
    await tick($)
    const b = await read($, batch)
    await $.ui.open({ id: PANE, title: TITLE })
    return { text: b ? `Batch progress pane opened (${b.id}).` : 'No batch has run in this repository yet.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Link } = $.ui.resolve(e)
    const b = await read($, batch)
    if (!b) {
      return (
        <Box flexDirection="column">
          <Text dimColor>No batch has run in this repository yet. Start one with /sdd:autopilot and several tickets.</Text>
        </Box>
      )
    }
    const now = await $.clock.now()
    return (
      <Box flexDirection="column">
        <Text bold>
          {`Batch ${b.id}`}
        </Text>
        <Text dimColor>
          {`${b.ended ? `finished ${b.ended.slice(11, 16)}` : 'running'} · started ${(b.started ?? '').slice(11, 16)} · ${b.groups.length} task${b.groups.length === 1 ? '' : 's'}, ${b.parallel ?? '?'} at a time`}
        </Text>
        {b.groups.map(g => (
          <Box flexDirection="column" marginTop={1}>
            <Text>
              <Text bold>{g.name}</Text>
              <Text dimColor>{`  ${g.tickets.join(' ')}`}</Text>
            </Text>
            <Text color={STATE_COLOR[g.state] ?? 'text'}>
              {g.state.toUpperCase()}
              {g.state === 'running' && g.step
                ? ` · ${g.step} ${minutesSince(g.stepSince, now)}`
                : g.state === 'done' || g.state === 'failed' || g.state === 'blocked'
                  ? ` · ${minutesSince(g.started, Date.parse(g.ended ?? '') || now)} total`
                  : ''}
            </Text>
            <Text dimColor>
              {STEPS.filter(s => s in g.steps)
                .map(s =>
                  `${s} ${g.state === 'running' && s === g.step ? '●' : (STEP_MARK[g.steps[s] ?? 'todo'] ?? '○')}`,
                )
                .join('  ')}
            </Text>
            {g.state === 'running' && g.message ? <Text>{`“${g.message}”`}</Text> : null}
            {g.state === 'running' && g.activity ? <Text dimColor>{g.activity}</Text> : null}
            {g.state !== 'running' && g.detail && !g.pr ? <Text dimColor>{g.detail}</Text> : null}
            {(g.state === 'blocked' || g.state === 'failed') && g.resume ? <Text dimColor>{`take over: ${g.resume}`}</Text> : null}
            <Text dimColor>
              {`${g.decisions} decision${g.decisions === 1 ? '' : 's'}`}
              {g.blocking ? <Text color="warning">{`, ${g.blocking} blocking`}</Text> : null}
            </Text>
            {g.pr ? <Link href={g.pr} label={`PR ${g.pr.split('/').pop()}`} /> : null}
          </Box>
        ))}
      </Box>
    )
  })
}
