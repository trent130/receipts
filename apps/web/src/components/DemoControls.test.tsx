import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { claims, fakeInjection } from '../test/fixtures'
import type { DemoOperator } from '../types/app'
import { DemoControls } from './DemoControls'

const operators: DemoOperator[] = [
  { operator: 'perturb_value', failure_code: 'wrong_value', assertion_kinds: ['metric_value'] },
  { operator: 'shift_window', failure_code: 'wrong_time_window', assertion_kinds: ['event_occurred'] },
]

describe('DemoControls', () => {
  it('explains when demo mode is off', () => {
    render(<DemoControls demoMode={false} candidates={claims} operators={operators} injection={null} onInject={() => undefined} />)
    expect(screen.getByText(/demo mode is off/i)).toBeInTheDocument()
  })

  it('injects the selected claim and operator', async () => {
    const onInject = vi.fn()
    render(<DemoControls demoMode candidates={claims} operators={operators} injection={null} onInject={onInject} />)
    await userEvent.selectOptions(screen.getByLabelText('Claim'), 'cl_0000002')
    await userEvent.selectOptions(screen.getByLabelText('Operator'), 'shift_window')
    await userEvent.click(screen.getByRole('button', { name: 'Inject a bad claim' }))
    expect(onInject).toHaveBeenCalledWith({ claim_id: 'cl_0000002', operator: 'shift_window' })
  })

  it('injects the most recent claim by default', async () => {
    const onInject = vi.fn()
    render(<DemoControls demoMode candidates={claims} operators={operators} injection={null} onInject={onInject} />)
    await userEvent.click(screen.getByRole('button', { name: 'Inject a bad claim' }))
    expect(onInject).toHaveBeenCalledWith({ claim_id: undefined, operator: undefined })
  })

  it('shows rejection, hint, rewrite and re-verification', () => {
    const injection = fakeInjection()
    render(<DemoControls demoMode candidates={claims} operators={operators} injection={injection} onInject={() => undefined} />)
    expect(screen.getByTestId('injection-corrupted')).toHaveTextContent('0.36')
    expect(screen.getByTestId('injection-rejection')).toHaveTextContent('rejected')
    expect(screen.getByTestId('injection-rejection')).toHaveTextContent('wrong_value')
    expect(screen.getByTestId('injection-hint')).toHaveTextContent('Use the recomputed value.')
    expect(screen.getByTestId('injection-rewritten')).toHaveTextContent('Northgate')
    expect(screen.getByTestId('injection-verification')).toHaveTextContent('verified')
    expect(screen.getByTestId('injection-not-shown')).toHaveTextContent('never shown')
  })
})
