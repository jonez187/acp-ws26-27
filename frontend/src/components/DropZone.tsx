import { useEffect, useRef, useState } from 'react'

type Props = {
  onFiles: (files: File[]) => void
}

function DropZone({ onFiles }: Props) {
  const [isDragging, setIsDragging] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  // Neben der Fläche losgelassene Dateien würde der Browser sonst selbst öffnen
  // und damit die Anwendung verlassen.
  useEffect(() => {
    const prevent = (event: DragEvent) => event.preventDefault()
    window.addEventListener('dragover', prevent)
    window.addEventListener('drop', prevent)
    return () => {
      window.removeEventListener('dragover', prevent)
      window.removeEventListener('drop', prevent)
    }
  }, [])

  return (
    <section
      className={`drop-zone${isDragging ? ' dragging' : ''}`}
      aria-label="Dateien hochladen"
      onDragOver={() => setIsDragging(true)}
      onDragLeave={(event) => {
        // Beim Wechsel auf ein Element innerhalb der Fläche bleibt die Markierung.
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDragging(false)
      }}
      onDrop={(event) => {
        setIsDragging(false)
        onFiles([...event.dataTransfer.files])
      }}
    >
      <svg className="drop-icon" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">
        <path d="M20 26V13M14.5 18.5 20 13l5.5 5.5M12 29h16" />
      </svg>
      <p className="drop-title">Dateien hierher ziehen</p>
      <p className="hint">oder</p>
      <button
        type="button"
        className="button secondary"
        onClick={() => inputRef.current?.click()}
      >
        Dateien auswählen
      </button>
      <input
        ref={inputRef}
        type="file"
        multiple
        hidden
        accept=".fit,.gpx,.tcx,.zip,.gz"
        onChange={(event) => {
          onFiles([...(event.target.files ?? [])])
          // Damit sich dieselbe Datei direkt noch einmal auswählen lässt.
          event.target.value = ''
        }}
      />
      <p className="hint">
        Mehrere Dateien möglich · FIT, GPX oder TCX, auch als ZIP oder GZ · nur Läufe werden
        übernommen
      </p>
    </section>
  )
}

export default DropZone
