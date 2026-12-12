import { expect, test, type APIRequestContext } from '@playwright/test'

/**
 * The intelligence surfaces added after the first e2e: the transparency counter
 * drill-down, the seek label following the match clock, and the recap tabs.
 *
 * The replay API is shared by every test in the run (one fixture server), so
 * each test first puts it in a known, paused state instead of assuming one.
 */
const API = 'http://127.0.0.1:8000'

async function resetReplay(request: APIRequestContext, positionMs = 0): Promise<void> {
  await request.post(`${API}/replay`, { data: { action: 'speed', speed: 1 } })
  await request.post(`${API}/replay`, { data: { action: 'pause' } })
  await request.post(`${API}/replay`, { data: { action: 'seek', match_time_ms: positionMs } })
}

async function openApp(page: import('@playwright/test').Page): Promise<void> {
  await page.goto('/')
  await expect(page.getByTestId('pitch')).toBeVisible()
  await expect(page.getByTestId('connection')).toHaveText('live')
}

test('transparency counters drill into their ids and open the evidence panel', async ({ page, request }) => {
  await resetReplay(request)
  await openApp(page)
  await expect(page.getByTestId('unverified-shown')).toHaveText('0')

  // A verified counter lists the claims behind it.
  const verified = page.getByRole('button', { name: /^Verified: \d+$/ })
  await verified.click()
  await expect(verified).toHaveAttribute('aria-expanded', 'true')
  const verifiedDrill = page.getByTestId('hud-drill-verified')
  await expect(verifiedDrill).toBeVisible()
  await expect(verifiedDrill.getByRole('button', { name: 'cl_0000001' })).toBeVisible()

  // Clicking an id opens the evidence panel for that claim.
  await verifiedDrill.getByRole('button', { name: 'cl_0000001' }).click()
  const panel = page.getByTestId('claim-panel')
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('cl_0000001')
  await expect(panel.getByTestId('claim-verdict')).toContainText('verified')
  await panel.getByRole('button', { name: 'Close evidence panel' }).click()
  await expect(panel).toHaveCount(0)

  // A rejected claim is still inspectable, and the panel says it is not verified.
  const rejected = page.getByRole('button', { name: 'Rejected: 1' })
  await rejected.click()
  await page.getByTestId('hud-drill-rejected').getByRole('button', { name: 'cl_0000004' }).click()
  await expect(page.getByTestId('claim-panel')).toContainText('cl_0000004')
  await expect(page.getByTestId('claim-panel')).toContainText('not verified')
})

test('the seek label follows the match clock', async ({ page, request }) => {
  await resetReplay(request)
  await openApp(page)
  const slider = page.getByRole('slider')
  const seekLabel = page.locator('.replay-controls .seek .muted')

  // A seek made outside the UI moves the clock; the slider and its label follow it.
  await request.post(`${API}/replay`, { data: { action: 'seek', match_time_ms: 21_000 } })
  await expect(page.getByTestId('clock')).toHaveText('00:21')
  await expect.poll(async () => slider.inputValue()).toBe('21000')
  await expect(slider).toHaveAttribute('aria-valuetext', '00:21')
  await expect(seekLabel).toContainText('00:21 / 47:00')

  // Seek from the keyboard: one step forward, and the API clock agrees.
  await slider.focus()
  await slider.press('ArrowRight')
  await expect(page.getByTestId('clock')).toHaveText('00:22')
  await expect.poll(async () => slider.inputValue()).toBe('22000')
  await expect(slider).toHaveAttribute('aria-valuetext', '00:22')
  await expect(seekLabel).toContainText('00:22 / 47:00')
})

test('recap switches between the half-time and full-time tabs', async ({ page, request }) => {
  await resetReplay(request)
  await openApp(page)
  const half = page.getByRole('tab', { name: 'Half-time' })
  const full = page.getByRole('tab', { name: 'Full-time' })
  const panel = page.getByTestId('recap-panel')

  await expect(half).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('heading', { name: /half-time recap/i })).toBeVisible()
  await expect(panel).toContainText('numbers')

  // The fixture ships a half-time recap only, so full time shows the empty state.
  await full.click()
  await expect(full).toHaveAttribute('aria-selected', 'true')
  await expect(panel).toContainText('No recap yet for this point in the match.')

  // Switching back restores the half-time recap without a reload.
  await half.click()
  await expect(half).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('heading', { name: /half-time recap/i })).toBeVisible()
  await expect(panel).toContainText('numbers')
})
