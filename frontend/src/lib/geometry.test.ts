import { describe, expect, it } from 'vitest'
import { clampRect, hitTest, normalizeRect, toImagePoint } from './geometry'

describe('normalizeRect', () => {
  it('把任意方向的拖动整理成左上-右下', () => {
    expect(normalizeRect(90, 80, 20, 10)).toEqual([20, 10, 90, 80])
    expect(normalizeRect(10, 20, 30, 40)).toEqual([10, 20, 30, 40])
  })
})

describe('clampRect', () => {
  it('裁剪到原图范围', () => {
    expect(clampRect([-20, -5, 500, 700], 320, 240)).toEqual([0, 0, 320, 240])
  })

  it('右下边界允许等于宽高', () => {
    expect(clampRect([10, 10, 400, 400], 320, 240)).toEqual([10, 10, 320, 240])
  })
})

describe('hitTest', () => {
  it('命中框内与边界，框外返回 false', () => {
    expect(hitTest(15, 15, [10, 10, 20, 20])).toBe(true)
    expect(hitTest(10, 10, [10, 10, 20, 20])).toBe(true)
    expect(hitTest(9, 15, [10, 10, 20, 20])).toBe(false)
    expect(hitTest(30, 30, [10, 10, 20, 20])).toBe(false)
  })
})

describe('toImagePoint', () => {
  const bounds = { left: 100, top: 50, width: 640, height: 480 }

  it('按显示区域换算回原图像素', () => {
    expect(toImagePoint(100, 50, bounds, 640, 480)).toEqual({ x: 0, y: 0 })
    expect(toImagePoint(420, 290, bounds, 640, 480)).toEqual({ x: 320, y: 240 })
  })

  it('越界坐标被夹紧到图片内', () => {
    expect(toImagePoint(0, 0, bounds, 640, 480)).toEqual({ x: 0, y: 0 })
    expect(toImagePoint(9000, 9000, bounds, 640, 480)).toEqual({ x: 640, y: 480 })
  })

  it('显示区域为空时返回原点，避免除零', () => {
    expect(toImagePoint(10, 10, { left: 0, top: 0, width: 0, height: 0 }, 640, 480)).toEqual({
      x: 0,
      y: 0,
    })
  })
})
