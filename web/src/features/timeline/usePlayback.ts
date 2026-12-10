/**
 * "Play the day" driver, shared by the replay timeline and the Quick fix vs TRACE comparison.
 * Each control has its own `id`; the store keeps one active player, so starting one control
 * stops the other and the shared time cursor only ever moves one step at a time.
 */
import { useCallback, useEffect } from 'react'
import { useWorkspace } from '@/state/workspace'
import { STEP_MS, nextStop } from './playback'

export interface Playback {
  playing: boolean
  play: () => void
  pause: () => void
  /** A manual move: stops playback, then sets the cursor (null = final state). */
  seek: (t: number | null) => void
}

export function usePlayback(id: string, stops: readonly number[]): Playback {
  const playing = useWorkspace((s) => s.player === id)
  const timeCursor = useWorkspace((s) => s.timeCursor)
  const setTimeCursor = useWorkspace((s) => s.setTimeCursor)
  const setPlayer = useWorkspace((s) => s.setPlayer)

  // One step per STEP_MS. The cursor is read at fire time, so a step never uses a stale
  // value; after the last event it lands on the final state and stops.
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => {
      const t = nextStop(stops, useWorkspace.getState().timeCursor)
      setTimeCursor(t)
      if (t === null) setPlayer(null)
    }, STEP_MS)
    return () => clearTimeout(timer)
  }, [playing, timeCursor, stops, setTimeCursor, setPlayer])

  // A control that disappears while playing must not leave the clock running.
  useEffect(
    () => () => {
      if (useWorkspace.getState().player === id) useWorkspace.getState().setPlayer(null)
    },
    [id],
  )

  const play = useCallback(() => {
    // From the final state or the last event, start the day again; otherwise resume.
    if (timeCursor === null || nextStop(stops, timeCursor) === null) setTimeCursor(stops[0] ?? null)
    setPlayer(id)
  }, [id, stops, timeCursor, setTimeCursor, setPlayer])
  const pause = useCallback(() => setPlayer(null), [setPlayer])
  const seek = useCallback(
    (t: number | null) => {
      setPlayer(null)
      setTimeCursor(t)
    },
    [setPlayer, setTimeCursor],
  )
  return { playing, play, pause, seek }
}
