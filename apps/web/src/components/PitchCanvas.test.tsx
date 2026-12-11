import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { events, roster, teams } from '../test/fixtures'
import { framesFromEvents } from '../lib/tracking'
import { PitchCanvas } from './PitchCanvas'

const frames = framesFromEvents(events)

describe('PitchCanvas', () => {
  it('draws tracked players and the ball at the clock', () => {
    render(<PitchCanvas frames={frames} clockMs={8000} teams={teams} roster={roster} />)
    expect(screen.getByTestId('player-p_205')).toBeInTheDocument()
    expect(screen.getByTestId('player-p_207')).toBeInTheDocument()
    const ball = screen.getByTestId('ball')
    expect(ball).toHaveAttribute('data-x', '73.00')
    expect(ball).toHaveAttribute('data-y', '41.00')
  })

  it('interpolates player positions between frames', () => {
    const { rerender } = render(<PitchCanvas frames={frames} clockMs={8000} teams={teams} roster={roster} />)
    const before = screen.getByTestId('player-p_205').querySelector('circle')!.getAttribute('cx')
    rerender(<PitchCanvas frames={frames} clockMs={8100} teams={teams} roster={roster} />)
    const middle = screen.getByTestId('player-p_205').querySelector('circle')!.getAttribute('cx')
    rerender(<PitchCanvas frames={frames} clockMs={8200} teams={teams} roster={roster} />)
    const after = screen.getByTestId('player-p_205').querySelector('circle')!.getAttribute('cx')
    expect(Number(before)).toBeGreaterThan(Number(middle))
    expect(Number(middle)).toBeGreaterThan(Number(after))
  })

  it('has a text alternative for the pitch', () => {
    render(<PitchCanvas frames={frames} clockMs={8000} teams={teams} roster={roster} />)
    const svg = screen.getByTestId('pitch')
    expect(svg).toHaveAccessibleName('Pitch replay')
    expect(screen.getByLabelText('Player positions').querySelectorAll('li')).toHaveLength(3)
  })

  it('highlights cited event locations', () => {
    const locations = new Map([['ev_0000006', { x: 73, y: 41 }]])
    render(
      <PitchCanvas
        frames={frames}
        clockMs={8000}
        teams={teams}
        roster={roster}
        highlightEventIds={['ev_0000006', 'ev_missing']}
        eventLocations={locations}
      />,
    )
    expect(screen.getAllByTestId('pitch-highlight')).toHaveLength(1)
  })

  it('marks the focused player', () => {
    render(<PitchCanvas frames={frames} clockMs={8000} teams={teams} roster={roster} focusPlayerIds={['p_205']} />)
    expect(screen.getByTestId('player-p_205')).toHaveClass('focused')
    expect(screen.getByTestId('player-p_207')).not.toHaveClass('focused')
  })
})
