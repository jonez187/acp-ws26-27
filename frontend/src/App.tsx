import { Fragment } from 'react'
import Header from './components/Header'
import SyncToast from './components/SyncToast'
import { useImport } from './importStore'
import ActivitiesPage from './pages/ActivitiesPage'
import ActivityPage from './pages/ActivityPage'
import ImportPage from './pages/ImportPage'
import PlanPage from './pages/PlanPage'
import ProfilePage from './pages/ProfilePage'
import ProgressPage from './pages/ProgressPage'
import TodayPage from './pages/TodayPage'
import { useDirection } from './motion'
import { useRoute, useSection, type Route } from './routing'

function renderPage(route: Route, section: string | undefined) {
  switch (route) {
    case 'heute':
      return section === 'planen' ? <PlanPage /> : <TodayPage />
    case 'aktivitaeten':
      // key: Beim Wechsel zu einem anderen Lauf wird neu geladen.
      return section && /^\d+$/.test(section) ? (
        <ActivityPage key={section} id={Number(section)} />
      ) : (
        <ActivitiesPage />
      )
    case 'fortschritt':
      return <ProgressPage />
    case 'import':
      return <ImportPage />
    case 'profil':
      return <ProfilePage />
  }
}

// Reihenfolge wie in der Kopfzeile, von links nach rechts.
const ORDER: Route[] = ['heute', 'aktivitaeten', 'fortschritt', 'import', 'profil']

function App() {
  const route = useRoute()
  const section = useSection()
  const isRun = route === 'aktivitaeten' && section !== undefined && /^\d+$/.test(section)
  const isPlan = route === 'heute' && section === 'planen'
  const page = isRun || isPlan ? `${route}/${section}` : route
  // Ein Lauf im Detail und die Planung liegen eine Ebene tiefer, sie kommen immer von rechts.
  const depth = isRun || isPlan ? ORDER.length : 0
  const direction = useDirection(depth + ORDER.indexOf(route), page)
  // Kamen Läufe dazu, etwa per Garmin im Hintergrund, laden Übersichten neu. Import und
  // Profil nicht: Dort gingen sonst Eingaben verloren.
  const { version } = useImport()
  const reloads = !isRun && (route === 'heute' || route === 'aktivitaeten' || route === 'fortschritt')

  return (
    <>
      <Header route={route} />
      <main className="page">
        {/* Der neue Inhalt gleitet aus der Richtung des Reiters herein. */}
        <div key={page} className={`page-enter ${direction}`}>
          <Fragment key={reloads ? version : 0}>{renderPage(route, section)}</Fragment>
        </div>
      </main>
      <SyncToast route={route} />
    </>
  )
}

export default App
