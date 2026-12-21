import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { CASCADE, mockHealth, openApp, UNAVAILABLE } from './mocks'

const fixture = path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'sample-cells.png')

test('503 模型未就绪：展示原因，计数保持占位符，重试后恢复', async ({ page }) => {
  await mockHealth(page, { ...{ name: 'AquaScope', status: 'ok', device: null, models: [] }, model_loaded: false })
  let attempts = 0
  await page.route('**/api/predict', async (route) => {
    attempts += 1
    if (attempts === 1) {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify(UNAVAILABLE),
      })
      return
    }
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(CASCADE) })
  })

  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('error-banner')).toBeVisible()
  await expect(page.getByTestId('error-title')).toContainText('503')
  await expect(page.getByTestId('error-detail')).toContainText('模型尚未就绪')
  await expect(page.getByTestId('count-target')).toHaveText('—')
  await expect(page.getByTestId('count-non-target')).toHaveText('—')
  await expect(page.getByTestId('counts')).not.toContainText('目标数 0')
  await expect(page.getByTestId('auto-box-list')).toHaveCount(0)

  await page.getByTestId('retry-button').click()
  await expect(page.getByTestId('count-target')).toHaveText('2')
  await expect(page.getByTestId('error-banner')).toHaveCount(0)
})

test('415 不支持的格式：展示后端 detail', async ({ page }) => {
  await mockHealth(page)
  await page.route('**/api/predict', async (route) => {
    await route.fulfill({
      status: 415,
      contentType: 'application/json',
      body: JSON.stringify({ detail: '仅支持单张 PNG、JPEG、WebP 或 BMP' }),
    })
  })
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('error-title')).toContainText('415')
  await expect(page.getByTestId('error-detail')).toContainText('仅支持单张')
  await expect(page.getByTestId('count-target')).toHaveText('—')
})

test('400 损坏文件：不产生框列表，计数保持占位符', async ({ page }) => {
  await mockHealth(page)
  await page.route('**/api/predict', async (route) => {
    await route.fulfill({
      status: 400,
      contentType: 'application/json',
      body: JSON.stringify({ detail: '图片损坏或无法解码' }),
    })
  })
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('error-title')).toContainText('400')
  await expect(page.getByTestId('auto-box-list')).toHaveCount(0)
  await expect(page.getByTestId('count-target')).toHaveText('—')
})

test('网络不可达：提示检查启动脚本，可重试', async ({ page }) => {
  await mockHealth(page)
  await page.route('**/api/predict', (route) => route.abort('failed'))
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles(fixture)

  await expect(page.getByTestId('error-banner')).toBeVisible()
  await expect(page.getByTestId('retry-button')).toBeVisible()
  await expect(page.getByTestId('count-target')).toHaveText('—')
})

test('本地校验：非图片文件不发请求', async ({ page }) => {
  await mockHealth(page)
  let calls = 0
  await page.route('**/api/predict', async (route) => {
    calls += 1
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(CASCADE) })
  })
  await openApp(page)
  await page.getByTestId('upload-input').setInputFiles({
    name: 'notes.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('这不是图片', 'utf-8'),
  })

  await expect(page.getByTestId('error-banner')).toBeVisible()
  await expect(page.getByTestId('error-detail')).toContainText('不是支持的静态图片格式')
  expect(calls).toBe(0)
})
