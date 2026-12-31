/**
 * What each kind of graph node is called and drawn as. One vocabulary for the whole app:
 * the same words as the guided view (features/guided/labels.ts): Truck, Route, Shipment.
 */
import { Package, Route, Siren, Truck, type LucideIcon } from 'lucide-react'
import type { GraphNodeKind } from './types'

export const KIND_ICON: Record<GraphNodeKind, LucideIcon> = {
  INCIDENT: Siren,
  VEHICLE: Truck,
  LEG: Route,
  SHIPMENT: Package,
}

export const KIND_WORD: Record<GraphNodeKind, string> = {
  INCIDENT: 'Incident',
  VEHICLE: 'Truck',
  LEG: 'Route',
  SHIPMENT: 'Shipment',
}

/**
 * "T-07 reefer" -> "Truck T-07 reefer", so a raw id is never shown without what it is.
 * Labels that already start with the word (the guided view's plain labels) are kept as is.
 */
export function withKindWord(label: string, kind: GraphNodeKind): string {
  const word = KIND_WORD[kind]
  return label.toLowerCase().startsWith(word.toLowerCase()) ? label : `${word} ${label}`
}

/** Industry shorthand in engine labels, said in plain words. */
const PLAIN_WORDS: [RegExp, string][] = [[/\breefer\b/gi, 'refrigerated']]

/** The label a person reads: kind word first, shorthand spelled out. Ids are kept. */
export function plainLabel(node: { label: string; kind: GraphNodeKind }): string {
  const spelled = PLAIN_WORDS.reduce((s, [re, word]) => s.replace(re, word), node.label)
  return withKindWord(spelled, node.kind)
}
