import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { claim, verdictFor } from '../test/fixtures'
import type { ClaimDetail } from '../types/app'
import { ClaimPanel } from './ClaimPanel'

function detail(overrides: Partial<ClaimDetail> = {}): ClaimDetail {
  return {
    claim: claim('cl_0000001'),
    latest_verdict: verdictFor('cl_0000001'),
    verdict_history: [verdictFor('cl_0000001')],
    verifier_version: '0.1.0',
    recomputed_value: 0.31,
    verified: true,
    usable: true,
    lineage: [],
    ...overrides,
  }
}

describe('ClaimPanel', () => {
  it('renders the assertion in words, verdict, verifier version and recomputed value', () => {
    render(<ClaimPanel detail={detail()} onClose={() => undefined} />)
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByTestId('claim-assertion')).toHaveTextContent('team t_ngt xg approx 0.31 ±0.005')
    expect(screen.getByTestId('claim-verdict')).toHaveTextContent('verified')
    expect(screen.getByTestId('claim-verdict')).toHaveTextContent('verifier v0.1.0')
    expect(screen.getByTestId('recomputed-value')).toHaveTextContent('0.31')
    expect(screen.getByText('assertion numeric match')).toBeInTheDocument()
  })

  it('lists evidence ids', () => {
    render(<ClaimPanel detail={detail()} onClose={() => undefined} />)
    const evidence = screen.getByTestId('claim-evidence')
    expect(evidence).toHaveTextContent('ev_0000015')
    expect(evidence).toHaveTextContent('snap_0000001')
  })

  it('shows lineage and rewrite history', () => {
    const original = claim('cl_0000004')
    render(
      <ClaimPanel
        detail={detail({
          claim: original,
          verified: false,
          usable: false,
          recomputed_value: null,
          latest_verdict: verdictFor('cl_0000004'),
          verdict_history: [verdictFor('cl_0000004'), verdictFor('cl_0000005')],
          lineage: [
            { claim_id: 'cl_0000005', relation: 'superseded_by', claim: claim('cl_0000005'), verified: true },
          ],
        })}
        onClose={() => undefined}
      />,
    )
    expect(screen.getByText('not verified')).toBeInTheDocument()
    expect(screen.getByTestId('claim-lineage')).toHaveTextContent('superseded by')
    expect(screen.getByTestId('claim-lineage')).toHaveTextContent('cl_0000005')
    expect(screen.getByText(/attempt 2/)).toBeInTheDocument()
  })

  it('says a claim without a verdict is never shown', () => {
    render(
      <ClaimPanel
        detail={detail({ latest_verdict: null, verifier_version: null, recomputed_value: null, verified: false, usable: false })}
        onClose={() => undefined}
      />,
    )
    expect(screen.getByText(/never shown/i)).toBeInTheDocument()
  })

  it('closes with the button and with Escape', async () => {
    const onClose = vi.fn()
    render(<ClaimPanel detail={detail()} onClose={onClose} />)
    await userEvent.click(screen.getByRole('button', { name: 'Close evidence panel' }))
    fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('renders nothing without a detail', () => {
    const { container } = render(<ClaimPanel detail={null} onClose={() => undefined} />)
    expect(container).toBeEmptyDOMElement()
  })
})
