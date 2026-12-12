/**
 * Accessibility guard (FE-06): text/background token pairs used by the UI meet WCAG 2.1 AA
 * (4.5:1 for normal text). Reads the real tokens.css, so a token change that breaks contrast fails.
 */
/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

// Read from disk: Vitest runs with `css: false`, so a `?raw` CSS import would be empty.
const tokensCss = readFileSync(`${process.cwd()}/src/styles/tokens.css`, 'utf8')

const token = (name: string): string => {
  const match = new RegExp(String.raw`--trace-${name}:\s*(#[0-9a-fA-F]{6})`).exec(tokensCss)
  if (!match?.[1]) throw new Error(`token --trace-${name} not found`)
  return match[1]
}

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
const luminance = (hex: string) => {
  const [r, g, b] = channels(hex).map((c) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}

const WHITE = '#ffffff'
const PAIRS: [string, string, string][] = [
  ['body text on background', token('text'), token('background')],
  ['muted text on background', token('text-muted'), token('background')],
  ['muted text on surface', token('text-muted'), token('surface')],
  ['muted text on primary soft (selected column, nav)', token('text-muted'), token('primary-soft')],
  ['muted text on success soft (recommendation box)', token('text-muted'), token('success-soft')],
  ['muted text on warning soft (clarification)', token('text-muted'), token('warning-soft')],
  ['button text on primary', WHITE, token('primary')],
  ['primary on primary soft (active nav)', token('primary'), token('primary-soft')],
  ['disrupted label', token('danger'), token('danger-soft')],
  ['at-risk label and MOCK banner', token('warning'), token('warning-soft')],
  ['recovered label', token('success'), token('success-soft')],
  ['info on background', token('info'), token('background')],
  ['neutral on background', token('neutral'), token('background')],
  ['muted text on panel header band', token('text-muted'), token('panel-header')],
  ['body text on panel header band', token('text'), token('panel-header')],
  ['recovery eyebrow on background', token('primary'), token('background')],
  ['header text on graphite', token('on-graphite'), token('graphite')],
  ['header nav on graphite', token('on-graphite-muted'), token('graphite')],
  ['active nav on raised graphite', token('on-graphite'), token('graphite-raised')],
  ['hover nav on raised graphite', token('on-graphite-muted'), token('graphite-raised')],
  // 2026-12 rebuild
  ['graphite ink on stone canvas', token('graphite'), token('background')],
  ['graphite text on amber fill', token('graphite'), token('amber')],
  ['graphite text on light sage fill', token('graphite'), token('sage-light')],
  ['incident red text on white card', token('incident'), token('surface')],
  ['incident red text on incident soft', token('incident'), token('incident-soft')],
  ['body text on light sage fill', token('text'), token('sage-light')],
  // 2026-12-12 redesign (Horizon green)
  ['primary link on card', token('primary'), token('surface')],
  ['primary link on canvas', token('primary'), token('background')],
  ['muted text on secondary surface', token('text-muted'), token('surface-2')],
  ['info on info soft', token('info'), token('info-soft')],
  ['danger text on card', token('danger'), token('surface')],
  ['warning text on card', token('warning'), token('surface')],
  ['success text on card', token('success'), token('surface')],
  ['white on primary hover', WHITE, token('primary-hover')],
]

/** Non-text graphics (illustration strokes and nodes) need 3:1 (WCAG 1.4.11). */
const GRAPHICS: [string, string, string][] = [
  ['disruption line on graphite', token('disruption-line'), token('graphite')],
  ['recovery line on graphite', token('recovery-line'), token('graphite')],
  ['sage chart line on white card', token('primary'), token('surface')],
  ['incident marker on white card', token('incident'), token('surface')],
]

describe('colour contrast (WCAG AA)', () => {
  it.each(PAIRS)('%s ≥ 4.5:1', (_label, fg, bg) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(4.5)
  })
  it.each(GRAPHICS)('%s ≥ 3:1', (_label, fg, bg) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(3)
  })
})
