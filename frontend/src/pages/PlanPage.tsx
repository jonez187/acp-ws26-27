import { useEffect, useRef, useState, type ReactNode } from 'react'
import { HttpError } from '../api/client'
import {
  fetchPlan,
  resetPlan,
  savePlan,
  type Plan,
  type PlanDay,
  type PlanKind,
  type PlanSolution,
  type PlanState,
  type Verdict,
} from '../api/plan'
import PlanBoard, { type Drag } from '../components/PlanBoard'
import Skeleton from '../components/Skeleton'
import SmoothHeight from '../components/SmoothHeight'
import {
  formatDayMonth,
  formatLongDay,
  formatShortWeekday,
  formatWeekdayOnly,
} from '../format'
import { nextPlan, nextToday } from '../preload'
import { hrefFor, rememberPlanning } from '../routing'
import { SESSION_LABELS, describeSession, formatMinutes } from '../sessions'

const KINDS: PlanKind[] = ['rest', 'easy', 'hard', 'long']
const TITLES: Record<PlanKind, string> = {
  rest: 'Pause',
  easy: 'Ein lockerer Lauf',
  hard: 'Eine harte Einheit',
  long: 'Ein langer Lauf',
}
const WHERE_TO: Record<PlanKind, string> = {
  rest: '',
  easy: 'Wohin mit dem lockeren Lauf?',
  hard: 'Wohin mit der harten Einheit?',
  long: 'Wohin mit dem langen Lauf?',
}
const MOVED: Record<PlanKind, string> = {
  rest: '',
  easy: 'Lockeren Lauf',
  hard: 'Harte Einheit',
  long: 'Langen Lauf',
}
/** So lange steht nach einer Änderung, dass sie passt. */
const CONFIRM_MS = 2600
/** Bis zu so vielen Pixeln Bewegung ist es ein Antippen und kein Scrollen. */
const TAP_MOVE = 10

/** Eine Meldung unter den Tagen, mit einem Vorschlag, wenn es einen gibt. */
type Notice = {
  tone: 'not_ideal' | 'impossible'
  title: string
  reason: string | null
  solution?: PlanSolution | null
}

type LoadState =
  | { kind: 'loading' }
  | { kind: 'error' }
  /** Noch zu wenige Läufe zum Planen. */
  | { kind: 'too_early' }
  | { kind: 'ready'; plan: Plan }

/** Was an der geltenden Planung nicht (mehr) passt, das Wichtigste zuerst. */
function noticesOf(plan: Plan): Notice[] {
  const notices: Notice[] = plan.problems.map(({ day, kind, verdict }) => ({
    tone: 'impossible',
    title: `${TITLES[kind]} am ${formatWeekdayOnly(day)} geht nicht mehr`,
    reason: verdict.reason,
  }))
  if (plan.is_own && plan.verdict.level !== 'fits') {
    const { reason } = plan.verdict
    const title = 'Nicht ganz ideal'
    notices.push({ tone: 'not_ideal', title, reason, solution: plan.solution })
  }
  return notices
}

const keyOf = ({ title, reason }: Notice) => `${title}: ${reason}`

const DISMISSED_KEY = 'plan-dismissed'

/** Weggeklickte Hinweise bleiben weg, auch beim nächsten Besuch. */
function loadDismissed(): string[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? '[]')
    return Array.isArray(stored) ? stored.map(String) : []
  } catch {
    return []
  }
}

function storeDismissed(keys: string[]) {
  try {
    localStorage.setItem(DISMISSED_KEY, JSON.stringify(keys))
  } catch {
    // Ohne Speicher gilt es nur, bis die Seite neu geladen wird.
  }
}

function stateOf({ days, later }: Plan): PlanState {
  return { kinds: days.map((entry) => entry.kind), later }
}

function swapped(days: PlanDay[], from: number, to: number): PlanDay[] {
  return days.map((entry, index) => {
    const other = index === from ? days[to] : index === to ? days[from] : entry
    return { ...entry, kind: other.kind, session: other.session }
  })
}

let lastId = 0
const newId = () => `lauf-${String(++lastId).padStart(5, '0')}`

/** Ein verschobener Lauf behält seinen Balken: Er kommt vom nächsten Tag, der diese Art abgibt. */
function moveIds(before: PlanKind[], ids: (string | null)[], after: PlanKind[]): (string | null)[] {
  const isFree = before.map((kind, index) => kind !== 'rest' && kind !== after[index])
  const next = after.map((kind, index) => (kind === before[index] ? ids[index] : null))
  const take = (index: number) => {
    isFree[index] = false
    return ids[index]
  }
  after.forEach((kind, index) => {
    if (kind === 'rest' || next[index]) return
    const from = before
      .map((_, other) => other)
      .filter((other) => isFree[other] && before[other] === kind)
      .sort((a, b) => Math.abs(a - index) - Math.abs(b - index))[0]
    if (from !== undefined) next[index] = take(from)
  })
  return next.map((id, index) =>
    after[index] === 'rest' ? null : (id ?? (isFree[index] ? take(index) : newId())),
  )
}

/** Die nächsten 7 Tage planen (US-33), unter #/heute/planen. */
function PlanPage() {
  // "Heute" hat sie meist schon geladen.
  const [state, setState] = useState<LoadState>(() => {
    const plan = nextPlan.get()
    return plan ? { kind: 'ready', plan } : { kind: 'loading' }
  })
  const [attempt, setAttempt] = useState(0)
  const isLoading = state.kind === 'loading'
  const backLink = useRef<HTMLAnchorElement>(null)

  useEffect(() => {
    window.scrollTo(0, 0)
    backLink.current?.focus({ preventScroll: true })
    rememberPlanning()
    nextToday.start()
  }, [])

  useEffect(() => {
    if (!isLoading) return
    const controller = new AbortController()
    ;(nextPlan.loading() ?? fetchPlan(controller.signal))
      .then((plan) => !controller.signal.aborted && setState({ kind: 'ready', plan }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        const isTooEarly = error instanceof HttpError && error.status === 409
        setState({ kind: isTooEarly ? 'too_early' : 'error' })
      })
    return () => controller.abort()
  }, [attempt, isLoading])

  function reload() {
    nextPlan.clear()
    setState({ kind: 'loading' })
    setAttempt((current) => current + 1)
  }

  return (
    <>
      <a ref={backLink} className="back-link" href={hrefFor('heute')}>
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <path d="M10 3 5 8l5 5" />
        </svg>
        Heute
      </a>
      <h1>Deine nächsten 7 Tage</h1>

      {state.kind === 'loading' && <Skeleton variant="plan" label="Deine Tage werden geladen …" />}
      {state.kind === 'too_early' && (
        <p className="subtitle">Zum Planen fehlen noch ein paar Läufe.</p>
      )}
      {state.kind === 'error' && (
        <div role="alert">
          <p className="error">
            Deine Tage konnten gerade nicht geladen werden. Versuch es gleich noch einmal.
          </p>
          <button type="button" className="button secondary" onClick={reload}>
            Erneut versuchen
          </button>
        </div>
      )}
      {state.kind === 'ready' && <Planning initial={state.plan} onOutdated={reload} />}
    </>
  )
}

function Planning({ initial, onOutdated }: { initial: Plan; onOutdated: () => void }) {
  const [plan, setPlan] = useState(initial)
  const [ids, setIds] = useState(() =>
    initial.days.map((entry) => (entry.kind === 'rest' ? null : newId())),
  )
  // Eine Änderung ist schon zu sehen, bevor das Backend antwortet.
  const [pending, setPending] = useState<PlanDay[] | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [history, setHistory] = useState<PlanState[]>([])
  const [rejected, setRejected] = useState<Notice | null>(null)
  const [dismissed, setDismissed] = useState(loadDismissed)
  const [hasFitted, setHasFitted] = useState(false)
  const [drag, setDrag] = useState<Drag | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const status = useRef<HTMLDivElement>(null)
  const slot = useRef<HTMLDivElement>(null)
  const days = pending ?? plan.days

  const notice =
    rejected ??
    (pending ? undefined : noticesOf(plan).find((entry) => !dismissed.includes(keyOf(entry)))) ??
    null

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setSelected(null)
      setRejected(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Ein Tipp neben die Tage und die Karte hebt die Auswahl auf. Nicht über click, das kommt auf
  // dem iPhone bei Flächen ohne Knopf nicht an.
  const hasSelection = selected !== null
  useEffect(() => {
    if (!hasSelection) return
    let start: PointerEvent | null = null
    const onDown = (event: PointerEvent) => {
      const isOutside = !(event.target as Element).closest('.plan-day, .plan-card')
      start = isOutside && event.isPrimary ? event : null
    }
    const onUp = (event: PointerEvent) => {
      const isTap =
        start && Math.hypot(event.clientX - start.clientX, event.clientY - start.clientY) < TAP_MOVE
      start = null
      if (isTap) setSelected(null)
    }
    // Beim Scrollen bricht der Browser die Berührung ab.
    const onCancel = () => {
      start = null
    }
    window.addEventListener('pointerdown', onDown)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
    return () => {
      window.removeEventListener('pointerdown', onDown)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onCancel)
    }
  }, [hasSelection])

  useEffect(() => {
    if (!hasFitted) return
    const timer = setTimeout(() => setHasFitted(false), CONFIRM_MS)
    return () => clearTimeout(timer)
  }, [hasFitted, plan])

  // Auf dem Handy kann das, was unter den Tagen aufgeht, außerhalb des Bildschirms liegen.
  const shown = drag ? null : selected !== null ? `day-${selected}` : notice && keyOf(notice)
  const lastShown = useRef(shown)
  useEffect(() => {
    if (lastShown.current === shown) return
    lastShown.current = shown
    if (!shown) return
    const isCalm = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const timer = setTimeout(() => {
      slot.current?.scrollIntoView({ block: 'nearest', behavior: isCalm ? 'auto' : 'smooth' })
    }, 300)
    return () => clearTimeout(timer)
  }, [shown])

  const dayName = (index: number) => formatWeekdayOnly(days[index].day)

  function verdictOf(from: number, to: number): Verdict | null {
    const pair = [days[from].day, days[to].day].sort()
    const move = plan.moves.find((entry) => entry.days[0] === pair[0] && entry.days[1] === pair[1])
    return move?.verdict ?? null
  }

  function show(next: Plan) {
    const kinds = next.days.map((entry) => entry.kind)
    setIds(moveIds(plan.days.map((entry) => entry.kind), ids, kinds))
    setPlan(next)
    // Tritt ein weggeklickter Hinweis später neu auf, soll er wieder zu sehen sein.
    const current = noticesOf(next).map(keyOf)
    dismiss(dismissed.filter((entry) => current.includes(entry)))
    nextPlan.clear()
    nextToday.start()
  }

  function dismiss(keys: string[]) {
    setDismissed(keys)
    storeDismissed(keys)
  }

  /** Führt eine Änderung aus. Danach steht der Fokus nicht im Leeren. */
  async function run(change: () => Promise<void>) {
    if (isSaving) return
    setIsSaving(true)
    setRejected(null)
    setHasFitted(false)
    try {
      await change()
    } catch (error) {
      setIds(ids)
      // Ein neuer Tag hat angefangen oder ein Lauf kam dazu.
      if (error instanceof HttpError && error.status === 409) return onOutdated()
      const reason = 'Versuch es gleich noch einmal.'
      setRejected({ tone: 'impossible', title: 'Das hat nicht geklappt', reason })
    } finally {
      setPending(null)
      setIsSaving(false)
      keepFocus()
    }
  }

  function keepFocus() {
    requestAnimationFrame(() => {
      const active = document.activeElement
      if (!active || active === document.body || active.closest('[inert]')) {
        status.current?.focus({ preventScroll: true })
      }
    })
  }

  /** Zeigt eine Änderung sofort. */
  function preview(next: PlanDay[]) {
    const kinds = next.map((entry) => entry.kind)
    setPending(next)
    setIds(moveIds(plan.days.map((entry) => entry.kind), ids, kinds))
  }

  /** title: was nicht geht, falls es abgelehnt wird. */
  function save(next: PlanState, target: number | null, title: string) {
    setSelected(null)
    return run(async () => {
      const day = target === null ? null : plan.days[target].day
      const { plan: saved, rejected: verdict, solution } = await savePlan(
        plan.days[0].day,
        next,
        day,
      )
      if (verdict) {
        setIds(ids)
        setRejected({ tone: 'impossible', title, reason: verdict.reason, solution })
        return
      }
      setHistory((entries) => [...entries, stateOf(plan)])
      show(saved)
      setHasFitted(saved.verdict.level === 'fits')
    })
  }

  function drop(from: number, to: number) {
    const verdict = verdictOf(from, to)
    if (isSaving || !verdict) return
    const next = swapped(plan.days, from, to)
    if (verdict.level !== 'impossible') preview(next)
    const kinds = next.map((entry) => entry.kind)
    void save({ kinds, later: plan.later }, to, `${dayName(to)} geht nicht`)
  }

  function tap(index: number) {
    if (isSaving) return
    const isMove = selected !== null && selected !== index && days[selected].kind !== 'rest'
    if (isMove && verdictOf(selected, index)) return drop(selected, index)
    setSelected(selected === index ? null : index)
    setRejected(null)
    setHasFitted(false)
  }

  function change(index: number, kind: PlanKind) {
    const { day, kind: current } = plan.days[index]
    if (isSaving) return
    if (kind === current) return setSelected(null)
    const option = plan.changes.find((entry) => entry.day === day && entry.kind === kind)
    // Wie lang der Lauf wird, sagt der Coach. Bis dahin steht dort, was er an anderen Tagen ist.
    const like = plan.days.find((entry) => entry.kind === kind)
    if (like && option?.verdict.level !== 'impossible') {
      preview(
        plan.days.map((entry, other) =>
          other === index ? { ...entry, kind, session: like.session } : entry,
        ),
      )
    }
    const kinds = plan.days.map((entry, other) => (other === index ? kind : entry.kind))
    // Der Knopf verschwindet, per Tastatur geht es beim Tag weiter.
    focusDay(day)
    void save({ kinds, later: plan.later }, index, `${TITLES[kind]} am ${dayName(index)} geht nicht`)
  }

  function undo() {
    setSelected(null)
    void run(async () => {
      const { plan: saved } = await savePlan(plan.days[0].day, history[history.length - 1], null)
      setHistory((entries) => entries.slice(0, -1))
      show(saved)
    })
  }

  function reset() {
    setSelected(null)
    void run(async () => {
      const saved = await resetPlan()
      setHistory((entries) => [...entries, stateOf(plan)])
      show(saved)
    })
  }

  function closeNotice(closed: Notice) {
    if (closed === rejected) setRejected(null)
    else dismiss([...dismissed, keyOf(closed)])
    keepFocus()
  }

  /** Oben steht immer, was gerade geht oder was der Tag unter dem Finger bedeutet. */
  function headline(): { tone: string; title: string; detail: string | null } {
    if (drag) {
      const verdict = verdictOf(drag.from, drag.to)
      const name = dayName(drag.to)
      if (drag.to === drag.from) {
        const title = WHERE_TO[days[drag.from].kind]
        return { tone: '', title, detail: 'Lass los, wo der Lauf hin soll.' }
      }
      if (!verdict) return { tone: '', title: name, detail: 'Dort ist es schon so geplant.' }
      const { level: tone, reason } = verdict
      if (tone === 'fits') return { tone, title: `${name} passt`, detail: null }
      const text = tone === 'not_ideal' ? 'geht, ist aber nicht ideal' : 'geht nicht'
      return { tone, title: `${name} ${text}`, detail: reason }
    }
    if (selected !== null) {
      const { kind } = days[selected]
      const [title, detail] =
        kind === 'rest'
          ? [`Was planst du am ${dayName(selected)}?`, 'Wähle unten aus.']
          : [WHERE_TO[kind], 'Tippe auf den neuen Tag oder ändere die Art unten.']
      return { tone: '', title, detail }
    }
    if (hasFitted) return { tone: 'fits', title: 'Passt, ist gespeichert', detail: null }
    return {
      tone: '',
      title: 'Verschieb deine Läufe',
      detail: 'Zieh einen Lauf auf einen anderen Tag oder tippe auf einen Tag.',
    }
  }

  const { tone, title, detail } = headline()
  const suggestion = selected === null ? (notice?.solution ?? null) : null
  const hasOwn = plan.days.some((entry) => entry.kind !== entry.coach_kind && entry.kind !== 'rest')

  return (
    <div className="plan" aria-busy={isSaving}>
      <div ref={status} className={`plan-status ${tone}`} role="status" tabIndex={-1}>
        {/* key: Ein neuer Satz blendet ein. */}
        <p key={title}>
          <strong>{title}</strong>
          {detail && <span>{detail}</span>}
        </p>
      </div>

      <PlanBoard
        days={days}
        ids={ids}
        today={plan.today}
        selected={selected}
        drag={drag}
        suggestion={suggestion}
        verdictOf={verdictOf}
        onDrag={(next) => {
          setDrag(next)
          setSelected(null)
          setRejected(null)
          setHasFitted(false)
        }}
        onDrop={drop}
        onTap={tap}
      />

      <div ref={slot} className="plan-slot">
        <Unfold>
          {selected !== null ? (
            <DaySheet
              key={selected}
              entry={days[selected]}
              changes={plan.changes}
              isSaving={isSaving}
              onChange={(kind) => change(selected, kind)}
              onClose={() => {
                focusDay(days[selected].day)
                setSelected(null)
              }}
            />
          ) : (
            notice && (
              <NoticeCard
                key={keyOf(notice)}
                notice={notice}
                inWindow={plan.days.some((entry) => entry.day === notice.solution?.day)}
                isSaving={isSaving}
                onTake={(solution) => void save(solution, null, 'Das geht nicht')}
                onClose={() => closeNotice(notice)}
              />
            )
          )}
        </Unfold>
      </div>

      <div className="plan-footer">
        <p className="hint">
          {hasOwn ? (
            <>
              <span className="plan-dot own" aria-hidden="true" />
              von dir geplant
            </>
          ) : (
            !plan.is_own && 'So schlägt es der Coach vor.'
          )}
        </p>
        <div>
          {history.length > 0 && (
            <button
              type="button"
              className="button secondary small reveal"
              aria-disabled={isSaving}
              onClick={undo}
            >
              Rückgängig
            </button>
          )}
          {plan.is_own && (
            <button
              type="button"
              className="button secondary small reveal"
              aria-disabled={isSaving}
              onClick={reset}
            >
              Alles zurücksetzen
            </button>
          )}
        </div>
      </div>

      <section className="plan-after" aria-labelledby="after-heading">
        <h2 id="after-heading">So geht es danach weiter</h2>
        <ol>
          {plan.after.map(({ day, kind, state }) => (
            <li key={day} className={state}>
              <span className={`plan-dot ${kind}`} aria-hidden="true" />
              <span aria-hidden="true">{formatShortWeekday(day)}</span>
              <span className="plan-date" aria-hidden="true">
                {formatDayMonth(day)}
              </span>
              <span className="visually-hidden">{formatLongDay(day)}: </span>
              {state === 'lost' ? (
                <span>
                  <span className="visually-hidden">{SESSION_LABELS[kind]} </span>entfällt
                </span>
              ) : (
                <span>{SESSION_LABELS[kind]}</span>
              )}
            </li>
          ))}
        </ol>
      </section>
    </div>
  )
}

function focusDay(day: string) {
  document.querySelector<HTMLElement>(`[data-day="${day}"]`)?.focus({ preventScroll: true })
}

/** Klappt auf und zu wie "Warum gerade das?". Beim Zuklappen bleibt der letzte Inhalt zu sehen. */
function Unfold({ children }: { children: ReactNode }) {
  const [last, setLast] = useState(children)
  if (children && children !== last) setLast(children)
  return <SmoothHeight isOpen={!!children}>{children || last}</SmoothHeight>
}

function CloseButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="plan-close" aria-label={label} onClick={onClick}>
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
        <path d="m7 7 10 10M17 7 7 17" />
      </svg>
    </button>
  )
}

/** Warum etwas nicht oder nicht ideal passt, mit einem Vorschlag dazu. Lässt sich wegklicken. */
function NoticeCard({
  notice,
  inWindow,
  isSaving,
  onTake,
  onClose,
}: {
  notice: Notice
  /** Ob der Vorschlag an einem der 7 Tage liegt. Sonst gehört das Datum dazu. */
  inWindow: boolean
  isSaving: boolean
  onTake: (solution: PlanSolution) => void
  onClose: () => void
}) {
  const { tone, title, reason, solution } = notice
  const where = solution && formatWeekdayOnly(solution.day)
  return (
    <section className={`plan-card plan-notice ${tone}`} role="status">
      <span className="plan-sign" aria-hidden="true">
        {tone === 'impossible' ? '✕' : '!'}
      </span>
      <div>
        <h2>{title}</h2>
        {reason && <p>{reason}</p>}
      </div>
      <CloseButton label="Hinweis schließen" onClick={onClose} />
      {solution && (
        <button
          type="button"
          className={`plan-take ${solution.kind}`}
          aria-disabled={isSaving}
          onClick={() => onTake(solution)}
        >
          {inWindow
            ? `${MOVED[solution.kind]} auf ${where} mitverschieben`
            : `${MOVED[solution.kind]} auf ${where}, ${formatDayMonth(solution.day)} legen`}
        </button>
      )}
    </section>
  )
}

/** Was an dem Tag geplant ist, und in was es sich ändern lässt. */
function DaySheet({
  entry,
  changes,
  isSaving,
  onChange,
  onClose,
}: {
  entry: PlanDay
  changes: Plan['changes']
  isSaving: boolean
  onChange: (kind: PlanKind) => void
  onClose: () => void
}) {
  const { title } = describeSession(entry.session)
  const minutes = entry.session.minutes && formatMinutes(entry.session.minutes)
  return (
    <section className="plan-card plan-sheet" aria-labelledby="sheet-heading">
      <div>
        <h2 id="sheet-heading">{formatWeekdayOnly(entry.day)}</h2>
        <p>{minutes ? `${title}, ${minutes}` : title}</p>
      </div>
      <CloseButton label="Auswahl schließen" onClick={onClose} />
      <div className="plan-kinds" role="group" aria-label="Ändern in">
        {KINDS.map((kind) => {
          const change = changes.find((item) => item.day === entry.day && item.kind === kind)
          const isImpossible = change?.verdict.level === 'impossible'
          return (
            <button
              key={kind}
              type="button"
              className={`${kind}${isImpossible ? ' impossible' : ''}`}
              aria-pressed={kind === entry.kind}
              aria-disabled={isSaving}
              onClick={() => onChange(kind)}
            >
              <span className="plan-swatch" aria-hidden="true" />
              {SESSION_LABELS[kind]}
              {isImpossible && <span className="visually-hidden">, geht nicht</span>}
            </button>
          )
        })}
      </div>
    </section>
  )
}

export default PlanPage
