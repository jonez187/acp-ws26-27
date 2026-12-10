/** Das Backend hat mit einem Fehlerstatus geantwortet, z. B. 404. */
export class HttpError extends Error {
  readonly status: number

  constructor(path: string, status: number) {
    super(`${path} antwortet mit Status ${status}`)
    this.status = status
  }
}

/** Für Endpunkte ohne Antwort, z. B. zum Löschen. Wirft bei jedem Fehlerstatus. */
export async function request(path: string, init?: RequestInit): Promise<void> {
  const response = await fetch(path, init)
  if (!response.ok) throw new HttpError(path, response.status)
}

/** Ruft einen Backend-Endpunkt auf und wirft bei jedem Fehlerstatus. */
export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) throw new HttpError(path, response.status)
  return (await response.json()) as T
}
