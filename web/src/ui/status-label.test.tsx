import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusLabel, type Status } from './status-label'

describe('StatusLabel', () => {
  it.each<[Status, string]>([
    ['disrupted', 'Disrupted'],
    ['at-risk', 'At risk'],
    ['recovered', 'Recovered'],
    ['neutral', 'Unaffected'],
    ['info', 'Info'],
  ])('renders %s with text and an icon, not colour alone', (status, text) => {
    const { container } = render(<StatusLabel status={status} />)
    expect(screen.getByText(text)).toBeInTheDocument()
    expect(container.querySelector('svg')).not.toBeNull()
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
  })

  it('accepts custom text while keeping the status icon', () => {
    const { container } = render(<StatusLabel status="neutral">Cancelled</StatusLabel>)
    expect(screen.getByText('Cancelled')).toBeInTheDocument()
    expect(screen.queryByText('Unaffected')).not.toBeInTheDocument()
    expect(container.querySelector('[data-status="neutral"] svg')).not.toBeNull()
  })
})
