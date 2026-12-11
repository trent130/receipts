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
