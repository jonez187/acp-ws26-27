import Header from './components/Header'
import DashboardPage from './pages/DashboardPage'
import ImportPage from './pages/ImportPage'
import PlaceholderPage from './pages/PlaceholderPage'
import ProfilePage from './pages/ProfilePage'
import StartPage from './pages/StartPage'
import { useRoute, type Route } from './routing'

function renderPage(route: Route) {
  switch (route) {
    case 'start':
      return <StartPage />
    case 'profil':
      return <ProfilePage />
    case 'import':
      return <ImportPage />
    case 'dashboard':
      return <DashboardPage />
    case 'coach':
      return <PlaceholderPage title="Coach" />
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
