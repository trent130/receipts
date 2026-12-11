import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { claimsById, recap } from '../test/fixtures'
import { RecapView } from './RecapView'

describe('RecapView', () => {
  it('shows every section with its text and evidence chip', () => {
    render(<RecapView recap={recap} claims={claimsById} onChipClick={() => undefined} />)
    expect(screen.getByRole('heading', { name: /half-time recap/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'numbers' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'turning point' })).toBeInTheDocument()
    expect(screen.getAllByTestId('evidence-chip')).toHaveLength(2)
  })

  it('renders a full-time recap and offers both kinds', async () => {
    const onSelectKind = vi.fn()
    const fullTime = { ...recap, kind: 'full_time' as const, recap_id: 'rc_9000001' }
    render(
      <RecapView
        recap={fullTime}
        claims={claimsById}
        onChipClick={() => undefined}
        selectedKind="full_time"
        onSelectKind={onSelectKind}
      />,
    )
    expect(screen.getByRole('heading', { name: /full-time recap/i })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Full-time' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', 'recap-tab-full_time')
    await userEvent.click(screen.getByRole('tab', { name: 'Half-time' }))
    expect(onSelectKind).toHaveBeenCalledWith('half_time')
  })

  it('passes claim and event ids to the panel', async () => {
    const onChipClick = vi.fn()
    render(<RecapView recap={recap} claims={claimsById} onChipClick={onChipClick} />)
    await userEvent.click(screen.getAllByTestId('evidence-chip')[1])
    expect(onChipClick).toHaveBeenCalledWith(['cl_0000002', 'cl_0000005'], ['ev_0000006', 'ev_0000007', 'ev_0000008'])
  })

  it('has an empty state', () => {
    render(<RecapView recap={null} claims={claimsById} onChipClick={() => undefined} />)
    expect(screen.getByText(/no recap yet/i)).toBeInTheDocument()
  })
})
