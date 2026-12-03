/** Simulation-clock helpers. Times are integer minutes from 00:00 of the operating day. */

/** 500 -> "08:20". Minutes past midnight of the next day are shown as "+1d 00:10". */
export function formatMinutes(t: number | null | undefined): string {
  if (t === null || t === undefined) return '—'
  const day = Math.floor(t / 1440)
  const m = t - day * 1440
  const hhmm = `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
  return day > 0 ? `+${day}d ${hhmm}` : hhmm
}

/** 15 -> "+15m", 90 -> "+1h 30m", 0 -> "on time". */
export function formatDelay(min: number): string {
  if (min <= 0) return 'on time'
  const h = Math.floor(min / 60)
  const m = min % 60
  if (h === 0) return `+${m}m`
  return m === 0 ? `+${h}h` : `+${h}h ${m}m`
}
