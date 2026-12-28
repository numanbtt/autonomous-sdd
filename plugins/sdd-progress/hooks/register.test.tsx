import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

const PANE = {
  plugin: 'sdd-progress',
  component: 'Pane',
  requestId: 'sdd-batch',
  props: {
    title: 'Batch progress',
    isFocused: false,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 30 },
    view: {},
  },
} as const

const STATUS = {
  batch: 'b20300131-1430',
  started: '2030-01-31T01:16:45',
  parallel: 3,
  groups: {
    'mask-card-number': {
      tickets: ['#7'],
      state: 'done',
      started: '2030-01-31T01:16:45',
      ended: '2030-01-31T01:26:40',
      detail: 'https://github.com/acme/shop/pull/36 (draft)',
      progress: {
        step: 'complete',
        steps: { spec: 'skipped', design: 'skipped', tests: 'done', develop: 'done', review: 'done', finish: 'done' },
        decisions: 2,
        blocking: 1,
        pr: 'https://github.com/acme/shop/pull/36',
      },
    },
    'export-orders': {
      tickets: ['#9'],
      state: 'running',
      started: '2030-01-31T01:16:45',
      progress: {
        step: 'develop',
        step_since: '2030-01-31T01:30:00',
        steps: { spec: 'done', design: 'done', tests: 'done', develop: 'todo', review: 'todo', finish: 'todo' },
        message: 'Now T2: the export endpoint.',
        activity: 'Agent: SDD develop step',
        decisions: 13,
        blocking: 1,
      },
    },
  },
}

const statuses: (string | undefined)[] = []

function engine(on: On, status: unknown) {
  on('command.register', () => ({ value: { command: 'batch-status' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.status', (_, e) => {
    statuses.push((e as { text?: string }).text)
    return { value: undefined }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.root', () => ({ value: 'D:/repo/.claude/worktrees/some-task' }))
  on('fs.exists', () => ({ value: true }))
  on('fs.list', () => ({ value: [{ name: 'b20300131-1430', kind: 'dir', size: 0, mtimeMs: 0, isLink: false }] }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 10, mtimeMs: 5, isLink: false } }))
  on('fs.read', () => ({ value: JSON.stringify(status) }))
  on('clock.now', () => ({ value: Date.parse('2030-01-31T01:42:00') }))
  on('clock.every', () => ({ value: undefined }))
}

test('the pane shows each group with its step, message, decisions and PR', async ($, on) => {
  engine(on, STATUS)
  await $.session.start({ cwd: 'D:/repo', surface: 'desktop', isInteractive: true })

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Text', text: /^Batch b20300131-1430$/ }))?.text).toBe('Batch b20300131-1430')
    expect((await ui.find({ type: 'Text', text: /^RUNNING/ }))?.text).toBe('RUNNING · develop 12m')
    expect((await ui.find({ type: 'Text', text: /export endpoint/ }))?.text).toBe('“Now T2: the export endpoint.”')
    expect((await ui.find({ type: 'Text', text: /develop ●/ }))?.text).toBe('spec ✓  design ✓  tests ✓  develop ●  review ○  finish ○')
    expect((await ui.find({ type: 'Text', text: /design –/ }))?.text).toBe('spec –  design –  tests ✓  develop ✓  review ✓  finish ✓')
    expect((await ui.find({ type: 'Text', text: /^DONE/ }))?.text).toBe('DONE · 10m total')
    await ui.unmount()
  }
  expect(statuses.at(-1)).toBe('batch b20300131-1430: 1 done · 1 running (develop)')
})

test('a finished batch clears the status line', async ($, on) => {
  engine(on, { ...STATUS, ended: '2030-01-31T02:00:13' })
  await $.session.start({ cwd: 'D:/repo', surface: 'desktop', isInteractive: true })
  expect(statuses.at(-1)).toBe(undefined)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect((await ui.find({ type: 'Text', text: /finished/ }))?.text).toMatch(/^finished 02:00 · started 01:16 · 2 tasks, 3 at a time$/)
  await ui.unmount()
})

test('no batch folder shows a hint', async ($, on) => {
  on('session.root', () => ({ value: 'D:/repo' }))
  on('fs.exists', () => ({ value: false }))
  on('command.register', () => ({ value: { command: 'batch-status' } }))
  on('clock.every', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: 'D:/repo', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect((await ui.find({ type: 'Text' }))?.text).toMatch(/No batch has run/)
  await ui.unmount()
})

test('a task that stopped says how to take it over', async ($, on) => {
  engine(on, {
    ...STATUS,
    ended: '2030-01-31T02:00:13',
    groups: {
      stuck: { tickets: ['#3'], state: 'blocked', detail: 'money: which rate applies?', resume: 'cd "/x" && claude --resume 1', started: '2030-01-31T01:16:45', ended: '2030-01-31T01:20:45', progress: { steps: { tests: 'todo' } } },
    },
  })
  await $.session.start({ cwd: 'D:/repo', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect((await ui.find({ type: 'Text', text: /which rate/ }))?.text).toBe('money: which rate applies?')
  expect((await ui.find({ type: 'Text', text: /^take over/ }))?.text).toBe('take over: cd "/x" && claude --resume 1')
  await ui.unmount()
})
