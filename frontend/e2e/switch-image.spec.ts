import { expect, test } from '@playwright/test'
import { drawBox, mockHealth, mockPredict, openApp } from './mocks'

test('换图：重新请求接口、更新计数、清空手动标记', async ({ page }) => {
  const requested: string[] = []
  await mockHealth(page)
  await mockPredict(page, { onRequest: (name) => requested.push(name) })
  await openApp(page)

  await page.getByTestId('sample-s1-01').click()
  await expect(page.getByTestId('source-name')).toContainText('s1-01.png')
  await expect(page.getByTestId('count-target')).toHaveText('2')

  await page.getByTestId('mode-draw').click()
  await drawBox(page, { x: 40, y: 40 }, { x: 140, y: 120 })
  await expect(page.getByTestId('count-review')).toHaveText('1')

  await page.getByTestId('sample-s2-02').click()

  await expect(page.getByTestId('source-name')).toContainText('s2-02.png')
  await expect(page.getByTestId('count-review')).toHaveText('0')
  await expect(page.getByTestId('manual-m-1')).toHaveCount(0)
  await expect(page.getByTestId('count-target')).toHaveText('2')
  expect(requested).toEqual(['s1-01.png', 's2-02.png'])
})

test('换图后再次绘框，编号从 m-1 重新开始', async ({ page }) => {
  await mockHealth(page)
  await mockPredict(page)
  await openApp(page)

  await page.getByTestId('sample-s3-01').click()
  await expect(page.getByTestId('count-target')).toHaveText('2')
  await page.getByTestId('mode-draw').click()
  await drawBox(page, { x: 30, y: 30 }, { x: 120, y: 110 })
  await expect(page.getByTestId('manual-m-1')).toBeVisible()

  await page.getByTestId('sample-s3-02').click()
  await expect(page.getByTestId('source-name')).toContainText('s3-02.png')
  await page.getByTestId('mode-draw').click()
  await drawBox(page, { x: 60, y: 60 }, { x: 180, y: 150 })
  await expect(page.getByTestId('manual-m-1')).toBeVisible()
  await expect(page.getByTestId('count-review')).toHaveText('1')
})
