import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { matchState, teams } from '../test/fixtures'
import { Scoreboard } from './Scoreboard'

describe('Scoreboard', () => {
  it('shows both teams, the score, the clock and the period', () => {
    render(
      <Scoreboard teams={teams} score={matchState.score} clockMs={20_500} period={1} status={matchState.status} />,
    )
    expect(screen.getByTestId('score-home')).toHaveTextContent('1')
    expect(screen.getByTestId('score-away')).toHaveTextContent('0')
    expect(screen.getByTestId('clock')).toHaveTextContent('00:20')
    expect(screen.getByTestId('scoreboard')).toHaveTextContent('1st half')
    expect(screen.getByTestId('scoreboard')).toHaveTextContent('half_time')
    expect(screen.getByText('NGT')).toBeInTheDocument()
    expect(screen.getByText('ALD')).toBeInTheDocument()
  })

  it('shows zeros for teams without a score entry', () => {
    render(<Scoreboard teams={teams} score={[]} clockMs={0} period={2} status="live" />)
    expect(screen.getByTestId('score-home')).toHaveTextContent('0')
    expect(screen.getByTestId('score-away')).toHaveTextContent('0')
    expect(screen.getByTestId('scoreboard')).toHaveTextContent('2nd half')
  })
})
