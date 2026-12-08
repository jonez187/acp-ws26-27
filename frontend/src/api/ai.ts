import { requestJson } from './client'

/** Einstellung der KI (US-10, US-15). */
export type AiSettings = {
  enabled: boolean
  /** Ob ein Schlüssel eingerichtet ist. Ohne ihn geht nichts an die KI. */
  available: boolean
  model: string | null
  /** Wohin die Anfragen gehen, z. B. "api.groq.com". */
  host: string | null
  /** Ob Hinweise zum Tag an die KI gehen dürfen. */
  note_consent: boolean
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

/** Einwilligung für Hinweise zum Tag. false widerruft sie und löscht gespeicherte Hinweise. */
export function saveNoteConsent(consent: boolean): Promise<AiSettings> {
  return requestJson<AiSettings>('/api/ai/note-consent', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ consent }),
  })
}

/** "api.groq.com" → "an Groq in den USA" */
export function destination(host: string | null): string {
  if (!host) return 'an einen KI-Dienst'
  if (host.endsWith('groq.com')) return 'an Groq in den USA'
  if (/^(localhost|127\.0\.0\.1)(:|$)/.test(host)) return 'an ein Modell auf diesem Rechner'
  return `an ${host}`
}

/** "openai/gpt-oss-120b" → "gpt-oss-120b" */
export function modelName(model: string): string {
  return model.split('/').pop() ?? model
}
