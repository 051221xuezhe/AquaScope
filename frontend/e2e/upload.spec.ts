import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { EMPTY, mockHealth, mockPredict, openApp } from './mocks'

const fixture = path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'sample-cells.png')

test('上传图片后展示计数、阈值、原图尺寸与框列表', async ({ page }) => {
  const uploaded: string[] = []
  await mockHealth(page)
  await mockPredict(page, { onRequest: (name) => uploaded.push(name) })
  await openApp(page)

  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('count-target')).toHaveText('2')
  await expect(page.getByTestId('count-non-target')).toHaveText('1')
  await expect(page.getByTestId('threshold-value')).toHaveText('0.75')
  await expect(page.getByTestId('image-size')).toHaveText(/640\s*×\s*480 px/)
  await expect(page.getByTestId('auto-box-list').locator('[data-testid^="box-"]')).toHaveCount(3)
  await expect(page.getByTestId('box-1')).toBeVisible()
  await expect(page.getByTestId('box-3')).toBeVisible()
  await expect(page.getByTestId('error-banner')).toHaveCount(0)
  expect(uploaded).toEqual(['sample-cells.png'])
})

test('识别中显示占位符，不提前显示 0 目标', async ({ page }) => {
  await mockHealth(page)
  await page.route('**/api/predict', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400))
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(EMPTY) })
  })
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('count-target')).toHaveText('—')
  await expect(page.getByTestId('count-non-target')).toHaveText('—')
  await expect(page.getByTestId('stage-placeholder')).toBeVisible()
})

test('合法空结果：两类计数为零且给出空列表提示', async ({ page }) => {
  await mockHealth(page)
  await mockPredict(page, { body: EMPTY })
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('count-target')).toHaveText('0')
  await expect(page.getByTestId('count-non-target')).toHaveText('0')
  await expect(page.getByTestId('auto-empty')).toBeVisible()
  await expect(page.getByTestId('error-banner')).toHaveCount(0)
})

test('画布覆盖层按响应宽高比渲染', async ({ page }) => {
  await mockHealth(page)
  await mockPredict(page)
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  const image = page.getByTestId('image-stage').locator('img')
  await expect(image).toBeVisible()
  const overlay = await page.getByTestId('box-overlay').boundingBox()
  expect(overlay).not.toBeNull()
  expect(overlay!.width / overlay!.height).toBeCloseTo(640 / 480, 1)
  const frame = await page.locator('.image-frame').boundingBox()
  expect(frame).not.toBeNull()
  expect(frame!.width / frame!.height).toBeCloseTo(640 / 480, 1)
})
