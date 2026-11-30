import { useEffect, useState } from 'react'
import { requestJson } from '../api/client'
import { hrefFor } from '../routing'

type Health = {
  status: string
  database: string
}

type HealthState = { kind: 'loading' } | { kind: 'ok'; data: Health } | { kind: 'error' }

function StatusValue({ value }: { value: string }) {
  return <dd className={value === 'ok' ? 'ok' : 'error'}>{value === 'ok' ? 'ok' : 'Fehler'}</dd>
}

function StartPage() {
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    requestJson<Health>('/api/health', { signal: controller.signal })
      .then((data) => setHealth({ kind: 'ok', data }))
      .catch(() => {
        if (!controller.signal.aborted) setHealth({ kind: 'error' })
      })
    return () => controller.abort()
  }, [])

  return (
    <>
      <h1>AI Running Coach</h1>
      <p className="subtitle">Train smarter, not just harder.</p>
      <p>
        <a className="button" href={hrefFor('profil')}>
          Zum Profil
        </a>
      </p>

      <section className="card">
        <h2>Systemstatus</h2>
        {health.kind === 'loading' && <p>Verbinde mit dem Backend …</p>}
        {health.kind === 'ok' && (
          <dl>
            <dt>Backend</dt>
            <StatusValue value={health.data.status} />
            <dt>Datenbank</dt>
            <StatusValue value={health.data.database} />
          </dl>
        )}
        {health.kind === 'error' && (
          <p className="error">Backend nicht erreichbar. Läuft der Server auf Port 8000?</p>
        )}
      </section>
    </>
  )
}

export default StartPage
