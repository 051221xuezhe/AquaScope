/** 与后端 `/api/predict`、`/api/health` 契约对应的前端类型。 */

export type BoxLabel = 'target' | 'non-target'

export type RectTuple = [number, number, number, number]

export type WorkbenchMode = 'browse' | 'draw'

export interface PredictionBox {
  id: number
  xyxy: RectTuple
  label: BoxLabel
  score: number
  /** 旧格式响应可能没有该字段，统一归一化为 null。 */
  verifier: string | null
  /** 旧格式响应可能带物种分类，新格式为 null。 */
  className: string | null
  classScore: number | null
}

export interface PredictionResult {
  width: number
  height: number
  threshold: number
  boxes: PredictionBox[]
  targetCount: number
  nonTargetCount: number
  rejectedBoxes: RectTuple[]
  duplicateBoxes: RectTuple[]
}

/** `/api/health` 的可读子集；读不到时为 null。 */
export interface HealthState {
  status: string | null
  modelLoaded: boolean | null
  device: string | null
  models: string[]
  name: string | null
}

export interface Selection {
  kind: 'auto' | 'manual'
  id: number | string
}

export interface ManualBox {
  /** `m-1`、`m-2`…… 换图后从 m-1 重新开始。 */
  id: string
  xyxy: RectTuple
  confirmed: boolean
}

export interface UiError {
  kind: 'predict' | 'local' | 'sample'
  /** HTTP 状态；本地文件校验错误为 null，网络失败为 0。 */
  status: number | null
  title: string
  detail: string | null
  hint: string
}

/** 没有结果 / 出错时计数统一使用 U+2014，绝不展示 0。 */
export const EMPTY_VALUE = '—'
