import { hrefFor } from '../routing'

/** Platzhalter, bis es die Empfehlung gibt (US-09). */
function TodayPage() {
  return (
    <>
      <h1>Heute</h1>
      <section className="card empty-state">
        <h2>Hier kommt deine Empfehlung hin</h2>
        <p>Der Coach ist noch in Arbeit. Deine Läufe kannst du dir schon ansehen.</p>
        <a className="button" href={hrefFor('aktivitaeten')}>
          Zu den Aktivitäten
        </a>
      </section>
    </>
  )
}

export default TodayPage
