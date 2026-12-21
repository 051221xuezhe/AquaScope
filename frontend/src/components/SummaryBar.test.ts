import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import SummaryBar from './SummaryBar.vue'
import type { PredictionResult } from '../lib/types'

const result: PredictionResult = {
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
  ],
  targetCount: 2,
  nonTargetCount: 1,
  rejectedBoxes: [],
  duplicateBoxes: [],
}

describe('SummaryBar', () => {
  it('没有结果时计数与阈值显示占位符，不显示 0', () => {
    const wrapper = mount(SummaryBar, {
      props: { result: null, hasResult: false, reviewCount: 0, confirmedCount: 0 },
    })
    expect(wrapper.get('[data-testid="count-target"]').text()).toBe('—')
    expect(wrapper.get('[data-testid="count-non-target"]').text()).toBe('—')
    expect(wrapper.get('[data-testid="count-review"]').text()).toBe('—')
    expect(wrapper.get('[data-testid="threshold-value"]').text()).toBe('—')
    expect(wrapper.get('[data-testid="image-size"]').text()).toBe('—')
  })

  it('成功响应后展示两类计数、阈值与校正后的原图尺寸', () => {
    const wrapper = mount(SummaryBar, {
      props: { result, hasResult: true, reviewCount: 2, confirmedCount: 1 },
    })
    expect(wrapper.get('[data-testid="count-target"]').text()).toBe('2')
    expect(wrapper.get('[data-testid="count-non-target"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="count-review"]').text()).toBe('2')
    expect(wrapper.get('[data-testid="count-confirmed"]').text()).toBe('1')
    expect(wrapper.get('[data-testid="threshold-value"]').text()).toBe('0.75')
    expect(wrapper.get('[data-testid="image-size"]').text()).toBe('640 × 480 px')
  })
})
