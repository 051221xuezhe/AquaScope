import { describe, expect, it } from 'vitest'
import { createReviewState, reviewReducer } from './review'

describe('reviewReducer', () => {
  it('新增手动框：编号从 m-1 开始递增', () => {
    let state = createReviewState()
    state = reviewReducer(state, { type: 'add', rect: [1, 2, 30, 40] })
    state = reviewReducer(state, { type: 'add', rect: [5, 6, 20, 25] })
    expect(state.boxes.map((box) => box.id)).toEqual(['m-1', 'm-2'])
    expect(state.boxes[0].xyxy).toEqual([1, 2, 30, 40])
    expect(state.boxes.every((box) => box.confirmed === false)).toBe(true)
  })

  it('确认只改变状态，不增加或删除手动框', () => {
    let state = reviewReducer(createReviewState(), { type: 'add', rect: [0, 0, 10, 10] })
    state = reviewReducer(state, { type: 'confirm', id: 'm-1' })
    expect(state.boxes).toHaveLength(1)
    expect(state.boxes[0].confirmed).toBe(true)
  })

  it('删除后手动框减少，编号不复用', () => {
    let state = reviewReducer(createReviewState(), { type: 'add', rect: [0, 0, 10, 10] })
    state = reviewReducer(state, { type: 'remove', id: 'm-1' })
    expect(state.boxes).toHaveLength(0)
    state = reviewReducer(state, { type: 'add', rect: [1, 1, 8, 8] })
    expect(state.boxes[0].id).toBe('m-2')
  })

  it('换图 reset 后编号回到 m-1', () => {
    let state = reviewReducer(createReviewState(), { type: 'add', rect: [0, 0, 10, 10] })
    state = reviewReducer(state, { type: 'reset' })
    expect(state).toEqual(createReviewState())
    state = reviewReducer(state, { type: 'add', rect: [2, 2, 9, 9] })
    expect(state.boxes[0].id).toBe('m-1')
  })
})
