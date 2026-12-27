import type { ReactNode, Ref } from 'react'
import { planHref } from '../routing'

type Props = {
  className: string
  ref?: Ref<HTMLAnchorElement>
  children: ReactNode
}

/** Weg zur Planung der nächsten 7 Tage (US-33, US-36). Die Balken tauschen beim Drüberfahren. */
function PlanLink({ className, ref, children }: Props) {
  return (
    <a ref={ref} className={`${className} plan-link`} href={planHref()}>
      <svg viewBox="0 0 20 18" width="20" height="18" aria-hidden="true">
        <path className="easy" d="M3.5 16v-6" />
        <path className="hard" d="M10 16V7" />
        <path className="long" d="M16.5 16V3" />
      </svg>
      {children}
    </a>
  )
}

export default PlanLink
