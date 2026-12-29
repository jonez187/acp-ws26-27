import type { NewBest } from '../api/today'
import { formatGain, overDistance } from '../bestTimes'
import { formatDuration } from '../format'
import { activityHref } from '../routing'
import Medal from './Medal'

/** Neue Bestzeit im letzten Lauf, führt zum markierten Abschnitt (US-23). */
function NewBestLink({ best }: { best: NewBest }) {
  return (
    <a className="new-best" href={activityHref(best.activity_id, 'heute', best.distance)}>
      <span className="new-best-time">
        <Medal rank={1} size={36} />
        <strong>{formatDuration(best.seconds)}</strong>
      </span>
      <span>
        <strong>
          Neue Bestzeit {overDistance(best.distance)},{' '}
          <span className="new-best-gain">{formatGain(best.improvement_s)} schneller</span>
        </strong>
        {best.others > 0 && (
          <span className="new-best-others">
            {best.others === 1
              ? 'Dazu eine weitere Bestzeit'
              : `Dazu ${best.others} weitere Bestzeiten`}
          </span>
        )}
      </span>
    </a>
  )
}

export default NewBestLink
