import { useMutation } from '@tanstack/react-query'
import { CircleAlert, CircleCheck } from 'lucide-react'
import { useLocation } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { acknowledge } from '@/api/v2'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

/** The token from the URL fragment (`/ack#<token>`), which browsers never send to a server. */
function tokenFromHash(hash: string): string {
  const raw = hash.replace(/^#/, '')
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

/**
 * The page a driver opens from an acknowledgement link (TEN-08, Aya 1). No login. Nothing is
 * recorded on opening (link previews in chat apps open links too): the driver presses the button.
 * The token is read from the fragment and sent in the request body (D-78).
 */
export function AcknowledgePage() {
  const token = tokenFromHash(useLocation().hash)
  useDocumentTitle('Confirm your instructions')
  const ack = useMutation({ mutationFn: () => acknowledge(token) })
  const status = ack.error instanceof ApiRequestError ? ack.error.status : 0

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6 py-10">
      <div>
        <p className="text-sm font-medium text-muted-foreground">TRACE</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">Your instructions changed</h1>
        <p className="mt-2 text-muted-foreground">
          Your planner approved a new plan for today. Press the button to tell them you got it.
        </p>
      </div>
      {!token ? (
        <p role="alert" className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-destructive">
          <CircleAlert aria-hidden className="mt-0.5 size-5 shrink-0" />
          <span>This link is not complete or is an old link. Ask your planner for a new one.</span>
        </p>
      ) : ack.isSuccess ? (
        <p role="status" className="flex items-start gap-2 rounded-md border border-success/40 bg-success/10 p-4 text-success">
          <CircleCheck aria-hidden className="mt-0.5 size-5 shrink-0" />
          <span>
            Thank you. Your planner can see you confirmed at{' '}
            {new Date(ack.data.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}.
          </span>
        </p>
      ) : (
        <Button size="lg" className="h-14 text-lg" disabled={ack.isPending} onClick={() => ack.mutate()}>
          {ack.isPending ? 'Sending…' : 'I got it'}
        </Button>
      )}
      {ack.isError && (
        <p role="alert" className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-destructive">
          <CircleAlert aria-hidden className="mt-0.5 size-5 shrink-0" />
          <span>
            {status === 410
              ? 'This link has expired or was cancelled. Ask your planner for a new one.'
              : status === 404
                ? 'This link is not valid. Check that you opened the whole link, or ask your planner.'
                : status === 429
                  ? 'Too many tries. Wait a minute, then press the button again.'
                  : 'Could not send. Check your connection and try again.'}
          </span>
        </p>
      )}
    </main>
  )
}
