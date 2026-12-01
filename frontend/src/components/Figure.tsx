/** Zahl mit Einheit, z. B. "8,2 km". Die Zahl wird hervorgehoben. */
function Figure({ value }: { value: string }) {
  const [number, unit] = value.split(' ')
  return (
    <span className="figure">
      <strong>{number}</strong> {unit}
    </span>
  )
}

export default Figure
