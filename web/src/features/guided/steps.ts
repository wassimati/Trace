/** The four guided steps and their URLs (/guided/:runId/:step). */
export const STEPS = [
  { key: 'happened', label: 'What happened' },
  { key: 'impact', label: 'What it affects' },
  { key: 'fixes', label: 'Possible fixes' },
  { key: 'recommendation', label: 'Our recommendation' },
] as const

export type StepKey = (typeof STEPS)[number]['key']

export const isStepKey = (value: string | undefined): value is StepKey => STEPS.some((s) => s.key === value)

export const stepPath = (runId: string | undefined, key: StepKey) =>
  runId ? `/guided/${encodeURIComponent(runId)}/${key}` : '/guided'
