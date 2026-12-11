import { expect, test } from '@playwright/test'

/**
 * The demo match in replay mode: zero unverified claims on screen, a bad claim
 * injected and rejected through the rewrite loop, and a language switch that
 * changes the overlay stream without restarting the match.
 */
test('demo match: replay, injection loop and language switch', async ({ page, request }) => {
  await page.goto('/')
  await expect(page.getByTestId('pitch')).toBeVisible()
  await expect(page.getByTestId('connection')).toHaveText('live')
  await expect(page.getByTestId('unverified-shown')).toHaveText('0')

  // Jump the replay to the stat-card window and play.
  await request.post('http://127.0.0.1:8000/replay', { data: { action: 'seek', match_time_ms: 21_000 } })
  await request.post('http://127.0.0.1:8000/replay', { data: { action: 'play' } })
  await expect(page.getByTestId('overlay-ov_0000005')).toBeVisible()
  await expect(page.getByTestId('unverified-shown')).toHaveText('0')

  // Inject a bad claim: rejection, hint, rewrite and re-verification.
  await page.getByRole('button', { name: 'Inject a bad claim' }).click()
  await expect(page.getByTestId('injection-rejection')).toContainText('rejected')
  await expect(page.getByTestId('injection-hint')).toContainText('Rewrite hint')
  await expect(page.getByTestId('injection-verification')).toContainText('verified')
  await expect(page.getByTestId('injection-not-shown')).toBeVisible()
  await expect(page.getByTestId('unverified-shown')).toHaveText('0')

  // Switch language: the overlay stream is replaced, the match keeps running.
  await page.getByLabel('Language').selectOption('sw')
  await expect(page.getByTestId('current-profile')).toHaveText('prof_analyst_sw')
  await expect(page.getByTestId('overlay-ov_0000005')).toHaveCount(0)

  // Switching back restores the English stream.
  await page.getByLabel('Language').selectOption('en')
  await expect(page.getByTestId('current-profile')).toHaveText('prof_analyst_en')
  await expect(page.getByTestId('overlay-ov_0000005')).toBeVisible()
})
