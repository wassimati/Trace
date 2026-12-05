import { useQueryClient } from '@tanstack/react-query'
import { FlaskConical } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { NEXT_KEY } from '@/app/RequireSignIn'
import { SAMPLE, startPractice } from '@/api/practice'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'

const INPUT = 'h-9 rounded-md border border-input bg-background px-3 text-sm font-normal'

/**
 * Practice sign-in and sign-up (TEN-01): the fields are already filled in with sample data, so a
 * visitor can click once and see how accounts and teams work. Nothing is sent anywhere.
 */
export function PracticeSignIn() {
  useDocumentTitle('Try accounts with sample data')
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'signin' | 'signup'>('signin')
  const [name, setName] = useState<string>(SAMPLE.me.name)
  const [email, setEmail] = useState<string>(SAMPLE.me.email)
  const [password, setPassword] = useState<string>(SAMPLE.password)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    startPractice(tab === 'signup' ? name : SAMPLE.me.name)
    void queryClient.resetQueries({ queryKey: ['v2'] })
    const next = sessionStorage.getItem(NEXT_KEY)
    sessionStorage.removeItem(NEXT_KEY)
    navigate(next ?? '/account')
  }

  return (
    <div className="mx-auto max-w-md space-y-6 px-6 py-10">
      <p
        role="status"
        className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-warning"
      >
        <FlaskConical className="mt-0.5 size-4 shrink-0" aria-hidden />
        Practice: everything is already filled in with sample data. Just click the button. No real account is made.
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
        <form onSubmit={submit} className="space-y-4 p-6">
          <h1 className="text-2xl font-semibold tracking-tight">
            {tab === 'signin' ? 'Sign in to TRACE' : 'Create your TRACE account'}
          </h1>
          {tab === 'signup' && (
            <label className="flex flex-col gap-1 text-sm font-medium">
              Your name
              <input value={name} onChange={(e) => setName(e.target.value)} className={INPUT} />
            </label>
          )}
          <label className="flex flex-col gap-1 text-sm font-medium">
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className={INPUT} />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium">
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className={INPUT} />
          </label>
          <Button type="submit" className="w-full">
            {tab === 'signin' ? 'Sign in' : 'Sign up'}
          </Button>
        </form>
      </div>
    </div>
  )
}
