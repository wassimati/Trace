import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { Details } from './details'
import { InfoTip } from './info-tip'
import { PageHeader } from './page-header'
import { Stat } from './stat'
import { Tabs, TabsContent, TabsList, TabsTrigger } from './tabs'

describe('shared UI (redesign phase 1)', () => {
  it('PageHeader: one h1 and at most one sentence', () => {
    render(<PageHeader title="Incident" lead="What happened?" actions={<button>Go</button>} />)
    expect(screen.getByRole('heading', { level: 1, name: 'Incident' })).toBeInTheDocument()
    expect(screen.getByText('What happened?')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Go' })).toBeInTheDocument()
  })

  it('InfoTip: hidden until asked for, then readable', async () => {
    render(<InfoTip label="AI ideas">The engine checks every idea.</InfoTip>)
    expect(screen.queryByText('The engine checks every idea.')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'About AI ideas' }))
    expect(screen.getByText('The engine checks every idea.')).toBeInTheDocument()
  })

  it('Details: closed by default, opens on click', async () => {
    render(<Details summary="Full table">table here</Details>)
    const trigger = screen.getByRole('button', { name: 'Full table' })
    expect(trigger).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('table here')).not.toBeInTheDocument()
    await userEvent.click(trigger)
    expect(trigger).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('table here')).toBeInTheDocument()
  })

  it('Tabs: one panel at a time, arrow keys move between tabs', async () => {
    render(
      <Tabs defaultValue="graph">
        <TabsList aria-label="Details">
          <TabsTrigger value="graph">Graph</TabsTrigger>
          <TabsTrigger value="timeline">Timeline</TabsTrigger>
        </TabsList>
        <TabsContent value="graph">graph panel</TabsContent>
        <TabsContent value="timeline">timeline panel</TabsContent>
      </Tabs>,
    )
    expect(screen.getByRole('tabpanel')).toHaveTextContent('graph panel')
    await userEvent.click(screen.getByRole('tab', { name: 'Graph' }))
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'Timeline' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('timeline panel')
  })

  it('Stat: label and value', () => {
    render(<Stat label="Cost" value="€65.00" tone="good" note="vs €166.00" />)
    expect(screen.getByText('Cost')).toBeInTheDocument()
    expect(screen.getByText('€65.00')).toHaveClass('text-success')
  })
})
