import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const here = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(here, '../../..')
const apiBase = process.env.AQUASCOPE_API_BASE ?? 'http://127.0.0.1:8000'

interface ManifestItem {
  id: string
  kind: 'positive' | 'negative'
  source: string
  file: string
}

const manifest: ManifestItem[] = JSON.parse(
  fs.readFileSync(path.join(repoRoot, 'samples/manifest.json'), 'utf-8'),
)

/**
 * 真实验收：不做任何接口 mock，页面计数必须与接口计数一致。
 * 运行前先启动前后端，并设置 AQUASCOPE_ACCEPTANCE_URL 与 AQUASCOPE_REAL_STACK=1：
 *   $env:AQUASCOPE_ACCEPTANCE_URL='http://127.0.0.1:5173'
 *   $env:AQUASCOPE_REAL_STACK='1'
 *   npm --prefix frontend run e2e:acceptance
 */
test.describe.configure({ mode: 'serial' })
test.setTimeout(180_000)

// CPU 推理单张约 1–3 秒，且后端串行处理；这里放宽断言等待时间
const slowExpect = expect.configure({ timeout: 90_000 })

test.describe('真实链路验收：页面计数与接口计数一致', () => {
  test.skip(!process.env.AQUASCOPE_REAL_STACK, '设置 AQUASCOPE_REAL_STACK=1 后运行真实验收')

  for (const item of manifest) {
    test(`${item.id}（${item.source}）`, async ({ page, request }) => {
      const filePath = path.join(repoRoot, item.file)
      const buffer = fs.readFileSync(filePath)
      const apiResponse = await request.post(`${apiBase}/api/predict`, {
        multipart: {
          file: { name: path.basename(filePath), mimeType: 'image/png', buffer },
        },
      })
      expect(apiResponse.status(), `接口 HTTP 状态（${item.id}）`).toBe(200)
      const payload = await apiResponse.json()

      await page.goto('/')
      await page.getByTestId('upload-input').setInputFiles(filePath)

      await slowExpect(page.getByTestId('count-target')).toHaveText(String(payload.target_count))
      await slowExpect(page.getByTestId('count-non-target')).toHaveText(String(payload.non_target_count))
      await slowExpect(page.getByTestId('image-size')).toHaveText(new RegExp(`${payload.width}\\s*×\\s*${payload.height} px`))
      await slowExpect(page.getByTestId('threshold-value')).toHaveText(Number(payload.threshold).toFixed(2))

      if (payload.boxes.length > 0) {
        await slowExpect(page.getByTestId('auto-box-list').locator('[data-testid^="box-"]')).toHaveCount(payload.boxes.length)
      } else {
        await expect(page.getByTestId('auto-empty')).toBeVisible()
        await expect(page.getByTestId('counts')).not.toContainText('目标数 0 个干扰')
      }

      if (item.kind === 'negative') {
        console.log(`[负样本] ${item.id}：误检框 ${payload.boxes.length} 个`)
        if (payload.boxes.length > 0) {
          await slowExpect(page.getByTestId('auto-box-list').locator('[data-testid^="box-"]').first()).toBeVisible()
        }
      }
    })
  }
})
