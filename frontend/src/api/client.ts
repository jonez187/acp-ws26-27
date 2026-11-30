/** Ruft einen Backend-Endpunkt auf und wirft bei jedem Fehlerstatus. */
export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    throw new Error(`${path} antwortet mit Status ${response.status}`)
  }
  return (await response.json()) as T
}
