import Header from './components/Header'
import ActivitiesPage from './pages/ActivitiesPage'
import ImportPage from './pages/ImportPage'
import ProfilePage from './pages/ProfilePage'
import ProgressPage from './pages/ProgressPage'
import TodayPage from './pages/TodayPage'
import { useRoute, type Route } from './routing'

function renderPage(route: Route) {
  switch (route) {
    case 'heute':
      return <TodayPage />
    case 'aktivitaeten':
      return <ActivitiesPage />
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

  return (
    <>
      <Header route={route} />
      <main className="page">{renderPage(route)}</main>
    </>
  )
}

export default App
