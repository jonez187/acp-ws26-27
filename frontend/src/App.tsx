import Header from './components/Header'
import ActivitiesPage from './pages/ActivitiesPage'
import ActivityPage from './pages/ActivityPage'
import ImportPage from './pages/ImportPage'
import ProfilePage from './pages/ProfilePage'
import ProgressPage from './pages/ProgressPage'
import TodayPage from './pages/TodayPage'
import { useDirection } from './motion'
import { useRoute, useSection, type Route } from './routing'

function renderPage(route: Route, section: string | undefined) {
  switch (route) {
    case 'heute':
      return <TodayPage />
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
  const page = isRun ? `${route}/${section}` : route
  // Ein Lauf im Detail liegt eine Ebene tiefer, er kommt immer von rechts.
  const direction = useDirection((isRun ? ORDER.length : 0) + ORDER.indexOf(route), page)

  return (
    <>
      <Header route={route} />
      <main className="page">
        {/* Der neue Inhalt gleitet aus der Richtung des Reiters herein. */}
        <div key={page} className={`page-enter ${direction}`}>
          {renderPage(route, section)}
        </div>
      </main>
    </>
  )
}

export default App
