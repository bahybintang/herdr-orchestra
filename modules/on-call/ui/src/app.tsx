import { useEffect } from 'react'
import { AlertPage, DraftPage } from './item/alert'
import { RepeatPage } from './item/repeat'
import { AgentProvider, useAgent } from './lib/agent'
import { cx } from './lib/cx'
import { moodOf, newsOf } from './lib/mood'
import { linksOf, partsOf } from './lib/parts'
import { useMain, useNarrow, useRoute, type Route } from './lib/route'
import { List } from './list/list'
import { AgentsPage } from './pages/agents'
import { ConnectionsPage } from './pages/connections'
import { DayPage, useAway } from './pages/day'
import { Boundary } from './parts/boundary'
import { Toaster } from './parts/toaster'
import { SettingsWindow } from './settings/settings'

/** One way in and out for everything: it stands in the main area, beside the list or, on a phone, over it. */
function Main({ at, away }: { at: Route; away: ReturnType<typeof useAway> }) {
  const { state } = useAgent()
  if (at.page === 'alert') return <AlertPage key={at.id} id={at.id} />
  if (at.page === 'draft') return <DraftPage key={at.id} n={Number(at.id)} />
  if (at.page === 'repeat') return <RepeatPage key={at.id} id={at.id} />
  if (at.page === 'connections' && (!state || linksOf(state).length)) return <ConnectionsPage id={at.id} />
  if (at.page === 'agents' && partsOf(state).agents) return <AgentsPage />
  return <DayPage away={away} close={at.page !== 'home'} />
}

function Shell() {
  const { state, error, lastContact } = useAgent(), at = useMain(), window_ = useRoute().page === 'settings', narrow = useNarrow(), away = useAway(state), n = newsOf(state, moodOf(state, error, lastContact)), covered = narrow && at.page !== 'home'
  useEffect(() => { document.title = state || error ? `${n.title} · On-call` : 'On-call' }, [n.title, state, error])
  return <>
    <p role={n.loud ? 'alert' : 'status'} className="sr-only">{n.news}</p>
    <div inert={window_} className="flex h-dvh">
      <div inert={covered} className={cx('h-full w-full lg:w-[360px] lg:shrink-0 lg:border-r', covered && 'invisible')}><Boundary name="The list"><List /></Boundary></div>
      {(!narrow || at.page !== 'home') && <main className="cover-in flex min-w-0 flex-1 flex-col bg-bg max-lg:fixed max-lg:inset-0 max-lg:z-20"><Boundary key={at.hash} name="This page"><Main at={at} away={away} /></Boundary></main>}
    </div>
    {window_ && <Boundary name="Settings"><SettingsWindow /></Boundary>}
  </>
}
export const App = () => <AgentProvider><Boundary name="The page"><Shell /></Boundary><Toaster /></AgentProvider>
