import { expect, test } from '@playwright/test'

// Synthetic index (e2e/server.py): 5 PRISMA products in 4 months, one also stored as .zip.

test.beforeEach(async ({ page, baseURL }) => {
  // Offline by design: block map tiles and anything else outside the local server.
  await page.route('**/*', (route) => {
    const url = route.request().url()
    return url.startsWith(baseURL ?? '') || url.startsWith('data:') || url.startsWith('blob:')
      ? route.continue()
      : route.abort()
  })
  await page.addInitScript(() => {
    localStorage.clear()
  })
})

test('lists, filters and opens scenes', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))

  await page.goto('/#/explore')
  const heading = page.getByRole('heading', { level: 2 })
  await expect(heading).toHaveText('5 scenes')
  await expect(page.locator('.scene-row')).toHaveCount(5)
  await expect(page.locator('.map canvas')).toBeVisible()

  // Level filter.
  await page.getByRole('button', { name: /^L2C/ }).first().click()
  await expect(heading).toHaveText('2 scenes')
  await page.getByRole('button', { name: /^L2C/ }).first().click()
  await expect(heading).toHaveText('5 scenes')

  // Text search on a date.
  await page.getByPlaceholder(/20210107/).fill('20210107')
  await expect(heading).toHaveText('2 scenes')
  await page.getByPlaceholder(/20210107/).fill('')
  await expect(heading).toHaveText('5 scenes')

  // Open the scene stored twice: details, both copies, preview.
  await page.locator('.scene-row', { hasText: 'PRS_L1_STD_OFFL_20210107' }).click()
  await expect(page).toHaveURL(/scene=\d+/)
  await expect(page.getByText('Stored in 2 places')).toBeVisible()
  await expect(page.getByText(/stored both zipped and unzipped/)).toBeVisible()
  const preview = page.getByAltText(/True-colour preview of PRS_L1_STD_OFFL_20210107/)
  await expect(preview).toBeVisible()
  expect(await preview.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
  await expect(page.getByRole('checkbox', { name: 'Show on map' })).toBeChecked()

  // The selection survives a reload (it lives in the URL).
  await page.reload()
  await expect(page.getByText('Stored in 2 places')).toBeVisible()
  await page.getByRole('button', { name: 'Back to results' }).click()
  await expect(heading).toHaveText('5 scenes')

  expect(errors).toEqual([])
})

test('timeline sets the date range by dragging', async ({ page }) => {
  await page.goto('/#/explore')
  const heading = page.getByRole('heading', { level: 2 })
  await expect(heading).toHaveText('5 scenes')

  const timeline = page.getByRole('region', { name: 'Acquisitions over time' })
  await expect(timeline.getByRole('heading')).toHaveText('Acquisitions per month')
  const plot = timeline.locator('svg')
  const box = await plot.boundingBox()
  if (!box) throw new Error('timeline not laid out')

  // Months span 2020-03 .. 2023-09 (43 bars). Drag over the first ~third: 2020-03 .. 2021-05.
  const y = box.y + box.height / 2
  await page.mouse.move(box.x + 2, y)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.33, y, { steps: 6 })
  await page.mouse.up()

  await expect(heading).toHaveText('3 scenes')
  await expect(page.getByRole('textbox', { name: 'From' })).toHaveValue('2020-03-01')
  await expect(page.getByRole('textbox', { name: 'To' })).toHaveValue(/^2021-0[1-6]-\d\d$/)

  await timeline.getByRole('button', { name: 'Clear dates' }).click()
  await expect(heading).toHaveText('5 scenes')
})

test('sources and duplicates pages', async ({ page }) => {
  await page.goto('/#/sources')
  await expect(page.getByRole('heading', { name: 'Sources', level: 1 })).toBeVisible()
  await expect(page.getByText('Synthetic', { exact: true })).toBeVisible()

  await page.getByRole('navigation').getByRole('link', { name: 'Duplicates' }).click()
  await expect(page.getByRole('heading', { name: 'Duplicates', level: 1 })).toBeVisible()
  await expect(page.getByText(/1 product with several copies/)).toBeVisible()
  await expect(page.getByText('zipped + unzipped')).toBeVisible()
})

test('deleting a copy is offered only where allowed, and confirmed first', async ({ page }) => {
  await page.goto('/#/duplicates')
  await expect(page.getByText(/switch on/)).toBeVisible()
  await expect(page.getByRole('radio', { name: 'Keep' })).toHaveCount(0)

  page.on('dialog', (d) => void d.accept())
  await page.goto('/#/sources')
  const allow = page.getByLabel('Allow deleting duplicates here')
  await allow.click()
  await expect(allow).toBeChecked()
  try {
    await page.goto('/#/duplicates')
    await page.getByRole('radio', { name: 'Keep' }).first().check()
    await page.getByRole('button', { name: /^Delete 1 copy/ }).click()
    const dialog = page.getByRole('dialog', { name: /Delete 1 copy/ })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByText(/Frees/)).toBeVisible()
    // Cancel: nothing is deleted (the e2e server would use the real Trash).
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await expect(dialog).toBeHidden()
    await expect(page.getByText('Deleted by Orbis')).toHaveCount(0)
  } finally {
    await page.goto('/#/sources')
    await page.getByLabel('Allow deleting duplicates here').click()
    await expect(page.getByLabel('Allow deleting duplicates here')).not.toBeChecked()
  }
})

test('go to a place by name or coordinates', async ({ page }) => {
  await page.goto('/')
  const box = page.getByRole('combobox', { name: 'Go to place' })
  await box.fill('torino')
  await expect(page.getByRole('option', { name: /Turin \(Torino\)/ })).toBeVisible()
  await box.press('Enter')
  await expect(box).toHaveValue('Turin')
  await box.fill('41.1, 16.87')
  await expect(page.getByRole('option', { name: /41\.1000, 16\.8700/ })).toBeVisible()
})

test('info page shows version, licence and changelog', async ({ page }) => {
  await page.goto('/#/info')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Orbis')
  await expect(page.getByRole('heading', { name: 'What’s new' })).toBeVisible()
  await expect(page.getByText(/Created by Gaetano Settembre/)).toBeVisible()
  await expect(page.getByRole('link', { name: 'Apache License 2.0' })).toBeVisible()
  await expect(page.getByText(/5 scenes in 6 files from 1 source\./)).toBeVisible()
  // GitHub is blocked in these tests: the page says so instead of failing.
  await expect(page.getByText(/Could not check for a newer version/)).toBeVisible()
})
