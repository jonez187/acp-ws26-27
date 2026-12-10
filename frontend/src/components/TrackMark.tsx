/** Die Laufbahn aus dem Logo, groß für leere Seiten. Sie zeichnet sich einmal. */
function TrackMark() {
  return (
    <svg className="track-mark" viewBox="0 0 68 44" width="96" height="62" aria-hidden="true">
      <rect x="3" y="3" width="62" height="38" rx="19" className="track" pathLength="100" />
      <rect x="15" y="15" width="38" height="14" rx="7" className="infield" pathLength="100" />
      <circle cx="34" cy="41" r="3.5" className="runner" />
    </svg>
  )
}

export default TrackMark
