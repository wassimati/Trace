import { useState } from 'react'
import { Card } from '@/ui/card'
import { MetricStrip } from '@/ui/metric-strip'
import { Page, PageHeader } from '@/ui/page-header'
import { Button } from '@/ui/primitives/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/ui/primitives/table'
import { CardSkeleton } from '@/ui/skeleton'
import { EmptyState, ErrorState, LoadingState } from '@/ui/states'
import { StatusLabel } from '@/ui/status-label'
import { OperationalMap } from '@/widgets/operational-map'

/**
 * Dev-only component gallery (D-96, instead of Storybook). Registered only when
 * import.meta.env.DEV, loaded lazily: it is not in production builds.
 * All data below is SAMPLE data for the gallery, labelled as such.
 */
const site = (id: string, name: string, kind: string, lat: number, lon: number) => ({ id, data: { id, name, kind, location: { lat, lon } } })
const SAMPLE = {
  sites: [site('HUB-N', 'North Hub', 'HUB', 47, 2.4), site('HUB-S', 'South Hub', 'HUB', 46.1007, 2.4), site('CLINIC-E', 'East Clinic', 'CUSTOMER', 46.4874, 3.036)],
  lanes: [
    { id: 'a', data: { origin: 'HUB-N', destination: 'HUB-S', travel_min: 120 } },
    { id: 'b', data: { origin: 'HUB-N', destination: 'CLINIC-E', travel_min: 90 } },
  ],
  vehicles: [
    { id: 'T-07', data: { id: 'T-07', site_id: 'HUB-N', type: 'REEFER' } },
    { id: 'T-05', data: { id: 'T-05', site_id: 'HUB-N', type: 'DRY' } },
    { id: 'T-09', data: { id: 'T-09', site_id: 'HUB-S', type: 'REEFER' } },
  ],
  legs: [{ id: 'L-12', data: { vehicle_id: 'T-07', origin: 'HUB-N', destination: 'HUB-S' } }],
  incidentVehicles: new Set(['T-05']),
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-[13px] font-semibold tracking-wide text-muted-foreground uppercase">{title}</h2>
      {children}
    </section>
  )
}

export function Gallery() {
  const [n, setN] = useState(0)
  return (
    <Page>
      <PageHeader
        title="Component gallery"
        lead="Development only. Sample data, not from any organization or engine."
        meta={<span className="rounded-full bg-warning-soft px-2 py-0.5 text-[11px] font-medium text-warning">Sample data</span>}
        actions={<Button size="sm">Primary action</Button>}
      />
      <Section title="Buttons">
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setN(n + 1)}>Default ({n})</Button>
          <Button variant="outline">Outline</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="link">Link</Button>
          <Button variant="destructive">Destructive</Button>
          <Button disabled>Disabled</Button>
          <Button size="sm">Small</Button>
        </div>
      </Section>
      <Section title="Metric strip">
        <MetricStrip
          label="Sample figures"
          metrics={[
            { label: 'Trucks', value: 5, note: 'sample', accent: 'primary' },
            { label: 'Shipments', value: 4, note: 'sample', accent: 'teal' },
            { label: 'Incidents', value: 1, note: 'sample', accent: 'danger' },
            { label: 'Plans approved', value: 1, note: 'sample', accent: 'info' },
          ]}
        />
      </Section>
      <Section title="Status labels">
        <div className="flex flex-wrap gap-2">
          {(['disrupted', 'at-risk', 'recovered', 'neutral', 'info'] as const).map((s) => (
            <StatusLabel key={s} status={s} />
          ))}
        </div>
      </Section>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Card title" subtitle="Subtitle in one short line" actions={<Button size="sm" variant="outline">Action</Button>}>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>ID</TableHead>
                <TableHead>Name</TableHead>
                <TableHead className="text-right">Cost</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow>
                <TableCell className="font-mono">HUB-N</TableCell>
                <TableCell>North Hub</TableCell>
                <TableCell className="text-right">€65.00</TableCell>
              </TableRow>
              <TableRow data-state="selected">
                <TableCell className="font-mono">HUB-S</TableCell>
                <TableCell>South Hub (selected)</TableCell>
                <TableCell className="text-right">€160.00</TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </Card>
        <div className="space-y-3">
          <LoadingState label="Loading state…" />
          <EmptyState title="Empty state" description="What to do next, with a link." />
          <ErrorState message="Error state with a retry." onRetry={() => undefined} />
          <CardSkeleton label="Skeleton" />
        </div>
      </div>
      <Section title="Operational map (sample positions)">
        <OperationalMap input={SAMPLE} origin="Sample data" />
      </Section>
    </Page>
  )
}


