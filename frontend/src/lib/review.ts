import { computed, ref } from 'vue'
import type { ManualBox, RectTuple } from './types'

export interface ReviewState {
  boxes: ManualBox[]
  nextIndex: number
}

export type ReviewAction =
  | { type: 'add'; rect: RectTuple }
  | { type: 'confirm'; id: string }
  | { type: 'remove'; id: string }
  | { type: 'reset' }

export function createReviewState(): ReviewState {
  return { boxes: [], nextIndex: 1 }
}

/**
 * 手动框的纯 reducer：新增编号从 m-1 开始递增；确认不改变总数；删除减少总数；
 * reset 会同时把编号恢复到 m-1，供换图时调用。
 */
export function reviewReducer(state: ReviewState, action: ReviewAction): ReviewState {
  switch (action.type) {
    case 'add': {
      const box: ManualBox = {
        id: `m-${state.nextIndex}`,
        xyxy: action.rect,
        confirmed: false,
      }
      return { boxes: [...state.boxes, box], nextIndex: state.nextIndex + 1 }
    }
    case 'confirm': {
      return {
        ...state,
        boxes: state.boxes.map((box) =>
          box.id === action.id && !box.confirmed ? { ...box, confirmed: true } : box,
        ),
      }
    }
    case 'remove': {
      return { ...state, boxes: state.boxes.filter((box) => box.id !== action.id) }
    }
    case 'reset': {
      return createReviewState()
    }
  }
}

/** 工作台使用的手动复核状态。 */
export function useManualReview() {
  const state = ref<ReviewState>(createReviewState())

  const boxes = computed(() => state.value.boxes)
  /** 待复核数 = 手动框总数（确认后不减少）。 */
  const reviewCount = computed(() => state.value.boxes.length)
  const confirmedCount = computed(
    () => state.value.boxes.filter((box) => box.confirmed).length,
  )

  function add(rect: RectTuple): ManualBox {
    state.value = reviewReducer(state.value, { type: 'add', rect })
    const next = state.value.boxes[state.value.boxes.length - 1]
    if (!next) {
      throw new Error('手动框添加失败')
    }
    return next
  }

  function confirm(id: string): void {
    state.value = reviewReducer(state.value, { type: 'confirm', id })
  }

  function remove(id: string): void {
    state.value = reviewReducer(state.value, { type: 'remove', id })
  }

  function reset(): void {
    state.value = createReviewState()
  }

  return { state, boxes, reviewCount, confirmedCount, add, confirm, remove, reset }
}
