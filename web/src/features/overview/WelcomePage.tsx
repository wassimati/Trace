import { ArrowRight, BadgeCheck, Bot, FileCheck2, Scale, TriangleAlert, Waypoints, type LucideIcon } from 'lucide-react'
import { Link } from 'react-router'
import { isPractice } from '@/api/practice'
import { buttonVariants } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

const STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: TriangleAlert,
    title: 'Report the breakdown',
    text: 'Say which truck stopped, where and for how long.',
  },
  {
    icon: Waypoints,
    title: 'See the impact',
    text: 'Which deliveries arrive late or not at all, and what that costs.',
  },
  {
    icon: Scale,
    title: 'Compare the plans',
    text: 'TRACE tries several fixes in a simulation and recommends one.',
  },
  {
    icon: FileCheck2,
    title: 'Approve with proof',
    text: 'Every number shows where it comes from, so you can check it.',
  },
]

const PROMISES: { icon: LucideIcon; text: string }[] = [
  {
    icon: BadgeCheck,
    text: 'Every figure says whether it was computed by the simulation or is sample data.',
  },
  {
    icon: Bot,
    text: 'The AI only suggests plans. The simulation checks each one before you see it.',
  },
]

/**
 * Welcome page (Aya 1): what TRACE is, in plain words, and one way in: "Get started" leads to
 * sign-in. The app itself needs an account (practice accounts count). No figures here: numbers
 * are shown only inside the app, with their origin.
 */
export function WelcomePage() {
  useDocumentTitle('Welcome')
  const signedIn = isPractice()
  return (
    <div className="mx-auto max-w-6xl px-4 sm:px-6">
      <section aria-labelledby="hero-h" className="py-12 sm:py-16 lg:py-24">
        <p className="inline-flex items-center gap-2 rounded-full border border-primary-border bg-primary-soft px-3 py-1 text-[12px] font-medium text-primary">
          <span aria-hidden className="size-1.5 rounded-full bg-primary" />
          Delivery disruption, handled
        </p>
        <h1
          id="hero-h"
          className="mt-5 max-w-3xl text-[34px] leading-[1.1] font-semibold tracking-tight text-foreground sm:text-5xl"
        >
          When a delivery truck breaks down, TRACE helps you decide what to do.
        </h1>
        <p className="mt-5 max-w-2xl text-base text-muted-foreground sm:text-lg">
          It shows what the breakdown will cost, tries several fixes in a simulation, and recommends the best fix it
          checked, with proof you can follow.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <Link
            to={signedIn ? '/overview' : '/signin'}
            className={buttonVariants({ size: 'lg', className: 'h-11 px-5' })}
          >
            {signedIn ? 'Continue to TRACE' : 'Get started'} <ArrowRight aria-hidden />
          </Link>
          <p className="text-[13px] text-muted-foreground">
            {signedIn ? 'You are signed in.' : 'You sign in first. No account? Use a sample person.'}
          </p>
        </div>
      </section>

      <section aria-labelledby="how-h" className="pb-12 sm:pb-16">
        <h2 id="how-h" className="text-[17px] font-semibold">
          How it works
        </h2>
        <ol className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="rounded-card border border-border bg-card p-5 shadow-card">
              <span className="flex size-10 items-center justify-center rounded-lg bg-primary-soft text-primary">
                <Icon aria-hidden className="size-5" />
              </span>
              <p className="figure mt-4 text-[12px] font-medium text-muted-foreground">Step {i + 1}</p>
              <h3 className="mt-1 text-[15px] font-semibold">{title}</h3>
              <p className="mt-1 text-[13px] text-muted-foreground">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section
        aria-labelledby="honest-h"
        className="mb-12 rounded-card bg-graphite p-6 text-on-graphite sm:mb-16 sm:p-8"
      >
        <h2 id="honest-h" className="text-[17px] font-semibold">
          Honest by design
        </h2>
        <ul className="mt-4 grid gap-4 md:grid-cols-2">
          {PROMISES.map(({ icon: Icon, text }) => (
            <li key={text} className="flex items-start gap-3 text-[13px] text-on-graphite-muted">
              <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-sage-light" />
              {text}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
