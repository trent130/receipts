import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ReplayControls } from './ReplayControls'

const replay = { playing: false, speed: 20, position_ms: 12_000, duration_ms: 60_000 }

describe('ReplayControls', () => {
  it('plays and pauses', async () => {
    const onAction = vi.fn()
    const { rerender } = render(<ReplayControls replay={replay} onAction={onAction} />)
    await userEvent.click(screen.getByRole('button', { name: 'Play replay' }))
    expect(onAction).toHaveBeenCalledWith('play')
    rerender(<ReplayControls replay={{ ...replay, playing: true }} onAction={onAction} />)
    await userEvent.click(screen.getByRole('button', { name: 'Pause replay' }))
    expect(onAction).toHaveBeenLastCalledWith('pause')
  })

  it('offers the four speeds and marks the current one', async () => {
    const onAction = vi.fn()
    render(<ReplayControls replay={replay} onAction={onAction} />)
    expect(screen.getByRole('button', { name: '20x' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: '60x' }))
    expect(onAction).toHaveBeenCalledWith('speed', { speed: 60 })
    expect(screen.getAllByRole('button', { pressed: false }).length).toBeGreaterThanOrEqual(3)
  })

  it('seeks on pointer release and keyboard', () => {
    const onAction = vi.fn()
    render(<ReplayControls replay={replay} onAction={onAction} />)
    const slider = screen.getByRole('slider')
    fireEvent.change(slider, { target: { value: '30' + '000' } })
    fireEvent.pointerUp(slider)
    expect(onAction).toHaveBeenCalledWith('seek', { match_time_ms: 30_000 })
    fireEvent.change(slider, { target: { value: '45000' } })
    fireEvent.keyUp(slider, { key: 'ArrowRight' })
    expect(onAction).toHaveBeenLastCalledWith('seek', { match_time_ms: 45_000 })
  })

  it('follows the interpolated match clock so both clocks agree', () => {
    const { rerender } = render(
      <ReplayControls replay={replay} clockMs={12_000} onAction={() => undefined} />,
    )
    rerender(<ReplayControls replay={replay} clockMs={13_500} onAction={() => undefined} />)
    expect((screen.getByRole('slider') as HTMLInputElement).value).toBe('13500')
    expect(screen.getByText('00:13 / 01:00')).toBeInTheDocument()
  })

  it('disables controls while busy', () => {
    render(<ReplayControls replay={replay} busy onAction={() => undefined} />)
    expect(screen.getByRole('button', { name: 'Play replay' })).toBeDisabled()
    expect(screen.getByRole('slider')).toBeDisabled()
  })
})
