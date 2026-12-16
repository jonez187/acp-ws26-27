import { useId, useState } from 'react'
import type { Activity } from '../api/activities'
import type { RunSummary } from '../api/today'
import { formatDistance, formatDurationShort, formatPace, formatWeekdayTime } from '../format'
import { activityHref } from '../routing'
import { RUN_KINDS } from '../sessions'
import { nameByTimeOfDay } from '../weeks'
import ActivityItem from './ActivityItem'
import Figure from './Figure'
import RouteShape from './RouteShape'

type Props = {
  activity: Activity
  run: RunSummary
  /** Bei einer Einheit aus mehreren Aufzeichnungen alle, die älteste zuerst (US-32). */
  parts: Activity[]
}

/**
 * Der letzte Lauf, verlinkt zum Lauf im Detail (US-07). Bei einer Einheit aus mehreren
 * Aufzeichnungen die wichtigste mit den Summen der Einheit, die einzelnen lassen sich wie in
 * den Aktivitäten aufklappen (US-32).
 */
function LastRun({ activity, run, parts }: Props) {
  const [isOpen, setIsOpen] = useState(false)
  const listId = useId()
  const name = activity.title ?? nameByTimeOfDay(activity.start_time)

  if (parts.length < 2) {
    return (
      <a className="last-run" href={activityHref(activity.id, 'heute')}>
        <RouteShape route={activity.route} />
        <span className="activity-body">
          <span className="activity-title">
            <strong className="last-run-name">{name}</strong>
            <span className="last-run-note">
              {formatWeekdayTime(activity.start_time)}, {RUN_KINDS[run.kind]}
            </span>
          </span>
          <span className="activity-figures">
            <Figure value={formatDistance(activity.distance_m)} />
            <Figure value={formatDurationShort(activity.moving_time_s)} />
            <Figure value={formatPace(activity.avg_pace_s_per_km)} />
            {activity.avg_hr !== null && <Figure value={`${activity.avg_hr} bpm`} />}
          </span>
        </span>
      </a>
    )
  }

  // Tempo und Puls nur bei den einzelnen Aufzeichnungen, ein Mittel sagt hier nichts aus.
  const distance = parts.reduce((sum, part) => sum + part.distance_m, 0)
  const time = parts.reduce((sum, part) => sum + part.moving_time_s, 0)
  return (
    <div className="last-run-session">
      <div className="last-run">
        <RouteShape route={activity.route} />
        <div className="activity-body">
          <div className="activity-title">
            <a className="last-run-name last-run-link" href={activityHref(activity.id, 'heute')}>
              {name}
            </a>
            <span className="last-run-note">
              {formatWeekdayTime(parts[0].start_time)}, {RUN_KINDS[run.kind]}
            </span>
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
          <ActivityItem key={part.id} run={part} from="heute" />
        ))}
      </ul>
    </div>
  )
}

export default LastRun
