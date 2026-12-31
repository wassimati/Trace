import { ApiRequestError } from '@/api/client'
import type { IncidentDraft, IncidentView } from '@/api/types'

const hhmm = (min: number) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`

/** One line in plain words for any incident kind (vehicle, driver, site, leg). */
export function describeDraft(d: Partial<Pick<IncidentDraft, 'kind' | 'subject_id' | 'at_min' | 'expected_duration_min'>>): string {
  const time = d.at_min === undefined || d.at_min === null ? '' : ` at ${hhmm(d.at_min)}`
  const subject = d.subject_id ?? '?'
  const minutes = d.expected_duration_min ?? null
  switch (d.kind) {
    case 'DRIVER_UNAVAILABLE':
      return `Driver ${subject} unavailable${time}${minutes ? ` for ${minutes} min` : ''}`
    case 'SITE_DISRUPTION':
      return `Site ${subject} closed${time}${minutes ? ` for ${minutes} min` : ''}`
    case 'LEG_DELAY':
      return `Trip ${subject} delayed${time}${minutes ? ` by ${minutes} min` : ''}`
    default:
      return `Truck ${subject} breaks down${time}${minutes ? `, repair ${minutes} min` : ''}`
  }
}

export function describeIncident(incident: IncidentView): string {
  return describeDraft(incident.draft as Partial<IncidentDraft>)
}

/** What went wrong with an explanation call, in words (403, 409, 422, 501, 503 and the rest). */
export function aiErrorText(e: unknown): string {
  if (!(e instanceof ApiRequestError)) return e instanceof Error ? e.message : 'Unknown error'
  if (e.status === 0) return 'The server cannot be reached.'
  if (e.status === 403) return 'Your role does not allow this here.'
  if (e.code === 'SAME_PLAN') return 'This is already the recommended plan.'
  if (e.status === 409) return `The analysis changed or is out of date: check the incident again first. (${e.message})`
  if (e.status === 422) return `The server could not use this request: ${e.message}`
  if (e.status === 501) return 'This is not available on this server yet.'
  if (e.status === 503) return 'This feature is switched off on the server right now.'
  return e.message
}
