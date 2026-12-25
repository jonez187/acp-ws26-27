type Variant = 'today' | 'list' | 'progress' | 'run' | 'profile' | 'plan'

/** Platzhalter in Blöcken: [Breite in %, Höhe in px] */
const LAYOUTS: Record<Variant, { card?: boolean; blocks: [number, number][] }[]> = {
  today: [
    {
      card: true,
      blocks: [
        [18, 14],
        [44, 34],
        [70, 16],
        [100, 10],
        [36, 44],
      ],
    },
    { card: true, blocks: [[52, 20]] },
    { blocks: [[100, 64]] },
  ],
  list: [
    {
      card: true,
      blocks: [
        [100, 56],
        [100, 56],
        [100, 56],
        [100, 56],
        [100, 56],
      ],
    },
  ],
  progress: [
    {
      card: true,
      blocks: [
        [40, 26],
        [100, 72],
        [100, 120],
      ],
    },
    {
      card: true,
      blocks: [
        [24, 22],
        [100, 140],
      ],
    },
  ],
  run: [
    {
      blocks: [
        [50, 34],
        [30, 16],
      ],
    },
    {
      card: true,
      blocks: [
        [100, 72],
        [100, 200],
      ],
    },
  ],
  plan: [
    {
      blocks: [
        [100, 250],
        [60, 20],
      ],
    },
  ],
  profile: [
    {
      blocks: [
        [30, 20],
        [80, 44],
        [40, 16],
        [24, 44],
      ],
    },
  ],
}

/**
 * Graue Platzhalter in der Form der Seite, solange Daten laden. Die Seite springt dann
 * nicht, wenn sie kommen. Erscheint erst nach einem Moment, damit es bei schnellen
 * Antworten nicht flackert.
 */
function Skeleton({ variant, label }: { variant: Variant; label: string }) {
  return (
    <div className="skeleton" role="status">
      <span className="visually-hidden">{label}</span>
      {LAYOUTS[variant].map((group, index) => (
        <div
          key={index}
          className={`skeleton-group${group.card ? ' card' : ''}`}
          aria-hidden="true"
        >
          {group.blocks.map(([width, height], block) => (
            <span key={block} className="skeleton-block" style={{ width: `${width}%`, height }} />
          ))}
        </div>
      ))}
    </div>
  )
}

export default Skeleton
