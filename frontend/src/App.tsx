import Header from './components/Header'
import ActivitiesPage from './pages/ActivitiesPage'
import ActivityPage from './pages/ActivityPage'
import ImportPage from './pages/ImportPage'
import ProfilePage from './pages/ProfilePage'
import ProgressPage from './pages/ProgressPage'
import TodayPage from './pages/TodayPage'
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

function App() {
  const route = useRoute()
  const section = useSection()

  return (
    <>
      <Header route={route} />
      <main className="page">{renderPage(route, section)}</main>
    </>
  )
}

export default App
