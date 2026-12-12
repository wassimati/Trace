import type { MapTone } from './types'

/** Disc colour per tone (Tailwind classes of the semantic fill tokens). */
export const TONE_FILL: Record<MapTone, string> = {
  primary: 'bg-primary',
  teal: 'bg-teal',
  warning: 'bg-amber',
  danger: 'bg-danger-fill',
  neutral: 'bg-chart-neutral',
  graphite: 'bg-graphite',
}
