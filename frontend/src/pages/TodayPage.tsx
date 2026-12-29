import { useEffect, useRef, useState } from 'react'
import {
  decideAlternative,
  decideProposal,
  fetchToday,
  saveFeedback,
  saveFit,
  saveNote,
  saveReaction,
  type FeedbackRating,
  type NoteOutcome,
  type ProposalChoice,
  type Reaction,
  type TextSource,
  type Today,
  type TodayContent,
} from '../api/today'
import LastRun from '../components/LastRun'
import NewBestLink from '../components/NewBestLink'
import ProposalCard from '../components/ProposalCard'
import RecommendationFeedback from '../components/RecommendationFeedback'
import SessionCard from '../components/SessionCard'
import WeekStrip from '../components/WeekStrip'
import { formatDistance, formatLongDay } from '../format'
import { nextPlan, nextToday } from '../preload'
import { currentSection, hrefFor, takePlanning } from '../routing'
import Skeleton from '../components/Skeleton'
import TrackMark from '../components/TrackMark'

type LoadState = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; today: Today }

type ContentProps = {
  content: TodayContent
  onDecide: (choice: ProposalChoice | null) => Promise<void>
  onReact: (reaction: Reaction | null) => Promise<void>
  onFit: (since: string) => Promise<void>
  onNote: (text: string | null) => Promise<NoteOutcome>
  onDecideAlternative: (accept: boolean) => Promise<void>
  onRate: (rating: FeedbackRating, comment: string | null, source: TextSource) => Promise<void>
}

function Content(props: ContentProps) {
  const { content, onDecide, onReact, onFit, onNote, onDecideAlternative, onRate } = props
  const { recommendation, proposal, week, last_run: lastRun, activities } = content
  const runs = week.flatMap((entry) => entry.runs)
  const distance = runs.reduce((sum, run) => sum + run.distance_m, 0)
  const lastActivity = activities.find((activity) => activity.id === lastRun.id)
  const lastParts = lastRun.part_ids.flatMap(
    (id) => activities.find((activity) => activity.id === id) ?? [],
  )
  const dayLabel = content.day === content.today ? 'Heute' : 'Morgen'
  // Der kurze Lauf statt der Pause ist nur eine Möglichkeit, er steht in der Empfehlung (US-30).
  const isShortRun = proposal?.kind === 'short'
  // Welche Begründung zu dieser Empfehlung zu sehen war, für das Feedback.
  const [seen, setSeen] = useState<{ key: string; source: 'ai' | 'rules' } | null>(null)
  const key = content.recommendation_key
  const textSource: TextSource = seen?.key === key ? seen.source : null

  // Zurück von der Planung geht es bei der Woche weiter.
  const planLink = useRef<HTMLAnchorElement>(null)
  useEffect(() => {
    if (!takePlanning()) return
    planLink.current?.scrollIntoView({ block: 'center' })
    planLink.current?.focus({ preventScroll: true })
  }, [])

  return (
    <>
      <p className="today-date">{formatLongDay(content.today)}</p>
      <h1 className="headline">{content.headline}</h1>

      {proposal && !isShortRun && (
        <ProposalCard
          key={`proposal-${content.day}`}
          proposal={proposal}
          day={dayLabel.toLowerCase()}
          onDecide={onDecide}
        />
      )}

      <SessionCard
        recommendation={recommendation}
        usedRuns={content.used_runs}
        activities={activities}
        dayLabel={dayLabel}
        reaction={content.reaction}
        canShorten={content.can_shorten}
        onReact={onReact}
        pause={content.pause}
        today={content.today}
        day={content.day}
        onFit={onFit}
        shortRun={isShortRun ? proposal.choice === 'accept' : null}
        onShortRun={(chosen) => onDecide(chosen ? 'accept' : null)}
        note={content.note}
        onNote={onNote}
        onDecideAlternative={onDecideAlternative}
        onTextShown={(source) => setSeen({ key, source })}
      />

      <RecommendationFeedback
        key={`feedback-${content.day}`}
        feedback={content.feedback}
        onSend={(rating, comment) => onRate(rating, comment, textSource)}
      />

      <section className="today-section" aria-labelledby="week-heading">
        <div className="section-header">
          <h2 id="week-heading">Diese Woche</h2>
          {runs.length > 0 && (
            <p>
              <strong>{formatDistance(distance)}</strong> in {runs.length}{' '}
              {runs.length === 1 ? 'Lauf' : 'Läufen'}
            </p>
          )}
        </div>
        <WeekStrip
          week={week}
          today={content.today}
          day={content.day}
          session={recommendation.session.kind}
          preview={content.preview}
          isPaused={content.pause !== null && content.pause.fit === null}
          canPlan={content.can_plan}
          hasLaterPlan={content.has_later_plan}
          planLink={planLink}
        />
      </section>

      {lastActivity && (
        <section className="today-section" aria-labelledby="last-heading">
          <div className="section-header">
            <h2 id="last-heading">Dein letzter Lauf</h2>
          </div>
          {content.new_best && <NewBestLink best={content.new_best} />}
          <LastRun activity={lastActivity} run={lastRun} parts={lastParts} />
        </section>
      )}

      <p className="hint today-section">
        Die Empfehlung folgt festen Regeln und ersetzt keine Trainings- oder medizinische Beratung.
      </p>
    </>
  )
}

function TodayPage() {
  const [state, setState] = useState<LoadState>(() => {
    const today = nextToday.get()
    return today ? { kind: 'ready', today } : { kind: 'loading' }
  })
  const [attempt, setAttempt] = useState(0)

  function show(today: Today) {
    setState({ kind: 'ready', today })
    // Die Planung ändert sich mit und soll beim Öffnen gleich da sein.
    if (today.content?.can_plan) nextPlan.start()
  }

  useEffect(() => {
    return () => {
      nextToday.clear()
      if (currentSection() !== 'planen') nextPlan.clear()
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    fetchToday(controller.signal)
      .then(show)
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: 'error' })
      })
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setState({ kind: 'loading' })
    setAttempt((current) => current + 1)
  }

  if (state.kind === 'ready' && state.today.content) {
    const { content } = state.today
    return (
      <Content
        content={content}
        onDecide={async (choice) => {
          show(await decideProposal(content.day, choice))
        }}
        onReact={async (reaction) => {
          show(await saveReaction(content.day, reaction))
        }}
        onFit={async (since) => {
          show(await saveFit(content.day, since))
        }}
        onNote={async (text) => {
          const { result, today } = await saveNote(content.day, text)
          show(today)
          return result
        }}
        onDecideAlternative={async (accept) => {
          show(await decideAlternative(content.day, accept))
        }}
        onRate={async (rating, comment, source) => {
          const key = content.recommendation_key
          const feedback = await saveFeedback(content.day, key, rating, comment, source)
          setState((current) => {
            const shown = current.kind === 'ready' ? current.today.content : null
            // Inzwischen kann ein anderer Tag zu sehen sein.
            if (shown?.day !== content.day) return current
            return { kind: 'ready', today: { missing: null, content: { ...shown, feedback } } }
          })
        }}
      />
    )
  }

  return (
    <>
      <h1>Heute</h1>

      {state.kind === 'loading' && (
        <Skeleton variant="today" label="Deine Empfehlung wird geladen …" />
      )}

      {state.kind === 'error' && (
        <div role="alert">
          <p className="error">Deine Empfehlung konnte gerade nicht geladen werden. Versuch es gleich noch einmal.</p>
          <button type="button" className="button secondary" onClick={retry}>
            Erneut versuchen
          </button>
        </div>
      )}

      {state.kind === 'ready' && state.today.missing === 'profile' && (
        <section className="card empty-state">
          <TrackMark />
          <h2>Zuerst dein Profil</h2>
          <p>Mit deinem Ziel kann der Coach etwas Passendes empfehlen.</p>
          <a className="button" href={hrefFor('profil')}>
            Profil anlegen
          </a>
        </section>
      )}

      {state.kind === 'ready' && state.today.missing === 'runs' && (
        <section className="card empty-state">
          <TrackMark />
          <h2>Noch keine Läufe</h2>
          <p>Importiere deine Läufe, dann bekommst du hier deine Empfehlung.</p>
          <a className="button" href={hrefFor('import')}>
            Läufe importieren
          </a>
        </section>
      )}
    </>
  )
}

export default TodayPage
