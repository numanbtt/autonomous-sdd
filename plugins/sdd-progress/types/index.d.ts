/** One task of a batch, as the pane draws it (from the status.json that `sdd batch run` writes). */
export type GroupView = {
  name: string
  tickets: string[]
  state: string
  step: string
  steps: Record<string, string>
  stepSince?: string
  message?: string
  activity?: string
  decisions: number
  blocking: number
  resume?: string
  pr?: string
  detail?: string
  started?: string
  ended?: string
}

/** The newest batch under .sdd/batches/, or null when there is none. */
export type BatchView = {
  id: string
  started?: string
  ended?: string
  parallel?: number
  groups: GroupView[]
  readAt: number
} | null

declare module 'claude-code' {
  interface PluginState {
    'sdd-progress': { batch: Shaped<BatchView> }
  }
}
