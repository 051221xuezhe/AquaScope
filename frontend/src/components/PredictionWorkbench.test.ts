import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import PredictionWorkbench from './PredictionWorkbench.vue'
import ImageStage from './ImageStage.vue'
import { PredictError, predictImage } from '../lib/api'
import type { PredictionResult } from '../lib/types'

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>()
  return { ...actual, predictImage: vi.fn(), fetchHealth: vi.fn() }
})

const mockedPredict = vi.mocked(predictImage)

const RESULT: PredictionResult = {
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
      className: null,
      classScore: null,
    },
    {
      id: 3,
      xyxy: [510, 380, 640, 480],
      label: 'non-target',
      score: 0.75,
      verifier: null,
      className: null,
      classScore: null,
    },
  ],
  targetCount: 1,
  nonTargetCount: 1,
  rejectedBoxes: [],
  duplicateBoxes: [],
}

function pngFile(name = 'sample.png') {
  return new File([new Uint8Array([137, 80, 78, 71])], name, { type: 'image/png' })
}

async function upload(wrapper: ReturnType<typeof mount>, file: File) {
  const input = wrapper.get('[data-testid="upload-input"]')
  Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
  await input.trigger('change')
  await flushPromises()
}

beforeEach(() => {
  mockedPredict.mockReset()
  mockedPredict.mockResolvedValue(RESULT)
})

describe('PredictionWorkbench', () => {
  it('上传成功后展示计数、框列表与阈值', async () => {
    const wrapper = mount(PredictionWorkbench)
    await upload(wrapper, pngFile())

    expect(mockedPredict).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-testid="count-target"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="count-non-target"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="threshold-value"]').text()).toBe('0.75')
    expect(wrapper.get('[data-testid="image-size"]').text()).toBe('640 × 480 px')
    expect(wrapper.find('[data-testid="box-1"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="box-3"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="current-file"]').text()).toContain('sample.png')
  })

  it('503 错误显示状态与 detail，计数保持占位符并允许重试', async () => {
    mockedPredict.mockRejectedValueOnce(new PredictError(503, '模型尚未就绪，请检查服务配置。'))
    const wrapper = mount(PredictionWorkbench)
    await upload(wrapper, pngFile())

    expect(wrapper.find('[data-testid="error-banner"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="error-title"]').text()).toContain('503')
    expect(wrapper.get('[data-testid="error-detail"]').text()).toContain('模型尚未就绪')
    expect(wrapper.get('[data-testid="count-target"]').text()).toBe('—')
    expect(wrapper.find('[data-testid="auto-box-list"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="retry-button"]').exists()).toBe(true)
  })

  it('本地校验拒绝非图片文件且不发起请求', async () => {
    const wrapper = mount(PredictionWorkbench)
    await upload(wrapper, new File(['not an image'], 'notes.txt', { type: 'text/plain' }))

    expect(mockedPredict).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="error-banner"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="error-detail"]').text()).toContain('不是支持的静态图片格式')
  })

  it('手动绘框计入待复核，确认与删除只影响复核统计', async () => {
    const wrapper = mount(PredictionWorkbench)
    await upload(wrapper, pngFile())

    const stage = wrapper.findComponent(ImageStage)
    stage.vm.$emit('draw', [10, 10, 60, 60])
    await flushPromises()

    expect(wrapper.get('[data-testid="count-review"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="count-target"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="count-non-target"]').text()).toBe('1')

    await wrapper.get('[data-testid="confirm-m-1"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="count-confirmed"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="count-review"]').text()).toBe('1')

    await wrapper.get('[data-testid="delete-m-1"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="count-review"]').text()).toBe('0')
    expect(wrapper.find('[data-testid="manual-m-1"]').exists()).toBe(false)
  })

  it('选择样图会以 <id>.png 发起预测并替换当前文件', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        blob: async () => new Blob([new Uint8Array([1, 2, 3])], { type: 'image/png' }),
      })),
    )
    const wrapper = mount(PredictionWorkbench)
    await wrapper.get('[data-testid="sample-s1-01"]').trigger('click')
    await flushPromises()

    expect(mockedPredict).toHaveBeenCalledTimes(1)
    const file = mockedPredict.mock.calls[0][0] as File
    expect(file.name).toBe('s1-01.png')
    expect(wrapper.get('[data-testid="current-file"]').text()).toContain('s1-01.png')
    expect(wrapper.get('[data-testid="sample-s1-01"]').attributes('aria-pressed')).toBe('true')
  })
})
