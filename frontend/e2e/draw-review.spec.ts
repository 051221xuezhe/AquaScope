import { expect, test } from '@playwright/test'
import { drawBox, mockHealth, mockPredict, openApp } from './mocks'

test('绘框计入待复核，不改变目标/干扰计数；确认与删除可用', async ({ page }) => {
  await mockHealth(page)
  await mockPredict(page)
  await openApp(page)

  await page.getByTestId('sample-s1-01').click()
  await expect(page.getByTestId('source-name')).toContainText('s1-01.png')
  await expect(page.getByTestId('count-target')).toHaveText('2')

  await page.getByTestId('mode-draw').click()
  await drawBox(page, { x: 40, y: 40 }, { x: 160, y: 130 })

  await expect(page.getByTestId('count-review')).toHaveText('1')
  await expect(page.getByTestId('manual-m-1')).toBeVisible()
  await expect(page.getByTestId('count-target')).toHaveText('2')
  await expect(page.getByTestId('count-non-target')).toHaveText('1')

  await page.getByTestId('confirm-m-1').click()
  await expect(page.getByTestId('count-confirmed')).toContainText('1')
  await expect(page.getByTestId('count-review')).toHaveText('1')

  await page.getByTestId('delete-m-1').click()
  await expect(page.getByTestId('count-review')).toHaveText('0')
  await expect(page.getByTestId('manual-m-1')).toHaveCount(0)
  await expect(page.getByTestId('manual-empty')).toBeVisible()
})

test('多次绘框编号递增，轻点不生成框', async ({ page }) => {
  await mockHealth(page)
  await mockPredict(page)
  await openApp(page)
  await page.getByTestId('sample-s1-02').click()
  await expect(page.getByTestId('count-target')).toHaveText('2')

  await page.getByTestId('mode-draw').click()
  await drawBox(page, { x: 30, y: 30 }, { x: 120, y: 110 })
  await drawBox(page, { x: 220, y: 80 }, { x: 330, y: 170 })
  await expect(page.getByTestId('count-review')).toHaveText('2')
  await expect(page.getByTestId('manual-m-2')).toBeVisible()

  await page.getByTestId('image-stage').click({ position: { x: 60, y: 60 } })
  await expect(page.getByTestId('count-review')).toHaveText('2')
})

test('未选图时提示尚未选择图片，计数为占位符', async ({ page }) => {
  await mockHealth(page)
  await mockPredict(page)
  await openApp(page)
  await expect(page.getByTestId('stage-placeholder')).toBeVisible()
  await expect(page.getByTestId('source-name')).toContainText('未选择图片')
  await expect(page.getByTestId('count-target')).toHaveText('—')
  await expect(page.getByTestId('count-review')).toHaveText('—')
})
