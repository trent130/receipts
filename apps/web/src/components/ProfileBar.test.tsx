import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { profiles, roster, teams } from '../test/fixtures'
import { ProfileBar } from './ProfileBar'

describe('ProfileBar', () => {
  it('shows the current profile and demo badge', () => {
    render(
      <ProfileBar current={profiles[0]} teams={teams} roster={roster} demoMode onChange={() => undefined} />,
    )
    expect(screen.getByTestId('current-profile')).toHaveTextContent('prof_analyst_en')
    expect(screen.getByText('demo mode')).toBeInTheDocument()
  })

  it('emits the full preference set when one control changes', async () => {
    const onChange = vi.fn()
    render(<ProfileBar current={profiles[0]} teams={teams} roster={roster} demoMode={false} onChange={onChange} />)
    await userEvent.selectOptions(screen.getByLabelText('Language'), 'sw')
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({
        mode: 'analyst',
        lang: 'sw',
        density: 'rich',
        favorite_team_ids: ['t_ald'],
        focus: { kind: 'metric', metric: 'pressure_index' },
      }),
    )
  })

  it('switches focus between whole match, player and metric', async () => {
    const onChange = vi.fn()
    render(<ProfileBar current={profiles[0]} teams={teams} roster={roster} demoMode onChange={onChange} />)
    await userEvent.selectOptions(screen.getByLabelText('Focus'), 'none')
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ focus: { kind: 'none' } }))
    await userEvent.selectOptions(screen.getByLabelText('Focus'), 'player:p_110')
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ focus: { kind: 'player', player_id: 'p_110' } }))
  })

  it('falls back to sensible defaults without a profile', () => {
    render(<ProfileBar current={null} teams={teams} roster={roster} demoMode={false} onChange={() => undefined} />)
    expect(screen.getByTestId('current-profile')).toHaveTextContent('no profile')
    expect(screen.getByLabelText('Mode')).toHaveValue('analyst')
  })
})
