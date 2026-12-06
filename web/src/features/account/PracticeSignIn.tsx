import { useQueryClient } from '@tanstack/react-query'
import { Eye, FlaskConical, ShieldCheck, Stamp, Wrench, type LucideIcon } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { NEXT_KEY } from '@/app/RequireSignIn'
import { practiceUserId, PRACTICE_PEOPLE, SAMPLE, startPractice, startPracticeAs } from '@/api/practice'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ROLE_PRESETS } from './roles'

const INPUT = 'h-9 rounded-md border border-input bg-background px-3 text-sm font-normal'

const ROLE_ICON: Record<string, LucideIcon> = { Admin: ShieldCheck, Planner: Wrench, Approver: Stamp, Viewer: Eye }
const ADMIN_TEXT = 'Creates the organization, adds people by their user ID and chooses what each one may do.'

function roleText(role: string): string {
  return role === 'Admin' ? ADMIN_TEXT : (ROLE_PRESETS.find((r) => r.name === role)?.description ?? '')
}

/**
 * Practice sign-in and sign-up (TEN-01): sign in as one of four sample people (admin, planner,
 * approver, viewer) to see how the app differs by role, or sign up with filled-in sample data.
 * Switching person keeps the team made so far. Nothing is sent anywhere.
 */
export function PracticeSignIn() {
  useDocumentTitle('Try accounts with sample data')
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'signin' | 'signup'>('signin')
  const [name, setName] = useState<string>(SAMPLE.me.name)
  const [email, setEmail] = useState<string>(SAMPLE.me.email)
  const [password, setPassword] = useState<string>(SAMPLE.password)

  const signedInAs = practiceUserId()

  const enter = () => {
    void queryClient.resetQueries({ queryKey: ['v2'] })
    const next = sessionStorage.getItem(NEXT_KEY)
    sessionStorage.removeItem(NEXT_KEY)
    navigate(next ?? '/account')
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

  return (
    <div className="mx-auto max-w-xl space-y-6 px-6 py-10">
      <p
        role="status"
        className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-warning"
      >
        <FlaskConical className="mt-0.5 size-4 shrink-0" aria-hidden />
        Practice with sample people. No real account is made and nothing leaves this browser tab.
      </p>
      <div className="rounded-md border border-border-strong bg-card">
        <div role="tablist" aria-label="Sign in or sign up" className="grid grid-cols-2 border-b border-border-strong">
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
                'py-3 text-sm font-medium',
                tab === id ? 'border-b-2 border-primary text-foreground' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {label}
            </button>
          ))}
        </div>
        {tab === 'signin' ? (
          <div className="space-y-4 p-6">
            <h1 className="text-2xl font-semibold tracking-tight">Sign in to TRACE</h1>
            <p className="text-sm text-muted-foreground">
              Choose who you want to be. Each role sees a different app. Start with Dana: she creates the team and adds
              the others. Then switch person to see what they see.
            </p>
            <ul className="space-y-2">
              {PRACTICE_PEOPLE.map((person) => {
                const Icon = ROLE_ICON[person.role] ?? Eye
                const now = person.user_id === signedInAs
                return (
                  <li key={person.user_id}>
                    <button
                      type="button"
                      onClick={() => signInAs(person.user_id)}
                      className="flex w-full items-start gap-3 rounded-lg border border-border p-3 text-left hover:border-primary hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    >
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-sage-light text-foreground">
                        <Icon aria-hidden className="size-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-2 font-medium">
                          Sign in as {person.name}
                          <span className="rounded-full bg-muted px-2 py-0.5 text-xs">{person.role}</span>
                          {now && <span className="text-xs text-muted-foreground">(signed in now)</span>}
                        </span>
                        <span className="mt-0.5 block text-sm text-muted-foreground">{roleText(person.role)}</span>
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        ) : (
          <form onSubmit={signUp} className="space-y-4 p-6">
            <h1 className="text-2xl font-semibold tracking-tight">Create your TRACE account</h1>
            <p className="text-sm text-muted-foreground">You start as the admin of a new, empty practice team.</p>
            <label className="flex flex-col gap-1 text-sm font-medium">
              Your name
              <input value={name} onChange={(e) => setName(e.target.value)} className={INPUT} />
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium">
              Email
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className={INPUT} />
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium">
              Password
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className={INPUT} />
            </label>
            <Button type="submit" className="w-full">
              Sign up
            </Button>
          </form>
        )}
      </div>
    </div>
  )
}
