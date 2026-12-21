import { describe, expect, it, vi } from 'vitest'
import { normalizePrediction, PredictError, predictImage } from './api'

const CASCADE = {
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
      xyxy: [510, 380, 640, 480],
      label: 'non-target',
      score: 0.75,
      verifier: null,
      class_name: null,
      class_score: null,
    },
  ],
  target_count: 1,
  non_target_count: 1,
  rejected_boxes: [[310, 110, 350, 165]],
  duplicate_boxes: [],
}

function file(name = 'sample.png') {
  return new File([new Uint8Array([137, 80, 78, 71])], name, { type: 'image/png' })
}

function jsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(payload),
    json: async () => payload,
  } as unknown as Response
}

describe('normalizePrediction', () => {
  it('接受级联格式并把可选字段归一化', () => {
    const result = normalizePrediction(CASCADE)
    expect(result.threshold).toBe(0.75)
    expect(result.targetCount).toBe(1)
    expect(result.boxes[0].verifier).toBe('joint-11')
    expect(result.boxes[1].className).toBeNull()
    expect(result.rejectedBoxes).toHaveLength(1)
    expect(result.duplicateBoxes).toHaveLength(0)
  })

  it('兼容旧格式（threshold 0.5 + 分类字段，无 verifier）', () => {
    const legacy = {
      width: 320,
      height: 240,
      threshold: 0.5,
      boxes: [
        {
          id: 7,
          xyxy: [10, 10, 40, 40],
          label: 'target',
          score: 0.9,
          class_name: 'Woronichinia',
          class_score: 0.88,
        },
      ],
      target_count: 1,
      non_target_count: 0,
    }
    const result = normalizePrediction(legacy)
    expect(result.threshold).toBe(0.5)
    expect(result.boxes[0].className).toBe('Woronichinia')
    expect(result.boxes[0].verifier).toBeNull()
  })

  it('拒绝计数与框数不一致的响应', () => {
    expect(() => normalizePrediction({ ...CASCADE, target_count: 99 })).toThrow(PredictError)
  })

  it('拒绝重复 id', () => {
    const duplicated = {
      ...CASCADE,
      boxes: [CASCADE.boxes[0], { ...CASCADE.boxes[1], id: 1 }],
    }
    expect(() => normalizePrediction(duplicated)).toThrow(/id/)
  })

  it('拒绝坐标为负或越界', () => {
    const bad = {
      ...CASCADE,
      boxes: [{ ...CASCADE.boxes[0], xyxy: [-5, 0, 10, 10] }],
      target_count: 1,
      non_target_count: 0,
    }
    expect(() => normalizePrediction(bad)).toThrow(PredictError)
  })
})

describe('predictImage', () => {
  it('以 multipart 字段 file 提交并返回归一化结果', async () => {
    const fetchMock = vi.fn(async () => jsonResponse(CASCADE))
    vi.stubGlobal('fetch', fetchMock)

    const result = await predictImage(file())
    expect(result.targetCount).toBe(1)

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/predict')
    expect(init.method).toBe('POST')
    const body = init.body as FormData
    expect(body.get('file')).toBeInstanceOf(File)
    expect((body.get('file') as File).name).toBe('sample.png')
  })

  it('非 2xx 时抛出带 status 与 detail 的 PredictError', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ detail: '模型尚未就绪' }, 503)))
    await expect(predictImage(file())).rejects.toMatchObject({
      status: 503,
      detail: '模型尚未就绪',
    })
  })

  it('网络失败按 status 0 处理', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    await expect(predictImage(file())).rejects.toMatchObject({ status: 0 })
  })
})
