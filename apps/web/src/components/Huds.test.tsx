import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { HudCounters, LatencyStats } from '../types/app'
import { LatencyHud, TransparencyHud } from './Huds'

const counters: HudCounters = {
  claims_verified: 4,
  claims_rejected: 1,
  claims_rewritten: 1,
  claims_shown: 2,
  overlays_shown: 4,
  unverified_shown: 0,
  unverified_shown_claim_ids: [],
}

const latency: LatencyStats = {
  count: 4,
  p50_ms: 430,
  p95_ms: 950,
  last_ms: 430,
  stages_p50_ms: { interpret: 30, explain: 150, verify: 150, render: 15 },
}

describe('TransparencyHud', () => {
  it('shows the counters with unverified shown at zero', () => {
    render(<TransparencyHud counters={counters} />)
    expect(screen.getByTestId('claims-verified')).toHaveTextContent('4')
    expect(screen.getByTestId('claims-rejected')).toHaveTextContent('1')
    expect(screen.getByTestId('claims-rewritten')).toHaveTextContent('1')
    expect(screen.getByTestId('claims-shown')).toHaveTextContent('2')
    expect(screen.getByTestId('unverified-shown')).toHaveTextContent('0')
    expect(screen.getByTestId('unverified-shown')).toHaveAttribute('data-zero', 'true')
    expect(screen.queryByTestId('unverified-warning')).not.toBeInTheDocument()
  })

  it('shouts when an unverified claim reached the screen', () => {
    render(<TransparencyHud counters={{ ...counters, unverified_shown: 1, unverified_shown_claim_ids: ['cl_0000004'] }} />)
    expect(screen.getByTestId('unverified-shown')).toHaveAttribute('data-zero', 'false')
    expect(screen.getByTestId('unverified-warning')).toHaveTextContent('cl_0000004')
  })

  it('drills into a counter and opens the matching claim', async () => {
    const onOpenClaim = vi.fn()
    render(
      <TransparencyHud
        counters={counters}
        buckets={{
          verified: ['cl_A', 'cl_B'],
          rejected: [],
          rewritten: [],
          shown: [],
          overlays: ['ov_1'],
          unverified: [],
        }}
        onOpenClaim={onOpenClaim}
      />,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Verified: 4' }))
    expect(screen.getByTestId('hud-drill-verified')).toHaveTextContent('cl_A')
    await userEvent.click(screen.getByRole('button', { name: 'cl_A' }))
    expect(onOpenClaim).toHaveBeenCalledWith('cl_A')
  })

  it('surfaces contract violations', () => {
    render(<TransparencyHud counters={counters} violations={['overlay/kind: invalid']} />)
    expect(screen.getByTestId('contract-violations')).toHaveTextContent('overlay/kind: invalid')
  })
})

describe('LatencyHud', () => {
  it('shows percentiles and the per-stage breakdown', () => {
    render(<LatencyHud latency={latency} clientP50={120} />)
    expect(screen.getByTestId('latency-p50')).toHaveTextContent('430 ms')
    expect(screen.getByTestId('latency-p95')).toHaveTextContent('950 ms')
    expect(screen.getByTestId('latency-last')).toHaveTextContent('430 ms')
    expect(screen.getByTestId('latency-client')).toHaveTextContent('120 ms')
    expect(screen.getByTestId('stage-interpret')).toHaveTextContent('30 ms')
    expect(screen.getByTestId('stage-verify')).toHaveTextContent('150 ms')
  })

  it('renders an unknown value as a dash instead of zero', () => {
    render(<LatencyHud latency={{ ...latency, p95_ms: null }} />)
    expect(screen.getByTestId('latency-p95')).toHaveTextContent('–')
  })
})
