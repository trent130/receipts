import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { claimsById, envelope, overlays } from '../test/fixtures'
import type { OverlayEnvelope } from '../types/app'
import { OverlayLayer } from './OverlayLayer'

const envelopes = overlays.map((overlay) => envelope(overlay))
const positions = new Map([['p_205', { x: 73.1, y: 41 }]])

function renderAt(clockMs: number, extra: Partial<Parameters<typeof OverlayLayer>[0]> = {}) {
  return render(
    <OverlayLayer
      overlays={envelopes}
      clockMs={clockMs}
      claims={claimsById}
      playerPositions={positions}
      teamNames={new Map([['t_ngt', 'NGT'], ['t_ald', 'ALD']])}
      {...extra}
    />,
  )
}

describe('OverlayLayer', () => {
  it('renders the active lower third with its evidence chip', async () => {
    renderAt(7000)
    const card = screen.getByTestId('overlay-ov_0000002')
    expect(card).toHaveTextContent('That pressing spell set up the tackle')
    expect(card).toHaveTextContent('why it matters')
    const chip = screen.getByTestId('evidence-chip')
    expect(chip).toHaveAccessibleName(/cl_0000005/)
    expect(chip).toHaveAccessibleName(/ev_0000006/)
    await userEvent.click(chip)
  })

  it('never renders dropped overlays', () => {
    renderAt(7000)
    expect(screen.queryByTestId('overlay-ov_0000001')).not.toBeInTheDocument()
    expect(screen.queryByTestId('overlay-ov_0000003')).not.toBeInTheDocument()
  })

  it('follows the tagged player position', () => {
    renderAt(9000)
    const tag = screen.getByTestId('tag-p_205')
    expect(tag).toHaveStyle({ left: `${(73.1 / 105) * 100}%` })
    expect(screen.getByTestId('tag-indicator')).toHaveTextContent('12.4 km/h')
  })

  it('renders the stat card payload values verbatim', () => {
    renderAt(21_000)
    const card = screen.getByTestId('overlay-ov_0000005')
    expect(card).toHaveTextContent('0.31 xG')
    expect(card).toHaveTextContent('t_ngt · xg')
    const chip = card.querySelector('[data-testid="evidence-chip"]')!
    expect(chip).toHaveAccessibleName(/cl_0000001/)
    expect(chip).toHaveAccessibleName(/ev_0000015/)
  })

  it('renders momentum as two independent scales, not a zero-sum split', () => {
    renderAt(21_000)
    const home = screen.getByTestId('momentum-t_ngt')
    const away = screen.getByTestId('momentum-t_ald')
    expect(home).toHaveStyle({ width: '62.439%' })
    expect(away).toHaveStyle({ width: '17.561%' })
    // A share-of-100 rendering would be 78.05% / 21.95%.
    expect(home.style.width).not.toBe('78.05%')
    expect(screen.getByText(/not a share of 100/i)).toBeInTheDocument()
  })

  it('enforces slot capacity when documents overlap', () => {
    const base = envelope(overlays.find((overlay) => overlay.overlay_id === 'ov_0000002')!)
    const low: OverlayEnvelope = { ...base, overlay: { ...base.overlay, overlay_id: 'ov_9000001', priority: 5 } }
    const high: OverlayEnvelope = { ...base, overlay: { ...base.overlay, overlay_id: 'ov_9000002', priority: 95 } }
    renderAt(7000, { overlays: [low, high] })
    expect(screen.getByTestId('overlay-ov_9000002')).toBeInTheDocument()
    expect(screen.queryByTestId('overlay-ov_9000001')).not.toBeInTheDocument()
  })

  it('animates momentum between successive values on the same DOM nodes', () => {
    const base = envelope(overlays.find((overlay) => overlay.overlay_id === 'ov_0000006')!)
    const make = (id: string, priority: number, values: { team_id: string; value: number }[]) =>
      ({
        ...base,
        overlay: {
          ...base.overlay,
          overlay_id: id,
          priority,
          payload: { ...(base.overlay as { payload: object }).payload, values },
        },
      }) as unknown as OverlayEnvelope
    const first = make('ov_A', 35, [
      { team_id: 't_ngt', value: 60 },
      { team_id: 't_ald', value: 20 },
    ])
    const second = make('ov_B', 36, [
      { team_id: 't_ngt', value: 70 },
      { team_id: 't_ald', value: 10 },
    ])
    const { rerender } = renderAt(21_000, { overlays: [first] })
    const before = screen.getByTestId('momentum-t_ngt')
    expect(before).toHaveStyle({ width: '60%' })
    expect(before.style.transition).toContain('width 480ms')
    rerender(
      <OverlayLayer overlays={[second]} clockMs={21_000} claims={claimsById} playerPositions={positions} />,
    )
    const after = screen.getByTestId('momentum-t_ngt')
    expect(after).toBe(before) // same node: the width change is a transition, not a remount
    expect(after).toHaveStyle({ width: '70%' })
    expect(screen.getByTestId('momentum-t_ald')).toHaveStyle({ width: '10%' })
  })

  it('marks unreviewed text outside demo mode', () => {
    renderAt(7000, { demoMode: false, overlays: [envelope(overlays[1], false)] })
    expect(screen.getByText('unreviewed')).toBeInTheDocument()
  })

  it('hides unreviewed non-English text in demo mode', () => {
    const swahili: OverlayEnvelope = {
      ...envelope(overlays[1]),
      overlay: { ...overlays[1], lang: 'sw' },
      human_reviewed: false,
    }
    const { rerender } = renderAt(7000, { demoMode: true, overlays: [swahili] })
    expect(screen.queryByTestId('overlay-ov_0000002')).not.toBeInTheDocument()
    rerender(
      <OverlayLayer overlays={[swahili]} clockMs={7000} claims={claimsById} playerPositions={positions} demoMode={false} />,
    )
    expect(screen.getByTestId('overlay-ov_0000002')).toBeInTheDocument()
  })

  it('reports the chip citations to the panel', async () => {
    const onChipClick = vi.fn()
    renderAt(7000, { onChipClick })
    await userEvent.click(screen.getByTestId('evidence-chip'))
    expect(onChipClick).toHaveBeenCalledWith(['cl_0000005'], ['ev_0000006', 'ev_0000007', 'ev_0000008'])
  })
})
