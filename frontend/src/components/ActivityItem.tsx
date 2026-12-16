import type { Activity } from '../api/activities'
import { formatDistance, formatDurationShort, formatPace, formatWeekdayTime } from '../format'
import { activityHref } from '../routing'
import { markMatches } from '../searchMarks'
import { nameByTimeOfDay } from '../weeks'
import Figure from './Figure'
import RouteShape from './RouteShape'

type Props = {
  run: Activity
  /** Passende Stellen im Namen werden markiert. */
  search?: string
  /** Wohin "Zurück" auf der Detailseite führt, siehe activityHref. */
  from?: 'fortschritt' | 'heute'
  onOpen?: () => void
}

/**
 * Ein Lauf in der Liste. Die ganze Zeile führt zum Lauf im Detail (US-07), dort lässt sich
 * auch der Name ändern.
 */
function ActivityItem({ run, search = '', from, onOpen }: Props) {
  const name = run.title ?? nameByTimeOfDay(run.start_time)

  return (
    <li className="activity">
      <RouteShape route={run.route} />
      <div className="activity-body">
        <div className="activity-title">
          <h3>
            <a
              className="activity-link"
              href={activityHref(run.id, from)}
              data-activity={run.id}
              onClick={onOpen}
            >
              <span title={name}>{markMatches(name, search)}</span>
            </a>
          </h3>
          <p>{formatWeekdayTime(run.start_time)}</p>
        </div>
        <div className="activity-figures">
          <Figure value={formatDistance(run.distance_m)} />
          <Figure value={formatDurationShort(run.moving_time_s)} />
          <Figure value={formatPace(run.avg_pace_s_per_km)} />
          {run.avg_hr !== null && <Figure value={`${run.avg_hr} bpm`} />}
        </div>
      </div>
    </li>
  )
}

export default ActivityItem
