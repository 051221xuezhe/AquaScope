/**
 * 答辩页截图：对真实运行中的演示环境（默认 http://127.0.0.1:5173）截图。
 * 用法：
 *   node tools/capture-defense-shots.mjs
 * 需要前后端已由 scripts/start.ps1 -Mode demo 启动。
 */
import { chromium } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(here, '../..')
const baseUrl = process.env.AQUASCOPE_URL ?? 'http://127.0.0.1:5173'
const outDir = path.join(repoRoot, 'docs', 'figures')
fs.mkdirSync(outDir, { recursive: true })

async function waitForResult(page) {
  await page.getByTestId('count-target').waitFor()
  await page.waitForFunction(() => {
    const node = document.querySelector('[data-testid="count-target"]')
    return node && node.textContent && node.textContent.trim() !== '—'
  }, null, { timeout: 120_000 })
  await page.waitForTimeout(500)
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 1,
    locale: 'zh-CN',
  })

  await page.goto(baseUrl)
  await page.getByTestId('counts').waitFor()

  // 1) 正常阳性样图：目标框 + 计数
  await page.getByTestId('sample-s1-01').click()
  await waitForResult(page)
  await page.screenshot({ path: path.join(outDir, 'positive-result.png'), fullPage: false })
  console.log('saved positive-result.png')

  // 2) 纯负样本上的误检 + 人工复核标记
  await page.getByTestId('upload-input').setInputFiles(path.join(repoRoot, 'samples', 'negatives', 'n-04.png'))
  await waitForResult(page)
  await page.getByTestId('mode-draw').click()
  const overlay = page.getByTestId('box-overlay')
  const box = await overlay.boundingBox()
  if (box) {
    await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.55)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width * 0.7, box.y + box.height * 0.72, { steps: 8 })
    await page.mouse.up()
  }
  await page.waitForTimeout(400)
  await page.screenshot({ path: path.join(outDir, 'negative-false-positive.png'), fullPage: false })
  console.log('saved negative-false-positive.png')

  // 3) 窄屏/整页布局（文档用）
  await page.getByTestId('sample-s2-01').click()
  await waitForResult(page)
  await page.screenshot({ path: path.join(outDir, 'workbench-full.png'), fullPage: true })
  console.log('saved workbench-full.png')

  await browser.close()
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
