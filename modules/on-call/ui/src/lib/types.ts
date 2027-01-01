// What web.py sends. Every string in here is untrusted text: React escapes it, so never use dangerouslySetInnerHTML.
export type Tone = 'fg' | 'muted' | 'warn' | 'bad' | 'ok' | 'blue' | 'purple'
export type Priority = 'P1' | 'P2' | 'P3'
export type Verdict = 'real' | 'unsure' | 'known' | 'noise' | 'recovered' | 'taken over'
export type AlertState = 'queued' | 'investigating' | 'releasing' | 'released' | 'taken' | 'closed' | 'done'
export type DraftKind = 'internal_thread' | 'customer_message' | 'close_alert' | 'mute' | 'jira' | 'knowledge' | 'command' | 'shift_summary' | 'handover'
export type DraftStatus = 'waiting' | 'posting' | 'posted' | 'saving' | 'saved' | 'failed' | 'done' | 'dismissed'

/** An alert is one line here, also when both tools have it: one copy for each. `waits`: what that tool did not confirm yet. */
export interface Copy { source: string; name: string; id: string; tiny: string; link: string | null; waits: string | null }
export interface Source { id: string; name: string; on: boolean; duty: boolean; primary: boolean | null; waits: number; problem: string | null }

export interface AlertRow {
  id: string; tiny: string; priority: Priority; customer: string; title: string; resource: string | null
  created: number; acked: number | null; started: number | null; finished: number | null
  state: AlertState; lead: string | null; verdict: Verdict | null; severity: string | null; confidence: string | null; summary: string | null; recommendation: string | null
  paged: number | null; page_reason: string | null; answered: number | null; released: number | null; settled: number | null; page_failed: number | null; feedback: string | null; cost: number | null; follow: number | null; tab: string | null; refs?: Copy[]
}
export interface AlertFull extends AlertRow { seen: number | null; cause: string | null; impact: string | null; evidence: string | null; feedback_note: string | null; outbox: Draft[] }
export interface Draft { n: number; alert: string | null; ts: number; kind: DraftKind; text: string; status: DraftStatus; detail: string | null; links: string | null; changes: number; goes?: string | null; tiny?: string | null; customer?: string | null }
export type TimelineRow = Pick<AlertRow, 'id' | 'tiny' | 'priority' | 'customer' | 'title' | 'created' | 'verdict' | 'state' | 'paged' | 'lead'>
export interface LogEntry { n: number; ts: number; kind: string; text: string }
export interface Session { id: string; name: string; folder: string; ts: number; alert: string | null; state: 'queued' | 'works' | 'asks' | 'waits' | 'done' | 'ended' | 'unknown'; link: string | null; last: string | null; customer?: string | null; task?: boolean; linked?: boolean }
export interface SettingField { key: string; label: string; kind: 'text' | 'number' | 'choice' | 'lines' | 'map'; help: string; value: string; low?: number; high?: number; step?: number; decimals?: number; plain?: boolean; unit?: string; beside?: string; both?: string; options?: [string, string][] }
export interface SettingGroup { id: string; title: string; customer?: boolean; fields: SettingField[]; used?: [string, string] | null }
export interface Settings { rev: string; remote: boolean; moved?: boolean; groups: SettingGroup[]; blank: SettingField[]; used?: [string, string] }
export interface VpnProfile { name: string; customer: string; status: string; takes: string[]; drops: string[] }
export interface Vpn { available: boolean; error?: string; profiles: VpnProfile[]; busy?: string | null; result?: { id: string; status: string; detail: string } | null }
export interface Sso { available: boolean; why: string | null; session: string; auto: boolean; until: number | null; renewed: number | null; busy: boolean; window: boolean; signed_out: boolean; problem: string | null }
export interface Remote { problem?: string | null; folders: string[]; agents: Session[]; phones: { id: string; name: string; on: boolean }[]; screen: { installed: boolean; on: boolean | null; url: string | null } }
export interface Usage { utilization?: number }

export interface AgentState {
  now: number; enabled: { on: boolean; until?: number | null; force?: boolean }; on_duty: boolean; ready: boolean; primary: boolean | null; health: Record<string, string>
  hold_vpn: boolean; slack_post: 'off' | 'dm_only' | 'on'; usage: { five_hour?: Usage; seven_day?: Usage } | null; exposed: string | null; phone_access?: boolean
  active: AlertRow[]; outbox: Draft[]; activity: Record<string, { kind: string; ts: number; text: string }>; heartbeat: number | null; duty_since: number | null
  limits: { deadline_minutes?: Record<Priority, number>; hard_limit_minutes?: number; max_parallel?: number }; customers: string[]; timeline: TimelineRow[]; sources?: Source[]; who?: string; usual?: string
  follows?: AlertRow[]
  shift?: { from: number; to: number } | null; gap?: { from: number; to: number } | null
  grouped?: Joined[]; repeats?: Repeat[]; mutes?: Mute[]; opinions?: Opinion[]; parts?: Partial<Parts>
}
/** What this computer and these settings offer. What is false does not exist on the page. */
export interface Parts { vpn: boolean; aws: boolean; phone: boolean; screen: boolean; agents: boolean; restart: boolean; slack: boolean }
export type Joined = AlertRow & { held_by: string; with: { id: string; tiny: string; answered: number | null } | null; pages_by: number | null }
export interface Repeat { key: string; customer: string; n: number; first: number; last: number; cost: number; tinies: string[]; priority: Priority; alert: string; title: string; can_mute: boolean; mute_hours: number; rest_days: number }
export interface Mute { key: string; customer: string; title: string; alert: string; at: number; until: number; n: number }
export type Opinion = Pick<AlertRow, 'id' | 'tiny' | 'priority' | 'customer' | 'title' | 'created' | 'state' | 'verdict' | 'summary' | 'paged'>
