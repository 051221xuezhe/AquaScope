import type { Page, Route } from '@playwright/test'

/**
 * 固定响应，直接对应 A 的样例文件：
 * - docs/api/examples/predict-cascade.json（640×480，2 目标 + 1 干扰，阈值 0.75）
 * - docs/api/examples/predict-cascade-empty.json
 * - docs/api/examples/predict-unavailable.json
 */
export const CASCADE = {
  width: 640,
  height: 480,
  threshold: 0.75,
  boxes: [
    {
      id: 1,
      xyxy: [0, 24, 100, 125],
      label: 'target',
      score: 0.91,
      verifier: 'joint-11',
      class_name: null,
      class_score: null,
    },
    {
      id: 2,
      xyxy: [210, 120, 230, 150],
      label: 'target',
      score: 0.85,
      verifier: 'joint-13',
      class_name: null,
      class_score: null,
    },
    {
      id: 3,
      xyxy: [510, 380, 640, 480],
      label: 'non-target',
      score: 0.75,
      verifier: null,
      class_name: null,
      class_score: null,
    },
  ],
  target_count: 2,
  non_target_count: 1,
  rejected_boxes: [[310, 110, 350, 165]],
  duplicate_boxes: [[211, 121, 230, 150]],
}

export const EMPTY = {
  width: 640,
  height: 480,
  threshold: 0.75,
  boxes: [],
  target_count: 0,
  non_target_count: 0,
  rejected_boxes: [],
  duplicate_boxes: [],
}

export const UNAVAILABLE = { detail: '模型尚未就绪，请检查服务配置。' }

export const HEALTH = {
  name: 'AquaScope',
  status: 'ok',
  model_loaded: true,
  device: 'cuda',
  models: ['joint-07-p2', 'joint-13-bloom', 'joint-11-mined'],
}

export interface PredictMockOptions {
  body?: unknown
  status?: number
  onRequest?: (fileName: string) => void
}

export function extractFileName(postData: string | null): string {
  const match = /filename="([^"]+)"/.exec(postData ?? '')
  return match?.[1] ?? ''
}

export async function mockPredict(
  page: Page,
  { body = CASCADE, status = 200, onRequest }: PredictMockOptions = {},
): Promise<void> {
  await page.route('**/api/predict', async (route: Route) => {
    onRequest?.(extractFileName(route.request().postData()))
    await route.fulfill({
      status,
      contentType: 'application/json',
      body: JSON.stringify(body),
    })
  })
}

export async function mockHealth(page: Page, body: unknown = HEALTH): Promise<void> {
  await page.route('**/api/health', async (route: Route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  })
}

export async function openApp(page: Page): Promise<void> {
  await page.goto('/')
  await page.getByTestId('counts').waitFor()
}

/** 在图片区按比例拖动一个矩形，用于手动绘框。 */
export async function drawBox(
  page: Page,
  from: { x: number; y: number },
  to: { x: number; y: number },
): Promise<void> {
  const overlay = page.getByTestId('box-overlay')
  const box = await overlay.boundingBox()
  if (!box) throw new Error('图片区尚未渲染，无法绘框')
  await page.mouse.move(box.x + from.x, box.y + from.y)
  await page.mouse.down()
  await page.mouse.move(box.x + to.x, box.y + to.y, { steps: 6 })
  await page.mouse.up()
}
