import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { getFuelPrices, getIntegrationStatus, type FuelPriceObservation, type ProviderStatus } from '@/api/v2'
import { Card } from '@/ui/card'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import { qk } from '@/api/queryKeys'

const STATE: Record<ProviderStatus['state'], { label: string; className: string }> = {
  OK: { label: 'Working', className: 'text-success' },
  DEGRADED: { label: 'Out of date', className: 'text-warning' },
  DISABLED: { label: 'Switched off', className: 'text-muted-foreground' },
  UNCONFIGURED: { label: 'Not refreshed yet', className: 'text-muted-foreground' },
}

/** Countries the server has a fuel source for (PLT-09): FR open data, ES off (licence), MA synthetic. */
const COUNTRIES: [string, string][] = [
  ['FR', 'France'],
  ['ES', 'Spain'],
  ['MA', 'Morocco'],
]

const perLitre = (o: FuelPriceObservation) =>
  new Intl.NumberFormat('en-IE', { style: 'currency', currency: o.currency, minimumFractionDigits: 3 }).format(
    o.price_per_litre_milli / 1000,
  )

/**
 * Outside data (PLT-09): which providers TRACE reads from and whether they work, and the last
 * stored fuel prices of one country. Read-only; nothing is fetched from a provider on request.
 * A synthetic reference value is labelled as such and never called an observed price.
 */
export function OutsideData({
  orgId,
  canSeeProviders,
  canSeePrices,
}: {
  orgId: string
  canSeeProviders: boolean
  canSeePrices: boolean
}) {
  const providers = useQuery({
    queryKey: qk.v2.integrations(orgId),
    queryFn: ({ signal }) => getIntegrationStatus(orgId, { signal }),
    retry: false,
    enabled: canSeeProviders,
  })
  const [country, setCountry] = useState<string | null>(null)
  const [pick, setPick] = useState('FR')
  const prices = useQuery({
    queryKey: qk.v2.fuel(orgId, country),
    queryFn: ({ signal }) => getFuelPrices(orgId, country!, { signal }),
    retry: false,
    enabled: country !== null,
  })
  if (!canSeeProviders && !canSeePrices) return null
  return (
    <Card title="Outside data" subtitle="Sources TRACE reads from, and the last stored fuel prices. Read-only.">
      <div className="space-y-5 text-[13px]">
        {canSeeProviders && (
          <div className="space-y-2">
            <h3 className="text-[12px] font-medium tracking-wide text-muted-foreground uppercase">Sources</h3>
            {providers.isError && (
              <p role="alert" className="text-destructive">
                Could not load the sources: {providers.error.message}
              </p>
            )}
            {providers.data && (
              <ul className="divide-y divide-border rounded-lg border border-border">
                {providers.data.map((p) => (
                  <li key={`${p.provider}-${p.capability}`} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <span>
                      <span className="font-medium">{p.provider}</span>
                      <span className="ml-2 text-muted-foreground">{p.capability}</span>
                    </span>
                    <span className={cn('font-medium', STATE[p.state].className)} title={p.detail ?? undefined}>
                      {STATE[p.state].label}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {canSeePrices && (
          <div className="space-y-2">
            <h3 className="text-[12px] font-medium tracking-wide text-muted-foreground uppercase">Fuel prices</h3>
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1">
                Country
                <select
                  value={pick}
                  onChange={(e) => setPick(e.target.value)}
                  className="h-9 rounded-lg border border-input bg-background px-3"
                >
                  {COUNTRIES.map(([code, name]) => (
                    <option key={code} value={code}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <Button size="sm" variant="outline" onClick={() => setCountry(pick)} disabled={prices.isFetching}>
                Show stored prices
              </Button>
            </div>
            {prices.isError && (
              <p role="status" className="text-muted-foreground">
                {prices.error.message}
              </p>
            )}
            {prices.data && prices.data.length === 0 && <p className="text-muted-foreground">No prices stored.</p>}
            {prices.data && prices.data.length > 0 && (
              <div className="relative overflow-x-auto">
                <table className="w-full">
                  <caption className="mb-1 text-left text-xs text-muted-foreground">
                    Last stored refresh. Source and licence as published; no conversion.
                  </caption>
                  <thead>
                    <tr className="bg-surface-2 text-left text-[12px] text-muted-foreground">
                      <th scope="col" className="rounded-l-md px-2 py-1.5 font-medium">Station</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Fuel</th>
                      <th scope="col" className="px-2 py-1.5 text-right font-medium">Per litre</th>
                      <th scope="col" className="rounded-r-md px-2 py-1.5 font-medium">Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {prices.data.map((o, i) => {
                      const synthetic = o.licence.toUpperCase().startsWith('SYNTHETIC')
                      return (
                        <tr key={i} className="border-b border-border">
                          <td className="px-2 py-1.5">{o.station_ref ?? '—'}</td>
                          <td className="px-2 py-1.5">{o.fuel_type}</td>
                          <td className="figure px-2 py-1.5 text-right">{perLitre(o)}</td>
                          <td className="px-2 py-1.5 text-muted-foreground">
                            {synthetic ? (
                              <span className="rounded border border-warning bg-warning-soft px-1.5 text-xs text-warning">
                                Synthetic reference, not an observed price
                              </span>
                            ) : (
                              `${o.source} · ${new Date(o.observed_at).toLocaleString()}`
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}
