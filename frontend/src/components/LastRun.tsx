import type { Activity } from '../api/activities'
import type { RunKind } from '../api/today'
import { formatDistance, formatDurationShort, formatPace, formatWeekdayTime } from '../format'
import { activityHref } from '../routing'
import { RUN_KINDS } from '../sessions'
import { nameByTimeOfDay } from '../weeks'
import Figure from './Figure'
import RouteShape from './RouteShape'

/** Der letzte Lauf, verlinkt zum Lauf im Detail (US-07). */
function LastRun({ activity, kind }: { activity: Activity; kind: RunKind }) {
  return (
    <a className="last-run" href={activityHref(activity.id, 'heute')}>
      <RouteShape route={activity.route} />
      <span className="activity-body">
        <span className="activity-title">
          <strong className="last-run-name">
            {activity.title ?? nameByTimeOfDay(activity.start_time)}
          </strong>
          <span className="last-run-note">
            {formatWeekdayTime(activity.start_time)}, {RUN_KINDS[kind]}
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

export default LastRun
