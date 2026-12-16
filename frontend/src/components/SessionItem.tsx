import { useId, useState } from 'react'
import type { Activity } from '../api/activities'
import { formatDistance, formatDurationShort, formatWeekdayTime } from '../format'
import { activityHref } from '../routing'
import { markMatches } from '../searchMarks'
import { mainOf, nameByTimeOfDay } from '../weeks'
import ActivityItem from './ActivityItem'
import Figure from './Figure'
import RouteShape from './RouteShape'

type Props = {
  /** Die Aufzeichnungen der Einheit, die älteste zuerst. */
  parts: Activity[]
  search?: string
  from?: 'fortschritt' | 'heute'
  onOpen?: () => void
  /** Etwa wenn die Suche zu einer der Aufzeichnungen passt. */
  initiallyOpen?: boolean
}

/**
 * Eine Einheit aus mehreren Aufzeichnungen, etwa mit getrenntem Ein- und Auslaufen (US-32).
 * Die Zeile führt zur wichtigsten Aufzeichnung, die einzelnen lassen sich aufklappen. Tempo
 * und Puls stehen nur dort: Ein Mittel aus Einlaufen und Test sagt nichts aus.
 */
function SessionItem({ parts, search = '', from, onOpen, initiallyOpen = false }: Props) {
  const [isOpen, setIsOpen] = useState(initiallyOpen)
  const listId = useId()
  const main = mainOf(parts, (part) => part)
  const name = main.title ?? nameByTimeOfDay(main.start_time)
  const distance = parts.reduce((sum, part) => sum + part.distance_m, 0)
  const time = parts.reduce((sum, part) => sum + part.moving_time_s, 0)

  return (
    <li className="run-session">
      <div className="activity">
        <RouteShape route={main.route} />
        <div className="activity-body">
          <div className="activity-title">
            <h3>
              <a
                className="activity-link"
                href={activityHref(main.id, from)}
                data-activity={main.id}
                onClick={onOpen}
              >
                <span title={name}>{markMatches(name, search)}</span>
              </a>
            </h3>
            <p>{formatWeekdayTime(parts[0].start_time)}</p>
            <button
              type="button"
              className="session-toggle"
              aria-expanded={isOpen}
              aria-controls={listId}
              onClick={() => setIsOpen((open) => !open)}
            >
              <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
                <path d="m6 3 5 5-5 5" />
              </svg>
              {parts.length} Aufzeichnungen
            </button>
          </div>
          <div className="activity-figures">
            <Figure value={formatDistance(distance)} />
            <Figure value={formatDurationShort(time)} />
          </div>
        </div>
      </div>
      <ul id={listId} className={`session-parts${isOpen ? ' open' : ''}`}>
        {parts.map((part) => (
          <ActivityItem key={part.id} run={part} search={search} from={from} onOpen={onOpen} />
        ))}
      </ul>
    </li>
  )
}

export default SessionItem
