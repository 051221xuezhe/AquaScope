import type { RectTuple } from './types'

export interface RectBounds {
  left: number
  top: number
  width: number
  height: number
}

export interface ImagePoint {
  x: number
  y: number
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

/** 把任意两个对角点整理成 [left, top, right, bottom]。 */
export function normalizeRect(x1: number, y1: number, x2: number, y2: number): RectTuple {
  return [Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)]
}

/** 裁剪到原图范围内（原点左上角，右/下边界可等于宽/高）。 */
export function clampRect(rect: RectTuple, width: number, height: number): RectTuple {
  const maxX = Math.max(0, width)
  const maxY = Math.max(0, height)
  const left = clamp(Math.min(rect[0], rect[2]), 0, maxX)
  const top = clamp(Math.min(rect[1], rect[3]), 0, maxY)
  const right = clamp(Math.max(rect[0], rect[2]), 0, maxX)
  const bottom = clamp(Math.max(rect[1], rect[3]), 0, maxY)
  return [left, top, right, bottom]
}

/** 命中测试，边界算命中。 */
export function hitTest(x: number, y: number, rect: RectTuple): boolean {
  const left = Math.min(rect[0], rect[2])
  const right = Math.max(rect[0], rect[2])
  const top = Math.min(rect[1], rect[3])
  const bottom = Math.max(rect[1], rect[3])
  return x >= left && x <= right && y >= top && y <= bottom
}

/**
 * 把浏览器 client 坐标换算成原图像素坐标。
 * bounds 为图片实际显示区域（不是 stage 的留白区域）。
 */
export function toImagePoint(
  clientX: number,
  clientY: number,
  bounds: RectBounds,
  imageWidth: number,
  imageHeight: number,
): ImagePoint {
  if (
    !(bounds.width > 0) ||
    !(bounds.height > 0) ||
    !(imageWidth > 0) ||
    !(imageHeight > 0)
  ) {
    return { x: 0, y: 0 }
  }

  const x = ((clientX - bounds.left) / bounds.width) * imageWidth
  const y = ((clientY - bounds.top) / bounds.height) * imageHeight
  return {
    x: clamp(x, 0, imageWidth),
    y: clamp(y, 0, imageHeight),
  }
}
