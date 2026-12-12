import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import {
  createAckLinks,
  listAckLinks,
  listNetwork,
  revokeAckLink,
  type AcknowledgementLinkStatus,
  type IssuedAcknowledgementLink,
} from '@/api/v2'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import { ackUrl } from './ackUrl'
import { qk } from '@/api/queryKeys'

const STATE: Record<AcknowledgementLinkStatus['state'], { label: string; className: string }> = {
  PENDING: { label: 'Waiting', className: 'text-warning' },
  ACKNOWLEDGED: { label: 'Confirmed', className: 'text-success' },
  EXPIRED: { label: 'Expired', className: 'text-muted-foreground' },
  REVOKED: { label: 'Revoked', className: 'text-muted-foreground' },
}


/**
 * Driver acknowledgement links of one approved decision (TEN-08). Approvers create a link per
 * driver and pass it on themselves: TRACE sends nothing. The link is shown once; afterwards
 * only its state is visible, and a lost link is revoked and made again.
 */
export function AckLinks({ orgId, decisionId, canManage }: { orgId: string; decisionId: string; canManage: boolean }) {
  const qc = useQueryClient()
  const key = ['v2', 'ack-links', orgId, decisionId]
  const links = useQuery({ queryKey: key, queryFn: ({ signal }) => listAckLinks(orgId, decisionId, { signal }), retry: false })
  const drivers = useQuery({
    queryKey: qk.v2.networkEntity(orgId, 'drivers'),
    queryFn: ({ signal }) => listNetwork(orgId, 'drivers', { signal }),
    retry: false,
    enabled: canManage,
  })
  const [chosen, setChosen] = useState<string[]>([])
  const [hours, setHours] = useState(24)
  const [issued, setIssued] = useState<IssuedAcknowledgementLink[]>([])
  const create = useMutation({
    mutationFn: () => createAckLinks(orgId, decisionId, chosen, hours),
    onSuccess: (r) => {
      setIssued(r.links)
      setChosen([])
      void qc.invalidateQueries({ queryKey: key })
    },
  })
  const revoke = useMutation({
    mutationFn: (linkId: string) => revokeAckLink(orgId, decisionId, linkId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: key }),
  })
  const live = new Set((links.data ?? []).filter((l) => l.state === 'PENDING').map((l) => l.driver_id))
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (chosen.length) create.mutate()
  }
  const toggle = (id: string) => setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]))

  return (
    <div className="space-y-3 px-5 pb-4 text-sm">
      {links.isError && (
        <p role="alert" className="text-destructive">
          Links could not be loaded: {links.error.message}
        </p>
      )}
      {links.data && links.data.length > 0 ? (
        <ul className="divide-y divide-border rounded-md border border-border">
          {links.data.map((l) => (
            <li key={l.link_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5">
              <span>
                <span className="font-medium">{l.driver_id}</span>{' '}
                <span className={cn('ml-1', STATE[l.state].className)}>{STATE[l.state].label}</span>
                <span className="ml-2 text-xs text-muted-foreground">
                  {l.acknowledged_at
                    ? `confirmed ${new Date(l.acknowledged_at).toLocaleString()}`
                    : `valid until ${new Date(l.expires_at).toLocaleString()}`}
                </span>
              </span>
              {canManage && l.state === 'PENDING' && (
                <Button size="sm" variant="ghost" disabled={revoke.isPending} onClick={() => revoke.mutate(l.link_id)}>
                  Revoke
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        links.data && <p className="text-muted-foreground">No driver link yet.</p>
      )}
      {revoke.isError && (
        <p role="alert" className="text-destructive">
          Not revoked: {revoke.error.message}
        </p>
      )}

      {issued.length > 0 && (
        <div role="status" className="space-y-2 rounded-md border border-success/40 bg-success/5 p-3">
          <p className="font-medium">Copy these links now: they are shown only once. Send each to its driver yourself.</p>
          <ul className="space-y-1">
            {issued.map((l) => (
              <li key={l.link_id} className="flex flex-wrap items-center gap-2">
                <span className="w-24 shrink-0 font-medium">{l.driver_id}</span>
                <input
                  readOnly
                  aria-label={`Link for ${l.driver_id}`}
                  value={ackUrl(l.token)}
                  onFocus={(e) => e.currentTarget.select()}
                  className="h-8 min-w-0 flex-1 rounded border border-input bg-background px-2 font-mono text-xs"
                />
                <Button size="sm" variant="outline" onClick={() => void navigator.clipboard?.writeText(ackUrl(l.token))}>
                  Copy
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {canManage && (
        <form onSubmit={submit} aria-label="Create driver links" className="space-y-2">
          <fieldset className="flex flex-wrap gap-x-4 gap-y-1">
            <legend className="mb-1 font-medium">Drivers to confirm the new instructions</legend>
            {drivers.data?.map((d) => (
              <label key={d.id} className={cn('flex items-center gap-1.5', live.has(d.id) && 'text-muted-foreground')}>
                <input
                  type="checkbox"
                  checked={chosen.includes(d.id)}
                  disabled={live.has(d.id)}
                  onChange={() => toggle(d.id)}
                />
                {d.id}
                {live.has(d.id) && <span className="text-xs">(link open)</span>}
              </label>
            ))}
            {drivers.data?.length === 0 && <span className="text-muted-foreground">No drivers in the network.</span>}
          </fieldset>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2">
              Valid for
              <select
                value={hours}
                onChange={(e) => setHours(Number(e.target.value))}
                className="h-8 rounded-md border border-input bg-background px-2"
              >
                {[4, 12, 24, 48, 72].map((h) => (
                  <option key={h} value={h}>
                    {h} hours
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit" size="sm" disabled={!chosen.length || create.isPending}>
              Create {chosen.length > 1 ? `${chosen.length} links` : 'link'}
            </Button>
          </div>
          {create.isError && (
            <p role="alert" className="text-destructive">
              No link made: {create.error.message}
            </p>
          )}
        </form>
      )}
    </div>
  )
}
