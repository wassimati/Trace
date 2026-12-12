import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowRight,
  CircleCheck,
  CircleX,
  Cpu,
  FlaskConical,
  MapPin,
  Package,
  PencilLine,
  Play,
  Route,
  ShieldCheck,
  Truck,
  TriangleAlert,
  UserRound,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { getDemoStory, getDemoWorld, type DemoStory } from '@/api/client'
import { fleetSummary, indexWorld, labelIdsIn } from '@/features/guided/labels'
import { impactOf, planLabel, tradeOff } from '@/features/guided/story'
import { formatEur } from '@/features/trace/eventDisplay'
import { Page } from '@/ui/page-header'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ChainReaction } from './ChainReaction'
import { DEMO_INCIDENT, DEMO_STATE, WRITE_STATE, formatSimTime } from './demo'
import { MapLegend, TheProblem } from './ProblemAndKey'

/**
 * The one-minute demo (Aya 1): five short slides that show what TRACE does, for people who know
 * nothing about logistics. "Skip the demo" is on every slide and opens step 1 ready for the
 * user's own words. Every number comes from the same demo run as the Overview (the engine in API
 * mode, labelled fixtures in mock mode); without it, the slides explain in words only.
 */
export function DemoTour() {
  useDocumentTitle('Demo')
  const story = useQuery({
    queryKey: ['demo-story'],
    queryFn: ({ signal }) => getDemoStory(DEMO_INCIDENT, { signal }),
    retry: false,
    staleTime: Infinity,
  })
  const world = useQuery({
    queryKey: ['demo-world'],
    queryFn: ({ signal }) => getDemoWorld({ signal }),
    retry: false,
    staleTime: Infinity,
  })
  const slides = SLIDES(story.data ?? null, world.data ? indexWorld(world.data) : undefined)
  const [index, setIndex] = useState(0)
  const slide = slides[index]!
  const last = index === slides.length - 1

  // Keyboard and screen-reader users land on the new slide's title.
  const heading = useRef<HTMLHeadingElement>(null)
  const first = useRef(true)
  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    heading.current?.focus()
  }, [index])

  return (
    <Page narrow>
      <div className="flex items-center justify-between gap-4">
        <ol aria-label="Demo progress" className="flex items-center gap-2">
          {slides.map((s, i) => (
            <li key={s.title}>
              <button
                type="button"
                onClick={() => setIndex(i)}
                aria-label={`Slide ${i + 1}: ${s.title}`}
                aria-current={i === index ? 'step' : undefined}
                className={cn(
                  'block h-2 rounded-full transition-all focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                  i === index ? 'w-8 bg-primary' : i < index ? 'w-2 bg-primary/60' : 'w-2 bg-border-strong',
                )}
              />
            </li>
          ))}
        </ol>
        <Button asChild variant="ghost">
          <Link to="/guided" state={WRITE_STATE}>
            Skip the demo <ArrowRight aria-hidden />
          </Link>
        </Button>
      </div>

      <section aria-labelledby="slide-h" className="rounded-card border border-border bg-card shadow-card">
        <div className="border-b border-border px-5 pt-5 pb-4 sm:px-6">
          <p className="text-[11px] font-semibold tracking-wider text-primary uppercase">
            Demo · {index + 1} of {slides.length}
          </p>
          <h1 id="slide-h" ref={heading} tabIndex={-1} className="mt-1 text-[22px] leading-tight font-semibold tracking-tight focus:outline-none">
            {slide.title}
          </h1>
        </div>
        <div className="space-y-5 p-5 text-[13px] sm:p-6">
          <p className="text-[15px] leading-relaxed text-balance">{slide.lead}</p>
          {slide.body}
        </div>
      </section>

      <div className="flex items-center justify-between gap-3">
        <Button type="button" variant="outline" size="lg" onClick={() => setIndex(index - 1)} disabled={index === 0}>
          <ArrowLeft aria-hidden /> Back
        </Button>
        {!last && (
          <Button type="button" size="lg" onClick={() => setIndex(index + 1)}>
            Next <ArrowRight aria-hidden />
          </Button>
        )}
      </div>
    </Page>
  )
}

interface Slide {
  title: string
  lead: string
  body: ReactNode
}

type Index = ReturnType<typeof indexWorld> | undefined

function SLIDES(story: DemoStory | null, world: Index): Slide[] {
  const incident = story?.incident ?? DEMO_INCIDENT
  const truck = incident.target_vehicle_id
  const time = formatSimTime(incident.at)
  return [
    {
      title: 'What TRACE does',
      lead: 'When a delivery truck breaks down, TRACE works out who will be hurt, tests many possible fixes in a simulation, and tells you the best one it checked.',
      body: (
        <>
          <Flow
            items={[
              { icon: TriangleAlert, tone: 'danger', title: 'A truck breaks down', text: 'You tell TRACE what happened, in your own words.' },
              { icon: FlaskConical, tone: 'info', title: 'TRACE tests the fixes', text: 'Each fix is played out on a copy of the whole day.' },
              { icon: CircleCheck, tone: 'recovery', title: 'You get the best one', text: 'With its cost and the reason it wins.' },
            ]}
          />
          <Glossary world={world} />
        </>
      ),
    },
    {
      title: `${time}: truck ${truck} breaks down`,
      lead: story
        ? `Truck ${truck} carries cold goods. With it stuck for ${incident.repair_min ?? 90} minutes, the delay spreads to the next trips. ${tradeOff(story.baseline.metrics)}`
        : `Truck ${truck} carries cold goods. With it stuck, the delay spreads to the next trips and a delivery to the clinic arrives too late.`,
      body: (
        <>
          <div className="grid items-center gap-5 md:grid-cols-[minmax(0,1fr)_220px]">
            <figure className="space-y-3">
              <ChainReaction />
              <MapLegend />
            </figure>
            {story && !impactOf(story.baseline).none ? (
              <Money tone="danger" label="Cost if nobody does anything" eur={story.baseline.metrics.objective_eur} origin={story.baseline.origin} />
            ) : null}
          </div>
          <TheProblem />
        </>
      ),
    },
    {
      title: 'How TRACE finds a fix',
      lead: 'Ideas come from an AI and from fixed rules. None of them is trusted until the simulation engine has checked it.',
      body: (
        <Flow
          items={[
            { icon: Cpu, tone: 'info', title: '1. The AI suggests', text: 'For example: "move the cold shipment to another truck". It never makes up a number.' },
            { icon: ShieldCheck, tone: 'recovery', title: '2. The engine checks', text: 'It replays the day with each idea. Impossible ones are thrown out, like cold goods on a truck without a fridge.' },
            { icon: UserRound, tone: 'primary', title: '3. You decide', text: 'TRACE ranks what is left by cost and shows its proof. A person makes the call.' },
          ]}
        />
      ),
    },
    {
      title: 'The result',
      lead: story
        ? "Doing nothing, a quick fix and TRACE's fix, side by side. Every cost below comes from replaying the whole day."
        : 'TRACE shows what doing nothing costs, what a quick fix costs, and what its own fix costs, all computed by the engine.',
      body: story ? <Result story={story} world={world} /> : null,
    },
    {
      title: 'Your turn',
      lead: 'Report a breakdown, the example or your own, and TRACE takes you through four short pages. It asks if anything is unclear.',
      body: (
        <>
          <ol aria-label="The four pages" className="grid gap-2 sm:grid-cols-4">
            {NEXT_PAGES.map((page, i) => (
              <li key={page.title} className="rounded-lg bg-surface-2 p-3">
                <p className="font-mono text-[13px] font-semibold text-recovery">{i + 1}</p>
                <p className="mt-1 font-medium">{page.title}</p>
                <p className="mt-1 text-[13px] text-muted-foreground">{page.text}</p>
              </li>
            ))}
          </ol>
          <div className="grid gap-3 sm:grid-cols-2">
            <Button asChild size="lg" className="h-auto py-4">
              <Link to="/guided" state={DEMO_STATE}>
                <Play aria-hidden /> Try this example step by step
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline" className="h-auto py-4">
              <Link to="/guided" state={WRITE_STATE}>
                <PencilLine aria-hidden /> Describe my own problem
              </Link>
            </Button>
          </div>
        </>
      ),
    },
  ]
}

/** The guided pages after "Report a breakdown" (same titles as the stepper). */
const NEXT_PAGES = [
  { title: 'What happened', text: 'The breakdown in one sentence, and the short answer.' },
  { title: 'What it affects', text: 'Which deliveries arrive late or not at all.' },
  { title: 'Possible fixes', text: 'Each fix the engine tested, with its cost.' },
  { title: 'Our recommendation', text: 'The best fix it checked, why it wins, and its proof.' },
]

const TONE = {
  danger: 'text-danger',
  info: 'text-info',
  recovery: 'text-recovery',
  primary: 'text-primary',
} as const

function Flow({ items }: { items: { icon: LucideIcon; tone: keyof typeof TONE; title: string; text: string }[] }) {
  return (
    <ol className="grid gap-3 md:grid-cols-3">
      {items.map((item) => (
        <li key={item.title} className="rounded-lg border border-border p-4">
          <item.icon className={cn('size-6', TONE[item.tone])} aria-hidden />
          <p className="mt-2 font-semibold">{item.title}</p>
          <p className="mt-1 text-[13px] text-muted-foreground">{item.text}</p>
        </li>
      ))}
    </ol>
  )
}

/** The three words used everywhere, with today's real counts when the world is loaded. */
function Glossary({ world }: { world: Index }) {
  const f = world ? fleetSummary(world.world) : null
  const words: { icon: LucideIcon; word: string; text: string }[] = [
    { icon: Truck, word: f ? `Truck (${f.trucks} today)` : 'Truck', text: 'Some have a fridge for cold goods, some do not. Named T-07, T-05…' },
    { icon: Route, word: f ? `Route (${f.routes} today)` : 'Route', text: 'One planned trip, e.g. North Hub → South Hub at 08:30. Named L-12, L-30…' },
    { icon: Package, word: f ? `Shipment (${f.shipments} today)` : 'Shipment', text: 'Goods that must arrive before a deadline. Named SH-21…' },
    { icon: MapPin, word: f ? `Site (${f.sites} today)` : 'Site', text: 'A hub or a customer, like East Clinic.' },
  ]
  return (
    <section aria-labelledby="words-h">
      <h2 id="words-h" className="mb-2 text-[13px] font-semibold">
        Four words you will see
      </h2>
      <dl className="grid gap-2 sm:grid-cols-2">
        {words.map((w) => (
          <div key={w.word} className="flex gap-3 rounded-lg bg-surface-2 p-3">
            <w.icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            <div>
              <dt className="font-medium">{w.word}</dt>
              <dd className="text-sm text-muted-foreground">{w.text}</dd>
            </div>
          </div>
        ))}
      </dl>
    </section>
  )
}

/** "hold L-30 10 min, transfer SH-21 to L-14" → one labelled move per line. */
const moves = (story: DemoStory, world: Index) =>
  planLabel(story.recommended)
    .split(/,\s*/)
    .map((m) => labelIdsIn(m, world).replace(/^\w/, (c) => c.toUpperCase()))

function Result({ story, world }: { story: DemoStory; world: Index }) {
  const { baseline, greedy, recommended } = story
  const saved = baseline.metrics.objective_eur - recommended.metrics.objective_eur
  const steps = baseline.scenario_id === recommended.scenario_id ? [] : moves(story, world)
  return (
    <div className="space-y-4">
      {steps.length > 0 && (
        <section aria-labelledby="moves-h" className="rounded-lg border border-recovery/40 p-4">
          <h2 id="moves-h" className="text-sm font-semibold text-recovery">
            TRACE's fix, move by move
          </h2>
          <ol className="mt-2 space-y-1.5">
            {steps.map((m, i) => (
              <li key={m} className="flex gap-3">
                <span className="font-mono text-[13px] font-semibold text-recovery">{i + 1}</span>
                <span>{m}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
      <div className={cn('grid gap-3', greedy ? 'sm:grid-cols-3' : 'sm:grid-cols-2')}>
        <Money tone="danger" label="Do nothing" eur={baseline.metrics.objective_eur} note={tradeOff(baseline.metrics)} icon={CircleX} />
        {greedy && <Money tone="muted" label="A quick fix" eur={greedy.metrics.objective_eur} note={tradeOff(greedy.metrics)} />}
        <Money tone="recovery" label="TRACE's fix" eur={recommended.metrics.objective_eur} note={tradeOff(recommended.metrics)} icon={CircleCheck} />
      </div>
      {saved > 0 && (
        <p className="rounded-lg border border-recovery bg-recovery-soft p-4 text-[15px] font-medium">
          TRACE saves <span className="figure">{formatEur(saved)}</span> compared with doing nothing.
        </p>
      )}
      <OriginNote origin={recommended.origin} />
    </div>
  )
}

const MONEY_TONE = {
  danger: 'border-danger/40 bg-danger-soft text-danger',
  muted: 'border-border-strong bg-card text-muted-foreground',
  recovery: 'border-recovery/40 bg-recovery-soft text-recovery',
} as const

function Money({
  tone,
  label,
  eur,
  note,
  origin,
  icon: Icon,
}: {
  tone: keyof typeof MONEY_TONE
  label: string
  eur: number
  note?: string
  origin?: DemoStory['recommended']['origin']
  icon?: LucideIcon
}) {
  return (
    <div className={cn('rounded-lg border p-4', MONEY_TONE[tone])}>
      <p className="flex items-center gap-2 text-[13px] font-medium">
        {Icon && <Icon className="size-4" aria-hidden />} {label}
      </p>
      <p className="figure mt-1 text-[26px] leading-8 font-semibold text-foreground">{formatEur(eur)}</p>
      {note && <p className="mt-1 text-[13px] text-foreground">{note}</p>}
      {origin && <OriginNote origin={origin} />}
    </div>
  )
}

/** Honesty rule: anything not computed by the engine says so. */
function OriginNote({ origin }: { origin: DemoStory['recommended']['origin'] }) {
  return (
    <p className="mt-2 text-xs text-muted-foreground">
      {origin === 'ENGINE'
        ? 'Computed by the simulation engine for this breakdown.'
        : `${origin}: illustrative values, not computed by the engine.`}
    </p>
  )
}
