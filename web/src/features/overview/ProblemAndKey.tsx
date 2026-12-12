// VIS-01 (Aya 2): the problem section and the map key for the chain-reaction illustration.
// Moved verbatim from the former Home page when Aya 1's welcome-page redesign moved the
// explanations into the demo (integration/v2-shared); shown on the demo's breakdown slide.
import {
  Hourglass,
  MapPin,
  Network,
  Package,
  Route,
  Shuffle,
  Truck,
  type LucideIcon,
} from "lucide-react";

/** Why TRACE exists, in a dispatcher's words. Generic on purpose: no figure is claimed here. */
const PROBLEMS: { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: Network,
    title: "One breakdown spreads",
    text: "A late truck makes its route late. That route misses its connection at the cross-dock, so shipments further down the line arrive late or not at all.",
  },
  {
    icon: Shuffle,
    title: "The quick fix can backfire",
    text: "Grabbing the nearest free truck can solve the first problem and quietly break a more important delivery later in the day.",
  },
  {
    icon: Hourglass,
    title: "No time to check",
    text: "Dispatchers have minutes to decide and no way to see these knock-on effects before they commit.",
  },
];

const LEGEND: { icon: LucideIcon; term: string; meaning: string }[] = [
  {
    icon: Truck,
    term: "T-07",
    meaning: "the refrigerated truck that broke down",
  },
  {
    icon: Route,
    term: "L-12 · L-30 · L-14",
    meaning: "routes: planned drives between two sites",
  },
  {
    icon: MapPin,
    term: "North · X-dock",
    meaning: "North Hub, and South Hub where shipments change trucks",
  },
  {
    icon: Package,
    term: "SH-21",
    meaning: "a critical cold shipment for East Clinic",
  },
];

function SectionHeader({
  id,
  eyebrow,
  title,
}: {
  id: string;
  eyebrow: string;
  title: string;
}) {
  return (
    <div className="mb-5 border-b border-border pb-3">
      <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">
        {eyebrow}
      </p>
      <h2 id={id} className="mt-1 text-[22px] leading-tight font-semibold tracking-tight">
        {title}
      </h2>
    </div>
  );
}

export function TheProblem() {
  return (
    <section aria-labelledby="problem-h">
      <SectionHeader
        id="problem-h"
        eyebrow="The problem"
        title="When one truck breaks, the damage rarely stays local"
      />
      <ul className="grid gap-4 md:grid-cols-3">
        {PROBLEMS.map((p) => (
          <li
            key={p.title}
            className="rounded-lg border border-border bg-card p-4 shadow-card"
          >
            <p className="flex items-center gap-2 font-semibold">
              <p.icon className="size-4 text-danger" aria-hidden />
              {p.title}
            </p>
            <p className="mt-2 text-sm text-muted-foreground">{p.text}</p>
          </li>
        ))}
      </ul>
      <p className="mt-4 rounded-lg border border-recovery/40 bg-recovery-soft px-4 py-3 text-[13px]">
        <span className="font-semibold text-recovery">
          TRACE&apos;s answer:
        </span>{" "}
        it shows the chain reaction, tests many possible fixes on a copy of the
        day, and recommends the best one it checked, with the proof.
      </p>
    </section>
  );
}

export function MapLegend() {
  return (
    <figcaption className="space-y-2 text-sm">
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-muted-foreground">
        <span className="flex items-center gap-2">
          <span className="h-0.5 w-6 rounded bg-disruption-line" aria-hidden />
          the delay spreading
        </span>
        <span className="flex items-center gap-2">
          <span
            className="w-6 border-t-2 border-dashed border-recovery-line"
            aria-hidden
          />
          TRACE&apos;s fix: SH-21 rides route L-14 instead
        </span>
      </p>
      <dl className="space-y-1">
        {LEGEND.map(({ icon: Icon, term, meaning }) => (
          <div key={term} className="flex items-start gap-2">
            <Icon
              className="mt-0.5 size-4 shrink-0 text-muted-foreground"
              aria-hidden
            />
            <dt className="shrink-0 font-mono font-medium">{term}</dt>
            <dd className="min-w-0 text-muted-foreground">{meaning}</dd>
          </div>
        ))}
      </dl>
    </figcaption>
  );
}
