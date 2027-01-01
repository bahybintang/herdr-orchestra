import { words } from './alerts'
import type { Draft } from './types'

/** What a draft asks. `sure`: what the second click does, only where the agent then acts itself. The words are those of the Herdr app. */
export interface Words { ask: string; hint: string; yes: string; sure?: string; no: string; didYes: string; didNo: string }
const ASK: Record<string, (d: Draft) => Words> = {
  customer_message: d => d.goes ? { ask: 'Send this to the customer?', hint: `The customer reads it in ${d.goes}, in your name.`, yes: `Send to ${d.goes}`, sure: `Click again to send it to ${d.goes}`, no: 'Do not send', didYes: `Sending it to ${d.goes}.`, didNo: 'Not sent.' }
    : { ask: 'Send this to the customer?', hint: 'This customer has no Slack channel in the settings. Copy it and send it yourself.', yes: 'I sent it', no: 'Do not send', didYes: 'Marked as sent by you.', didNo: 'Removed from the list.' },
  internal_thread: () => ({ ask: 'Post this in the alert thread?', hint: 'It goes to the internal Slack thread, in your name.', yes: 'Post to Slack', sure: 'Click again to post it', no: 'Do not post', didYes: 'Posting it.', didNo: 'Not posted.' }),
  shift_summary: () => ({ ask: 'Send yourself this shift summary?', hint: 'It goes to your own Slack DM.', yes: 'Send to my DM', sure: 'Click again to send it', no: 'Do not send', didYes: 'Sending it.', didNo: 'Not sent.' }),
  close_alert: () => ({ ask: 'Close this alert?', hint: 'It is closed at once, in every tool that has it.', yes: 'Close alert', sure: 'Click again to close it', no: 'Keep it open', didYes: 'Closing it.', didNo: 'It stays open.' }),
  mute: d => ({ ask: 'Mute this alert?', hint: 'Your phone stays silent for this alert until the mute ends. It stays open.', yes: `Mute for ${d.goes ?? '24 h'}`, sure: 'Click again to mute it', no: 'Do not mute', didYes: 'Muting it.', didNo: 'Not muted.' }),
  jira: d => d.goes ? { ask: 'Create this Jira ticket?', hint: 'The first line is the title.', yes: `Create ${d.goes} ticket`, sure: `Click again to create it in ${d.goes}`, no: 'No ticket', didYes: 'Creating the ticket.', didNo: 'No ticket created.' }
    : { ask: 'Create this Jira ticket?', hint: 'The agent cannot create tickets on this computer. Copy it into Jira.', yes: 'I created it', no: 'No ticket', didYes: 'Marked as created by you.', didNo: 'Removed from the list.' },
  knowledge: () => ({ ask: 'Add this to the team knowledge?', hint: 'It is saved to that page and shared with the team.', yes: 'Add to knowledge', sure: 'Click again to share it with the team', no: 'Do not add', didYes: 'Adding it to the team knowledge.', didNo: 'Not added.' }),
  handover: () => ({ ask: 'Hand over your shift?', hint: 'Copy it, change what you like and post it where your team hands over. The agent does not send it.', yes: 'I posted it', no: 'Not needed', didYes: 'Marked as posted.', didNo: 'Removed from the list.' }),
  command: d => ({ ask: d.changes ? 'A change for you to run' : 'A check for you to run', hint: 'The agent never runs this. Copy it, run it in your terminal, then say so here.', yes: 'I ran it', no: 'Not needed', didYes: 'Marked as run.', didNo: 'Removed from the list.' }),
}
export const wordsFor = (d: Draft): Words => ASK[d.kind]?.(d) ?? { ask: words(d.kind), hint: '', yes: 'Done', no: 'Not needed', didYes: 'Marked as done.', didNo: 'Removed from the list.' }

/** A yes that is a call of its own. Every other answer goes to /api/outbox. */
const OWN: Partial<Record<string, string>> = { close_alert: '/api/close', mute: '/api/mute', jira: '/api/jira', customer_message: '/api/slack', knowledge: '/api/knowledge', internal_thread: '/api/slack', shift_summary: '/api/slack' }
export const ownOf = (d: Draft) => (d.kind === 'jira' || d.kind === 'customer_message') && !d.goes ? undefined : OWN[d.kind]

const STATUS: Record<string, string> = { done: 'Done', dismissed: 'You said no', posting: 'Posting', posted: 'Posted', saving: 'Adding to the knowledge', saved: 'Added to the knowledge', failed: 'Did not work' }
export const statusOf = (d: Draft) => d.kind === 'jira' && d.status === 'saving' ? 'Creating the ticket' : d.kind === 'jira' && d.status === 'done' && d.detail ? `Created ${d.detail}` : STATUS[d.status] ?? words(d.status)
export const DID: Partial<Record<string, string>> = { knowledge: 'Added to the team knowledge.', close_alert: 'Closed.', mute: 'Muted.', jira: 'The Jira ticket is created.', customer_message: 'Sent to the customer.' }
/** These are over when the call returns, so there is no later news to wait for. */
export const AT_ONCE = ['close_alert', 'mute']
export const problem = (why: string | null | undefined) => !why ? 'The agent gave no reason.' : /session has expired/i.test(why) ? 'The Slack sign-in on the laptop has ended. Sign in there again, then try again.' : why
/** One line for the list: the question and how the text begins. */
export const lineOf = (d: Draft) => `${wordsFor(d).ask.replace(/([^?])$/, '$1:')} ${flat(['command', 'jira'].includes(d.kind) ? d.text.replace(/^# Why: /, '').split('\n')[0] : splitPage(d)[1])}`
export const flat = (s: string) => s.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/^\s*(#+|>|-)\s+/gm, '').replace(/[*`]+/g, '').replace(/\s+/g, ' ').trim()
/** A knowledge draft names its page in front of the text. */
export const splitPage = (d: Draft): [string | null, string] => { const m = d.kind === 'knowledge' ? d.text.match(/^([\w./-]+):\s+([\s\S]+)$/) : null; return m ? [m[1], m[2]] : [null, d.text] }
