import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { EmptyState, ErrorState, LoadingState } from './states'

describe('ErrorState', () => {
  it('announces the error with its message and API code', () => {
    render(<ErrorState title="Run failed" message="The engine rejected the request." code="NOT_IMPLEMENTED" />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Run failed')
    expect(alert).toHaveTextContent('The engine rejected the request.')
    expect(screen.getByText('NOT_IMPLEMENTED')).toHaveClass('font-mono')
  })

  it('has no retry button unless a handler is given', () => {
    render(<ErrorState message="Backend unreachable" />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('calls onRetry when the retry button is pressed', async () => {
    const onRetry = vi.fn()
    render(<ErrorState message="Backend unreachable" onRetry={onRetry} />)
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })
})

describe('LoadingState and EmptyState', () => {
  it('exposes loading as a polite live status', () => {
    render(<LoadingState label="Loading world…" />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading world…')
  })

  it('renders an empty title and description', () => {
    render(<EmptyState title="No run yet" description="Start a run to see events." />)
    expect(screen.getByText('No run yet')).toBeInTheDocument()
    expect(screen.getByText('Start a run to see events.')).toBeInTheDocument()
  })
})
