import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, Page } from '@playwright/test'

const muteMic = (page: Page) =>
  page.addInitScript(() => {
    const md = navigator.mediaDevices
    const gum = md.getUserMedia.bind(md)
    md.getUserMedia = async (c) => {
      const s = await gum(c)
      s.getAudioTracks().forEach((t) => (t.enabled = false))
      return s
    }
  })

const stubDisplayMedia = (page: Page) =>
  page.addInitScript(() => {
    navigator.mediaDevices.getDisplayMedia = async () => {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true })
      ;(window as unknown as { __screen?: MediaStream }).__screen = s
      return s
    }
  })

const startRecording = async (page: Page, mode: string) => {
  await page.goto('/')
  await page.getByRole('radio', { name: mode }).check()
  await expect(page.getByLabel('Select microphone:')).toBeEnabled()
  await expect(
    page.getByRole('option', { name: 'Requesting microphone access...' })
  ).toHaveCount(0)
  await page.getByRole('button', { name: 'Start recording' }).click()
  await expect(
    page.getByRole('heading', { name: 'Recording', exact: true })
  ).toBeVisible()
}

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
})

test('silence warning only shows after 30 seconds of silence', async ({
  page,
}) => {
  await muteMic(page)
  await page.clock.install()
  await startRecording(page, 'In person')

  const warning = page.getByText("We can't hear any audio")
  await page.clock.runFor(20_000)
  await expect(warning).toHaveCount(0)
  await page.clock.runFor(20_000)
  await expect(warning).toBeVisible()
  await expect(page).toHaveTitle('⚠ No audio – Minute')

  await page.getByRole('button', { name: 'Pause' }).click()
  await expect(warning).toHaveCount(0)
})

test('virtual meeting silence warning mentions the meeting tab when no tab audio was heard', async ({
  page,
}) => {
  await muteMic(page)
  await stubDisplayMedia(page)
  await page.clock.install()
  await startRecording(page, 'Virtual meeting')

  await page.clock.runFor(40_000)
  await expect(
    page.getByText('Check you shared your meeting properly')
  ).toBeVisible()
})

test('stopping screen sharing shows a warning', async ({ page }) => {
  await stubDisplayMedia(page)
  await startRecording(page, 'Virtual meeting')

  await page.evaluate(() =>
    (window as unknown as { __screen: MediaStream }).__screen
      .getAudioTracks()[0]
      .dispatchEvent(new Event('ended'))
  )
  await expect(page.getByText('Screen sharing has stopped')).toBeVisible()
})

test('silence alerts toggle is on when notifications are allowed and can be turned off', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'Notification', {
      value: Object.assign(function () {}, { permission: 'granted' }),
    })
  })
  await startRecording(page, 'In person')

  const toggle = page.getByRole('switch', {
    name: "Notify me if Minute can't hear audio",
  })
  await expect(toggle).toBeChecked()
  await toggle.click()
  await expect(toggle).not.toBeChecked()
  expect(
    await page.evaluate(() => localStorage.getItem('silence-alerts-enabled'))
  ).toBe('false')
})
