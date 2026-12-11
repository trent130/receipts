import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { events } from '../test/fixtures'
import { Timeline } from './Timeline'

const duration = 2_820_000

describe('Timeline', () => {
  it('marks playable events on the match clock', () => {
    render(<Timeline events={events} durationMs={duration} clockMs={0} />)
    expect(screen.getByTestId('timeline-event-ev_0000004')).toBeInTheDocument()
    expect(screen.getByTestId('timeline-event-ev_0000015')).toBeInTheDocument()
    // metadata and period boundaries are not timeline moments
    expect(screen.queryByTestId('timeline-event-ev_0000001')).not.toBeInTheDocument()
    expect(screen.queryByTestId('timeline-event-ev_0000002')).not.toBeInTheDocument()
  })

  it('highlights only cited events', () => {
    render(
      <Timeline
        events={events}
        durationMs={duration}
        clockMs={8000}
        highlightEventIds={['ev_0000006', 'ev_0000008']}
      />,
    )
    expect(screen.getByTestId('timeline-event-ev_0000006')).toHaveAttribute('data-highlighted', 'true')
    expect(screen.getByTestId('timeline-event-ev_0000008')).toHaveAttribute('data-highlighted', 'true')
    expect(screen.getByTestId('timeline-event-ev_0000007')).toHaveAttribute('data-highlighted', 'false')
    expect(screen.getByTestId('timeline-cited')).toHaveTextContent('ev_0000006, ev_0000008')
  })

  it('positions the playhead by the match clock', () => {
    render(<Timeline events={events} durationMs={duration} clockMs={duration / 2} />)
    expect(screen.getByTestId('timeline-playhead')).toHaveStyle({ left: '50%' })
  })

  it('seeks when a marker is clicked', async () => {
    const onSeek = vi.fn()
    render(<Timeline events={events} durationMs={duration} clockMs={0} onSeek={onSeek} />)
    await userEvent.click(screen.getByTestId('timeline-event-ev_0000006'))
    expect(onSeek).toHaveBeenCalledWith(5000)
  })
})
