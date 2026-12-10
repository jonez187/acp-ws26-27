import { request } from './client'

/** Löscht Profil, Läufe, Empfehlungen, Hinweise, Feedback und die Einstellungen zur KI. */
export function deleteEverything(): Promise<void> {
  return request('/api/data', { method: 'DELETE' })
}
