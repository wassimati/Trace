import { useMutation } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, ClipboardCheck, Route } from 'lucide-react'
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
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="flex items-center gap-2.5 px-4 py-4 sm:px-6">
        <span
          aria-hidden
          className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-card"
        >
          <Route className="size-4" />
        </span>
        <span className="text-[15px] font-semibold tracking-[0.14em]">TRACE</span>
        <span className="text-[13px] text-muted-foreground">· Driver confirmation</span>
      </header>
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-4 px-4 pb-10 sm:px-6">
        <section className="rounded-card border border-border bg-card p-5 shadow-card sm:p-6">
          <span
            aria-hidden
            className={
              ack.isSuccess
                ? 'flex size-12 items-center justify-center rounded-full bg-success-soft text-success'
                : 'flex size-12 items-center justify-center rounded-full bg-primary-soft text-primary'
            }
          >
            {ack.isSuccess ? <CircleCheck className="size-6" /> : <ClipboardCheck className="size-6" />}
          </span>
          <h1 className="mt-4 text-[24px] leading-tight font-semibold tracking-tight">Your instructions changed</h1>
          <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">
            Your planner approved a new plan for today. Press the button to tell them you got it.
          </p>
          <div className="mt-6">
            {!token ? (
              <p
                role="alert"
                className="flex items-start gap-2.5 rounded-lg border border-danger/30 bg-danger-soft p-4 text-[15px] text-danger"
              >
                <CircleAlert aria-hidden className="mt-0.5 size-5 shrink-0" />
                <span>This link is not complete or is an old link. Ask your planner for a new one.</span>
              </p>
            ) : ack.isSuccess ? (
              <p
                role="status"
                className="flex items-start gap-2.5 rounded-lg border border-success/30 bg-success-soft p-4 text-[15px] text-success"
              >
                <CircleCheck aria-hidden className="mt-0.5 size-5 shrink-0" />
                <span>
                  Thank you. Your planner can see you confirmed at{' '}
                  {new Date(ack.data.at).toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                  .
                </span>
              </p>
            ) : (
              <Button
                size="lg"
                className="h-14 w-full rounded-xl text-[17px]"
                disabled={ack.isPending}
                onClick={() => ack.mutate()}
              >
                {ack.isPending ? 'Sending…' : 'I got it'}
              </Button>
            )}
          </div>
          {ack.isError && (
            <p
              role="alert"
              className="mt-4 flex items-start gap-2.5 rounded-lg border border-danger/30 bg-danger-soft p-4 text-[15px] text-danger"
            >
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
        </section>
        {token && !ack.isSuccess && (
          <p className="px-1 text-center text-[13px] text-muted-foreground">
            Opening this page records nothing. Only the button tells your planner.
          </p>
        )}
      </main>
    </div>
  )
}
