import { clampRect } from './geometry'
import type {
  BoxLabel,
  HealthState,
  PredictionBox,
  PredictionResult,
  RectTuple,
} from './types'

const PREDICT_URL = '/api/predict'
const HEALTH_URL = '/api/health'

/** 预测失败：status=0 表示网络失败，500 也可能是响应结构不符合契约。 */
export class PredictError extends Error {
  readonly status: number
  readonly detail: string | null

  constructor(status: number, detail: string | null) {
    super(detail ?? `HTTP ${status}`)
    this.name = 'PredictError'
    this.status = status
    this.detail = detail
  }
}

export function isAbortError(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    (error as { name?: unknown }).name === 'AbortError'
  )
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function readNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function readOptionalString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function readOptionalClassScore(value: unknown): number | null {
  const score = readNumber(value)
  return score !== null && score >= 0 && score <= 1 ? score : null
}

function contractError(message: string): PredictError {
  return new PredictError(500, `响应结构不符合接口约定：${message}`)
}

function readPositiveInt(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isInteger(value) || value <= 0) {
    throw contractError(`${field} 必须是正整数`)
  }
  return value
}

function readCount(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) {
    throw contractError(`${field} 必须是非负整数`)
  }
  return value
}

function readRectTuple(value: unknown, field: string): RectTuple {
  if (!Array.isArray(value) || value.length !== 4) {
    throw contractError(`${field} 必须是四个数字组成的坐标数组`)
  }
  const numbers = value.map((entry) => readNumber(entry))
  const x1 = numbers[0] ?? null
  const y1 = numbers[1] ?? null
  const x2 = numbers[2] ?? null
  const y2 = numbers[3] ?? null
  if (x1 === null || y1 === null || x2 === null || y2 === null) {
    throw contractError(`${field} 包含非数值坐标`)
  }
  if (x2 < x1 || y2 < y1) {
    throw contractError(`${field} 的右/下边界小于左/上边界`)
  }
  return [x1, y1, x2, y2]
}

function readOptionalRects(
  value: unknown,
  field: string,
  width: number,
  height: number,
): RectTuple[] {
  if (value === undefined || value === null) {
    return []
  }
  if (!Array.isArray(value)) {
    throw contractError(`${field} 必须是坐标数组`)
  }
  return value.map((entry, index) =>
    clampRect(readRectTuple(entry, `${field}[${index}]`), width, height),
  )
}

function readBox(
  raw: unknown,
  index: number,
  width: number,
  height: number,
  seenIds: Set<number>,
): PredictionBox {
  if (!isRecord(raw)) {
    throw contractError(`第 ${index + 1} 个框不是对象`)
  }

  const id = readPositiveInt(raw.id, `boxes[${index}].id`)
  if (seenIds.has(id)) {
    throw contractError(`boxes[${index}].id=${id} 重复`)
  }
  seenIds.add(id)

  const label = raw.label
  if (label !== 'target' && label !== 'non-target') {
    throw contractError(`boxes[${index}].label 必须是 target 或 non-target`)
  }

  const score = readNumber(raw.score)
  if (score === null || score < 0 || score > 1) {
    throw contractError(`boxes[${index}].score 必须在 0 到 1 之间`)
  }

  const rawRect = readRectTuple(raw.xyxy, `boxes[${index}].xyxy`)
  if (
    rawRect[0] < -1 ||
    rawRect[1] < -1 ||
    rawRect[2] > width + 1 ||
    rawRect[3] > height + 1
  ) {
    throw contractError(`boxes[${index}].xyxy 超出图片范围`)
  }

  return {
    id,
    xyxy: clampRect(rawRect, width, height),
    label: label as BoxLabel,
    score,
    verifier: readOptionalString(raw.verifier),
    className: readOptionalString(raw.class_name),
    classScore: readOptionalClassScore(raw.class_score),
  }
}

/**
 * 校验并把两种成功响应格式归一化：
 * - 新格式：threshold=0.75，box.verifier 存在；
 * - 旧格式：threshold=0.5，box.class_name/class_score 存在，无 verifier。
 * 可选字段缺失一律容错，计数与 boxes 不一致时按“服务端输出不符合契约”处理。
 */
export function normalizePrediction(payload: unknown): PredictionResult {
  if (!isRecord(payload)) {
    throw contractError('响应体不是 JSON 对象')
  }

  const width = readPositiveInt(payload.width, 'width')
  const height = readPositiveInt(payload.height, 'height')

  const threshold = readNumber(payload.threshold)
  if (threshold === null || threshold < 0 || threshold > 1) {
    throw contractError('threshold 必须在 0 到 1 之间')
  }

  if (!Array.isArray(payload.boxes)) {
    throw contractError('boxes 必须是数组')
  }

  const seenIds = new Set<number>()
  const boxes = payload.boxes.map((box, index) =>
    readBox(box, index, width, height, seenIds),
  )

  const targetCount = readCount(payload.target_count, 'target_count')
  const nonTargetCount = readCount(payload.non_target_count, 'non_target_count')

  const actualTargets = boxes.filter((box) => box.label === 'target').length
  const actualNonTargets = boxes.filter((box) => box.label === 'non-target').length
  if (targetCount !== actualTargets || nonTargetCount !== actualNonTargets) {
    throw contractError(
      `target_count/non_target_count（${targetCount}/${nonTargetCount}）与 boxes 实际数量（${actualTargets}/${actualNonTargets}）不一致`,
    )
  }

  return {
    width,
    height,
    threshold,
    boxes,
    targetCount,
    nonTargetCount,
    rejectedBoxes: readOptionalRects(payload.rejected_boxes, 'rejected_boxes', width, height),
    duplicateBoxes: readOptionalRects(payload.duplicate_boxes, 'duplicate_boxes', width, height),
  }
}

async function safeText(response: Response): Promise<string> {
  try {
    return await response.text()
  } catch {
    return ''
  }
}

function parseJson(text: string): unknown {
  if (!text.trim()) {
    return null
  }
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

function extractDetail(payload: unknown): string | null {
  if (isRecord(payload)) {
    return readOptionalString(payload.detail)
  }
  return null
}

function fallbackDetail(text: string): string | null {
  const trimmed = text.trim()
  if (!trimmed || trimmed.startsWith('<')) {
    return null
  }
  return trimmed.length > 300 ? `${trimmed.slice(0, 300)}…` : trimmed
}

/** POST /api/predict，multipart/form-data，字段名固定为 file。 */
export async function predictImage(
  file: File,
  signal?: AbortSignal,
): Promise<PredictionResult> {
  const form = new FormData()
  form.append('file', file, file.name)

  let response: Response
  try {
    response = await fetch(PREDICT_URL, {
      method: 'POST',
      body: form,
      headers: { Accept: 'application/json' },
      signal,
    })
  } catch (error) {
    if (isAbortError(error)) {
      throw error
    }
    throw new PredictError(0, null)
  }

  const text = await safeText(response)
  const payload = parseJson(text)

  if (!response.ok) {
    throw new PredictError(
      response.status,
      extractDetail(payload) ?? fallbackDetail(text),
    )
  }

  try {
    return normalizePrediction(payload)
  } catch (error) {
    if (error instanceof PredictError) {
      throw error
    }
    throw new PredictError(500, '响应结构不符合接口约定。')
  }
}

function modelLabel(value: unknown): string | null {
  if (typeof value === 'string' && value.trim()) {
    return value
  }
  if (isRecord(value)) {
    return (
      readOptionalString(value.name) ??
      readOptionalString(value.id) ??
      readOptionalString(value.model) ??
      null
    )
  }
  return null
}

/** GET /api/health；任何失败都返回 null，由界面显示“状态未知”。 */
export async function fetchHealth(): Promise<HealthState | null> {
  try {
    const response = await fetch(HEALTH_URL, {
      headers: { Accept: 'application/json' },
    })
    if (!response.ok) {
      return null
    }
    const data: unknown = await response.json()
    if (!isRecord(data)) {
      return null
    }
    return {
      status: readOptionalString(data.status),
      modelLoaded: typeof data.model_loaded === 'boolean' ? data.model_loaded : null,
      device: readOptionalString(data.device),
      models: Array.isArray(data.models)
        ? data.models
            .map((model) => modelLabel(model))
            .filter((label): label is string => label !== null)
        : [],
      name: readOptionalString(data.name),
    }
  } catch {
    return null
  }
}
