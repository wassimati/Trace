import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  Clock,
  Cpu,
  FileText,
  GitCompareArrows,
  Hourglass,
  MapPin,
  Network,
  Package,
  Route,
  Shuffle,
  ShieldCheck,
  Snowflake,
  TriangleAlert,
  Truck,
  type LucideIcon,
} from 'lucide-react'
import { Link } from 'react-router'
import { getDemoStory, getDemoWorld, getHealth, type DemoStory } from '@/api/client'
import type { ResultOrigin } from '@/api/types'
import { fleetSummary } from '@/features/guided/labels'
import { formatEur } from '@/features/trace/eventDisplay'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ChainReaction } from './ChainReaction'
import { DEMO_INCIDENT, DEMO_STATE, formatSimTime } from './demo'

/** Why TRACE exists, in a dispatcher's words. Generic on purpose: no figure is claimed here. */
const PROBLEMS: { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: Network,
    title: 'One breakdown spreads',
    text: 'A late truck makes its route late. That route misses its connection at the cross-dock, so shipments further down the line arrive late or not at all.',
  },
  {
    icon: Shuffle,
    title: 'The quick fix can backfire',
    text: 'Grabbing the nearest free truck can solve the first problem and quietly break a more important delivery later in the day.',
  },
  {
    icon: Hourglass,
    title: 'No time to check',
    text: 'Dispatchers have minutes to decide and no way to see these knock-on effects before they commit.',
  },
]

const STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: FileText,
    title: 'Say what broke',
    text: 'Pick the truck that broke down, or describe it in your own words. If something is unclear, TRACE asks.',
  },
  {
    icon: Network,
    title: 'See the impact',
    text: 'TRACE replays the day to show which routes slip and which deliveries arrive late or not at all.',
  },
  {
    icon: GitCompareArrows,
    title: 'Pick the fix',
    text: 'Every fix is tested on the whole network. You see what each one costs and why TRACE recommends one.',
  },
]

export function OverviewPage() {
  useDocumentTitle('Overview')
  const story = useQuery({
    queryKey: ['demo-story'],
    queryFn: ({ signal }) => getDemoStory(DEMO_INCIDENT, { signal }),
    retry: false,
    staleTime: Infinity,
  })

  return (
    <div className="mx-auto max-w-6xl space-y-12 px-6 py-10">
      <Hero story={story.data ?? null} loading={story.isPending} />
      <TheProblem />
      <HowItWorks />
      <AiAndEngine />
      <SystemStatus />
    </div>
  )
}

function Hero({ story, loading }: { story: DemoStory | null; loading: boolean }) {
  const vehicle = story?.incident.target_vehicle_id ?? 'T-07'
  const time = story ? formatSimTime(story.incident.at) : '08:20'
  return (
    <section aria-labelledby="hero-h" className="grid items-center gap-8 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div>
        <p className="text-xs font-semibold tracking-wider text-recovery uppercase">
          Semicolon Logistics (fictional) · you are the dispatcher
        </p>
        <h1 id="hero-h" className="mt-3 text-3xl leading-tight font-semibold tracking-tight text-balance">
          TRACE watches a delivery network (trucks, routes and shipments) and finds the best fix when something breaks.
        </h1>
        <FleetSummary />

        <section aria-labelledby="alert-h" className="mt-6 rounded-md border-2 border-danger/50 bg-card">
          <h2
            id="alert-h"
            className="flex items-center gap-2 border-b border-danger/30 bg-danger-soft px-4 py-2 text-sm font-semibold text-danger"
          >
            <TriangleAlert className="size-4" aria-hidden /> Alert: a truck is down
          </h2>
          <div className="space-y-4 p-4">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-lg">
              <Snowflake className="size-4 text-info" aria-hidden />
              Refrigerated truck <span className="font-mono font-medium">{vehicle}</span> failed its cooling check at{' '}
              <span className="inline-flex items-center gap-1 font-mono font-medium">
                <Clock className="size-4 text-muted-foreground" aria-hidden />
                {time}
              </span>
            </p>
            {story ? (
              <StoryNumbers story={story} />
            ) : loading ? (
              <p className="text-sm text-muted-foreground" role="status">
                Running the demo incident on the engine…
              </p>
            ) : (
              <StoryWithoutNumbers />
            )}
            <div className="flex flex-wrap items-center gap-3">
              <Button asChild size="lg">
                <Link to="/guided" state={DEMO_STATE}>
                  See what happens <ArrowRight aria-hidden />
                </Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link to="/guided">Report another breakdown</Link>
              </Button>
            </div>
          </div>
        </section>
      </div>
      <figure className="space-y-3">
        <ChainReaction />
        <MapLegend />
      </figure>
    </section>
  )
}

/** The fleet in one line, counted from the world the engine uses (GET /api/world). */
function FleetSummary() {
  const { data } = useQuery({
    queryKey: ['demo-world'],
    queryFn: ({ signal }) => getDemoWorld({ signal }),
    retry: false,
    staleTime: Infinity,
  })
  if (!data) return null
  const f = fleetSummary(data)
  const items: { icon: LucideIcon; text: string }[] = [
    { icon: Truck, text: `${f.trucks} trucks (${f.refrigerated} refrigerated, ${f.dry} dry)` },
    { icon: Route, text: `${f.routes} routes` },
    { icon: Package, text: `${f.shipments} shipments today, ${f.critical} critical` },
    { icon: MapPin, text: `${f.sites} sites` },
  ]
  return (
    <ul aria-label="Today's network" className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-sm text-muted-foreground">
      {items.map((i) => (
        <li key={i.text} className="inline-flex items-center gap-1.5">
          <i.icon className="size-4" aria-hidden /> {i.text}
        </li>
      ))}
    </ul>
  )
}

/** What each origin means for the numbers above it (CLAUDE.md honesty rules). */
const ORIGIN_NOTE: Record<ResultOrigin, string> = {
  ENGINE: 'Computed by the deterministic engine for this incident.',
  FAKE_ENGINE: 'Placeholder values from the fake engine, not engine output.',
  FIXTURE: "Illustrative values from the playbook's hand calculation, not engine output.",
}

function StoryNumbers({ story }: { story: DemoStory }) {
  const { baseline, greedy, recommended } = story
  return (
    <>
      <dl className={cn('grid gap-3', greedy ? 'sm:grid-cols-3' : 'grid-cols-2')}>
        <div className="rounded-md border border-disruption/40 bg-disruption-soft p-3">
          <dt className="text-sm font-medium text-disruption">At risk if nothing is done</dt>
          <dd className="mt-1 font-mono text-3xl font-semibold">{formatEur(baseline.metrics.objective_eur)}</dd>
        </div>
        {greedy && (
          <div className="rounded-md border border-border-strong bg-card p-3">
            <dt className="text-sm font-medium text-muted-foreground">A quick fix costs</dt>
            <dd className="mt-1 font-mono text-3xl font-semibold">{formatEur(greedy.metrics.objective_eur)}</dd>
          </div>
        )}
        <div className="rounded-md border border-recovery/40 bg-recovery-soft p-3">
          <dt className="text-sm font-medium text-recovery">TRACE's fix costs</dt>
          <dd className="mt-1 font-mono text-3xl font-semibold">{formatEur(recommended.metrics.objective_eur)}</dd>
        </div>
      </dl>
      <p className="text-xs text-muted-foreground">
        <span className="mr-1 rounded-sm bg-muted px-1 font-mono">{recommended.origin}</span>
        {ORIGIN_NOTE[recommended.origin]}
      </p>
    </>
  )
}

function StoryWithoutNumbers() {
  return (
    <p className="text-sm text-muted-foreground">
      Doing nothing makes a critical cold shipment miss its delivery. TRACE evaluates recovery plans with the
      engine and shows what each one costs before you choose.
    </p>
  )
}

function SectionHeader({ id, eyebrow, title }: { id: string; eyebrow: string; title: string }) {
  return (
    <div className="mb-5 border-b border-border-strong pb-3">
      <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">{eyebrow}</p>
      <h2 id={id} className="mt-1 text-2xl font-semibold tracking-tight">
        {title}
      </h2>
    </div>
  )
}

function TheProblem() {
  return (
    <section aria-labelledby="problem-h">
      <SectionHeader id="problem-h" eyebrow="The problem" title="When one truck breaks, the damage rarely stays local" />
      <ul className="grid gap-4 md:grid-cols-3">
        {PROBLEMS.map((p) => (
          <li key={p.title} className="rounded-md border border-border-strong bg-card p-4">
            <p className="flex items-center gap-2 font-semibold">
              <p.icon className="size-4 text-danger" aria-hidden />
              {p.title}
            </p>
            <p className="mt-2 text-sm text-muted-foreground">{p.text}</p>
          </li>
        ))}
      </ul>
      <p className="mt-4 rounded-md border border-recovery/40 bg-recovery-soft px-4 py-3 text-sm">
        <span className="font-semibold text-recovery">TRACE&apos;s answer:</span> it shows the chain reaction, tests
        every possible fix on a copy of the day, and recommends the one that does the least damage, with the proof.
      </p>
    </section>
  )
}

/** Key for the picture: what each code and line means, so no id is left unexplained. */
const LEGEND: { icon: LucideIcon; term: string; meaning: string }[] = [
  { icon: Truck, term: 'T-07', meaning: 'the refrigerated truck that broke down' },
  { icon: Route, term: 'L-12 · L-30 · L-14', meaning: 'routes: planned drives between two sites' },
  { icon: MapPin, term: 'North · X-dock', meaning: 'North Hub, and South Hub where shipments change trucks' },
  { icon: Package, term: 'SH-21', meaning: 'a critical cold shipment for East Clinic' },
]

function MapLegend() {
  return (
    <figcaption className="space-y-2 text-sm">
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-muted-foreground">
        <span className="flex items-center gap-2">
          <span className="h-0.5 w-6 rounded bg-disruption-line" aria-hidden />
          the delay spreading
        </span>
        <span className="flex items-center gap-2">
          <span className="w-6 border-t-2 border-dashed border-recovery-line" aria-hidden />
          TRACE&apos;s fix: SH-21 rides route L-14 instead
        </span>
      </p>
      <dl className="space-y-1">
        {LEGEND.map(({ icon: Icon, term, meaning }) => (
          <div key={term} className="flex items-start gap-2">
            <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            <dt className="shrink-0 font-mono font-medium">{term}</dt>
            <dd className="min-w-0 text-muted-foreground">{meaning}</dd>
          </div>
        ))}
      </dl>
    </figcaption>
  )
}

function HowItWorks() {
  return (
    <section aria-labelledby="how-h">
      <SectionHeader id="how-h" eyebrow="How it works" title="From an incident to a decision in three steps" />
      <ol className="grid gap-4 md:grid-cols-3">
        {STEPS.map((step, i) => (
          <li key={step.title} className="rounded-md border border-border-strong bg-card">
            <div className="flex items-center gap-3 border-b border-border-strong bg-panel-header px-4 py-2">
              <span className="font-mono text-sm font-semibold text-recovery">{String(i + 1).padStart(2, '0')}</span>
              <step.icon className="size-4 text-muted-foreground" aria-hidden />
              <h3 className="font-semibold">{step.title}</h3>
            </div>
            <p className="p-4 text-sm text-muted-foreground">{step.text}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}

function AiAndEngine() {
  return (
    <section aria-labelledby="ai-h">
      <SectionHeader id="ai-h" eyebrow="Trust" title="The AI proposes, the engine checks every plan" />
      <div className="grid items-stretch gap-4 md:grid-cols-[1fr_auto_1fr]">
        <div className="rounded-md border border-border-strong bg-card p-4">
          <p className="flex items-center gap-2 font-semibold">
            <Cpu className="size-4 text-info" aria-hidden /> AI proposes
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            The language model reads the incident and suggests typed recovery plans: reassign a leg, transfer a
            shipment, hold a departure. It never produces a number and never runs code.
          </p>
        </div>
        <ArrowRight className="hidden size-5 self-center text-muted-foreground md:block" aria-hidden />
        <div className="rounded-md border border-border-strong bg-card p-4">
          <p className="flex items-center gap-2 font-semibold">
            <ShieldCheck className="size-4 text-recovery" aria-hidden /> Engine checks
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            Every plan, from any source, is simulated on its own copy of the world with the same rules. A plan
            that puts cold cargo on a dry truck is rejected, and you see why.
          </p>
        </div>
      </div>
    </section>
  )
}

/** One status line from GET /api/health instead of a developer panel. */
function SystemStatus() {
  const health = useQuery({ queryKey: ['health'], queryFn: getHealth, retry: false })
  return (
    <section aria-label="System status" className="border-t border-border-strong pt-4">
      <p className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted-foreground" aria-live="polite">
        <span className="text-xs font-semibold tracking-wider uppercase">System</span>
        {health.isPending && <span>Checking…</span>}
        {health.isError && <StatusDot ok={false} label="Backend unreachable" />}
        {health.isSuccess && (
          <>
            <StatusDot ok={health.data.engine_ready} label={health.data.engine_ready ? 'Engine ready' : 'Engine not ready'} />
            <StatusDot ok={health.data.agents_ready} label={health.data.agents_ready ? 'Agents ready' : 'Agents not ready'} />
            <StatusDot ok={health.data.llm_enabled} label={health.data.llm_enabled ? 'LLM on' : 'LLM off'} />
            <span className="font-mono text-xs">v{health.data.version}</span>
          </>
        )}
      </p>
    </section>
  )
}

function StatusDot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={cn('size-2 rounded-full', ok ? 'bg-recovery' : 'bg-disruption')} />
      {label}
    </span>
  )
}
