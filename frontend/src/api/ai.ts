import { requestJson } from './client'

/** Einstellung der KI-Erklärung (US-10). */
export type AiSettings = {
  enabled: boolean
  /** Ob ein Schlüssel eingerichtet ist. Ohne ihn geht nichts an die KI. */
  available: boolean
  model: string | null
  /** Wohin die Anfragen gehen, z. B. "api.groq.com". */
  host: string | null
}

export function fetchAiSettings(signal: AbortSignal): Promise<AiSettings> {
  return requestJson<AiSettings>('/api/ai', { signal })
}

export function saveAiEnabled(enabled: boolean): Promise<AiSettings> {
  return requestJson<AiSettings>('/api/ai', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  })
}

/** "openai/gpt-oss-120b" → "gpt-oss-120b" */
export function modelName(model: string): string {
  return model.split('/').pop() ?? model
}
