import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, FlaskConical, LogIn, ShieldCheck, Stamp, Wrench, type LucideIcon } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { NEXT_KEY } from '@/app/RequireSignIn'
import { ApiRequestError } from '@/api/client'
import { isPractice, practiceUserId, PRACTICE_PEOPLE, SAMPLE, startPractice, startPracticeAs } from '@/api/practice'
import { getMe, LOGIN_URL } from '@/api/v2'
import { Button, buttonVariants } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ME_KEY } from './keys'
import { ROLE_PRESETS } from './roles'
import { qk } from '@/api/queryKeys'

const INPUT =
  'h-10 rounded-lg border border-input bg-card px-3 text-[13px] font-normal focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none'

const ROLE_ICON: Record<string, LucideIcon> = {
  Admin: ShieldCheck,
  Planner: Wrench,
  Approver: Stamp,
  Viewer: Eye,
}
const ADMIN_TEXT = 'Creates the organization, adds people by their user ID and chooses what each one may do.'

function roleText(role: string): string {
  return role === 'Admin' ? ADMIN_TEXT : (ROLE_PRESETS.find((r) => r.name === role)?.description ?? '')
}

/**
 * Sign-in page (TEN-01), the way into the app. With a company account when the server has
 * sign-in switched on; otherwise (and always, for practice) as one of four sample people (admin,
 * planner, approver, viewer) to see how the app differs by role, or sign up with filled-in
 * sample data. Switching person keeps the practice team made so far; nothing is sent anywhere.
 */
export function PracticeSignIn() {
  useDocumentTitle('Sign in')
  const nav = useLocation().state as {
    signInFirst?: boolean
    back?: string
  } | null
  const signInFirst = nav?.signInFirst === true
  // the real account, if any: 401 = sign-in available, 503 = not switched on here
  const real = useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => getMe({ signal }),
    retry: false,
    enabled: !isPractice(),
  })
  const realStatus = real.error instanceof ApiRequestError ? real.error.status : null
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'signin' | 'signup'>('signin')
  const [name, setName] = useState<string>(SAMPLE.me.name)
  const [email, setEmail] = useState<string>(SAMPLE.me.email)
  const [password, setPassword] = useState<string>(SAMPLE.password)

  const signedInAs = practiceUserId()

  const enter = () => {
    void queryClient.resetQueries({ queryKey: qk.v2.all })
    const next = sessionStorage.getItem(NEXT_KEY)
    sessionStorage.removeItem(NEXT_KEY)
    navigate(next ?? nav?.back ?? '/overview')
  }
  const signUp = (e: FormEvent) => {
    e.preventDefault()
    startPractice(name)
    enter()
  }
  const signInAs = (userId: string) => {
    startPracticeAs(userId)
    enter()
  }

  if (!isPractice() && real.isSuccess) return <Navigate to="/overview" replace />

  return (
    <div className="mx-auto w-full max-w-[480px] space-y-4 px-4 py-8 sm:py-12">
      {signInFirst && (
        <p role="status" className="rounded-lg border border-border bg-card px-4 py-3 text-[13px] shadow-card">
          Sign in first to use TRACE.
        </p>
      )}
      <div className="overflow-hidden rounded-card border border-border bg-card shadow-card">
        {realStatus === 401 && (
          <section aria-labelledby="company-h" className="border-b border-border p-6">
            <h2 id="company-h" className="text-[17px] font-semibold">
              Your company account
            </h2>
            <p className="mt-1 text-[13px] text-muted-foreground">Sign in with the account your company gave you.</p>
            <a href={LOGIN_URL} className={cn(buttonVariants(), 'mt-4 h-10 w-full')}>
              <LogIn aria-hidden /> Sign in with your company account
            </a>
            <p aria-hidden className="mt-5 flex items-center gap-3 text-[12px] text-subtle-foreground">
              <span className="h-px flex-1 bg-border" />
              or practice with sample people
              <span className="h-px flex-1 bg-border" />
            </p>
          </section>
        )}
        {realStatus === 503 && (
          <p className="border-b border-border px-6 py-3 text-[13px] text-muted-foreground">
            Company accounts are not switched on here yet, so sign in as a sample person below.
          </p>
        )}
        <div className="p-2">
          <div
            role="tablist"
            aria-label="Sign in or sign up"
            className="grid grid-cols-2 gap-1 rounded-lg bg-surface-2 p-1"
          >
            {(
              [
                ['signin', 'Sign in'],
                ['signup', 'Sign up'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                role="tab"
                type="button"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={cn(
                  'h-9 rounded-md text-[13px] font-medium transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                  tab === id ? 'bg-card text-foreground shadow-card' : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <p
          role="status"
          className="mx-6 mt-3 flex items-start gap-2 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2.5 text-[12px] text-warning"
        >
          <FlaskConical className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          Practice with sample people. No real account is made and nothing leaves this browser tab.
        </p>
        {tab === 'signin' ? (
          <div className="space-y-4 px-6 pt-4 pb-6">
            <div>
              <h1 className="text-[22px] leading-tight font-semibold tracking-tight">Sign in to TRACE</h1>
              <p className="mt-1.5 text-[13px] text-muted-foreground">
                Choose who you want to be. Each role sees a different app. Start with Dana: she creates the team and
                adds the others. Then switch person to see what they see.
              </p>
            </div>
            <ul className="space-y-2">
              {PRACTICE_PEOPLE.map((person) => {
                const Icon = ROLE_ICON[person.role] ?? Eye
                const now = person.user_id === signedInAs
                return (
                  <li key={person.user_id}>
                    <button
                      type="button"
                      onClick={() => signInAs(person.user_id)}
                      className={cn(
                        'flex min-h-11 w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors hover:border-primary-border hover:bg-primary-soft/50 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                        now ? 'border-primary-border bg-primary-soft/40' : 'border-border',
                      )}
                    >
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
                        <Icon aria-hidden className="size-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-2 text-[13px] font-medium">
                          Sign in as {person.name}
                          <span className="rounded-full border border-border bg-surface-2 px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                            {person.role}
                          </span>
                          {now && <span className="text-[12px] text-primary">(signed in now)</span>}
                        </span>
                        <span className="mt-0.5 block text-[12px] text-muted-foreground">{roleText(person.role)}</span>
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        ) : (
          <form onSubmit={signUp} className="space-y-4 px-6 pt-4 pb-6">
            <div>
              <h1 className="text-[22px] leading-tight font-semibold tracking-tight">Create your TRACE account</h1>
              <p className="mt-1.5 text-[13px] text-muted-foreground">
                You start as the admin of a new, empty practice team.
              </p>
            </div>
            <label className="flex flex-col gap-1 text-[13px] font-medium">
              Your name
              <input value={name} onChange={(e) => setName(e.target.value)} className={INPUT} />
            </label>
            <label className="flex flex-col gap-1 text-[13px] font-medium">
              Email
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className={INPUT} />
            </label>
            <label className="flex flex-col gap-1 text-[13px] font-medium">
              Password
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className={INPUT} />
            </label>
            <Button type="submit" className="h-10 w-full">
              Sign up
            </Button>
          </form>
        )}
      </div>
    </div>
  )
}
