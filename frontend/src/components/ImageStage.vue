<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  clampRect,
  hitTest,
  normalizeRect,
  toImagePoint,
} from '../lib/geometry'
import type {
  ManualBox,
  PredictionResult,
  RectTuple,
  Selection,
  WorkbenchMode,
} from '../lib/types'

const props = defineProps<{
  imageUrl: string | null
  imageName: string | null
  result: PredictionResult | null
  manualBoxes: ManualBox[]
  selected: Selection | null
  mode: WorkbenchMode
  loading: boolean
}>()

const emit = defineEmits<{
  (event: 'draw', rect: RectTuple): void
  (event: 'select', selection: Selection | null): void
  (event: 'update:mode', mode: WorkbenchMode): void
}>()

interface PointerState {
  startX: number
  startY: number
  pointerId: number
}

const stageRef = ref<HTMLElement | null>(null)
const frameRef = ref<HTMLElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)
const draft = ref<RectTuple | null>(null)
const pointerState = ref<PointerState | null>(null)
let resizeObserver: ResizeObserver | null = null

const placeholderText = computed(() => {
  if (props.loading) {
    return '正在识别，请稍候…'
  }
  if (!props.imageUrl) {
    return '尚未选择图片'
  }
  return '等待识别结果'
})

function setMode(mode: WorkbenchMode): void {
  emit('update:mode', mode)
}

function scheduleDraw(): void {
  void nextTick(() => draw())
}

function drawLabel(
  context: CanvasRenderingContext2D,
  rect: RectTuple,
  text: string,
  scaleX: number,
  scaleY: number,
  dpr: number,
  canvas: HTMLCanvasElement,
): void {
  const fontSize = 12 * dpr
  const padding = 5 * dpr
  const textWidth = Math.max(30 * dpr, text.length * fontSize * 0.58 + padding * 2)
  const textHeight = fontSize + padding * 1.4
  const boxX = rect[0] * scaleX
  const boxY = rect[1] * scaleY
  const labelX = Math.max(0, Math.min(boxX, canvas.width - textWidth))
  let labelY = boxY - textHeight - 2 * dpr
  if (labelY < 0) {
    labelY = Math.min(canvas.height - textHeight, boxY + 2 * dpr)
  }
  if (labelY < 0) {
    labelY = 0
  }

  context.save()
  context.fillStyle = 'rgba(15, 23, 42, 0.88)'
  context.fillRect(labelX, labelY, textWidth, textHeight)
  context.fillStyle = '#ffffff'
  context.font = `600 ${fontSize}px 'PingFang SC', 'Microsoft YaHei', sans-serif`
  context.textBaseline = 'middle'
  context.fillText(text, labelX + padding, labelY + textHeight / 2)
  context.restore()
}

function draw(): void {
  const canvas = canvasRef.value
  const frame = frameRef.value
  const result = props.result
  if (!canvas || !frame || !result) {
    return
  }

  const bounds = frame.getBoundingClientRect()
  const cssWidth = bounds.width || frame.clientWidth
  const cssHeight = bounds.height || frame.clientHeight
  if (cssWidth <= 0 || cssHeight <= 0) {
    return
  }

  const dpr = typeof window !== 'undefined' && window.devicePixelRatio ? window.devicePixelRatio : 1
  const nextWidth = Math.max(1, Math.round(cssWidth * dpr))
  const nextHeight = Math.max(1, Math.round(cssHeight * dpr))
  if (canvas.width !== nextWidth) {
    canvas.width = nextWidth
  }
  if (canvas.height !== nextHeight) {
    canvas.height = nextHeight
  }

  let context: CanvasRenderingContext2D | null = null
  try {
    context = canvas.getContext('2d')
  } catch {
    context = null
  }
  if (!context) {
    return
  }
  const ctx = context

  ctx.clearRect(0, 0, canvas.width, canvas.height)
  const scaleX = canvas.width / result.width
  const scaleY = canvas.height / result.height
  const lineWidth = Math.max(1, 2 * dpr)

  function strokeRect(rect: RectTuple, color: string, dashed: boolean, width = lineWidth): void {
    const x = rect[0] * scaleX
    const y = rect[1] * scaleY
    const w = (rect[2] - rect[0]) * scaleX
    const h = (rect[3] - rect[1]) * scaleY
    ctx.save()
    ctx.strokeStyle = color
    ctx.lineWidth = width
    ctx.setLineDash(dashed ? [6 * dpr, 4 * dpr] : [])
    ctx.strokeRect(x, y, w, h)
    ctx.restore()
  }

  for (const box of result.boxes) {
    strokeRect(box.xyxy, box.label === 'target' ? '#22c55e' : '#f97316', false)
  }

  for (const box of props.manualBoxes) {
    strokeRect(box.xyxy, box.confirmed ? '#06b6d4' : '#3b82f6', !box.confirmed)
  }

  if (draft.value) {
    strokeRect(draft.value, '#ffffff', true, Math.max(1, 1.5 * dpr))
  }

  if (props.selected) {
    let selectedRect: RectTuple | null = null
    let selectedLabel = ''
    if (props.selected.kind === 'auto' && result) {
      const box = result.boxes.find((item) => item.id === props.selected?.id)
      if (box) {
        selectedRect = box.xyxy
        selectedLabel = `#${box.id} · ${box.score.toFixed(2)}`
      }
    } else if (props.selected.kind === 'manual') {
      const box = props.manualBoxes.find((item) => item.id === props.selected?.id)
      if (box) {
        selectedRect = box.xyxy
        selectedLabel = `${box.id} · 手动${box.confirmed ? ' · 已确认' : ''}`
      }
    }

    if (selectedRect) {
      strokeRect(selectedRect, '#ffffff', false, Math.max(1, 2.6 * dpr))
      drawLabel(ctx, selectedRect, selectedLabel, scaleX, scaleY, dpr, canvas)
    }
  }
}

function localPoint(event: MouseEvent): { x: number; y: number } | null {
  const frame = frameRef.value
  const result = props.result
  if (!frame || !result) {
    return null
  }
  return toImagePoint(
    event.clientX,
    event.clientY,
    frame.getBoundingClientRect(),
    result.width,
    result.height,
  )
}

function selectionAt(x: number, y: number): Selection | null {
  for (let index = props.manualBoxes.length - 1; index >= 0; index -= 1) {
    const box = props.manualBoxes[index]
    if (box && hitTest(x, y, box.xyxy)) {
      return { kind: 'manual', id: box.id }
    }
  }
  const boxes = props.result?.boxes ?? []
  for (let index = boxes.length - 1; index >= 0; index -= 1) {
    const box = boxes[index]
    if (box && hitTest(x, y, box.xyxy)) {
      return { kind: 'auto', id: box.id }
    }
  }
  return null
}

function keepPointerCapture(event: PointerEvent): void {
  const target = event.currentTarget
  if (!target || !(target instanceof Element)) {
    return
  }
  try {
    target.setPointerCapture(event.pointerId)
  } catch {
    // jsdom / 老浏览器没有指针捕获，忽略即可。
  }
}

function releasePointerCapture(event: PointerEvent): void {
  const target = event.currentTarget
  if (!target || !(target instanceof Element)) {
    return
  }
  try {
    target.releasePointerCapture(event.pointerId)
  } catch {
    // 忽略不支持指针捕获的环境。
  }
}

function onPointerDown(event: PointerEvent): void {
  if (event.button !== 0 || !props.result) {
    return
  }
  const point = localPoint(event)
  if (!point) {
    return
  }

  if (props.mode === 'draw') {
    pointerState.value = {
      startX: point.x,
      startY: point.y,
      pointerId: event.pointerId,
    }
    draft.value = normalizeRect(point.x, point.y, point.x, point.y)
    event.preventDefault()
    keepPointerCapture(event)
    return
  }

  emit('select', selectionAt(point.x, point.y))
}

function onPointerMove(event: PointerEvent): void {
  const state = pointerState.value
  if (!state || props.mode !== 'draw') {
    return
  }
  const point = localPoint(event)
  if (!point) {
    return
  }
  draft.value = normalizeRect(state.startX, state.startY, point.x, point.y)
  event.preventDefault()
}

function onPointerUp(event: PointerEvent): void {
  const state = pointerState.value
  if (!state || props.mode !== 'draw') {
    return
  }
  const result = props.result
  const point = localPoint(event) ?? { x: state.startX, y: state.startY }
  pointerState.value = null
  draft.value = null
  releasePointerCapture(event)

  if (!result) {
    return
  }

  const clamped = clampRect(
    normalizeRect(state.startX, state.startY, point.x, point.y),
    result.width,
    result.height,
  )
  const rect: RectTuple = [
    Math.round(clamped[0]),
    Math.round(clamped[1]),
    Math.round(clamped[2]),
    Math.round(clamped[3]),
  ]
  if (rect[2] - rect[0] < 4 || rect[3] - rect[1] < 4) {
    return
  }
  emit('draw', rect)
}

function cancelDraft(): void {
  pointerState.value = null
  draft.value = null
  scheduleDraw()
}

function handleImageLoad(): void {
  scheduleDraw()
}

watch(
  [() => props.result, () => props.manualBoxes, () => props.selected, () => props.mode],
  scheduleDraw,
  { deep: true },
)
watch(draft, scheduleDraw, { deep: true })

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined' && stageRef.value) {
    resizeObserver = new ResizeObserver(() => scheduleDraw())
    resizeObserver.observe(stageRef.value)
  }
  window.addEventListener('resize', scheduleDraw)
  scheduleDraw()
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  window.removeEventListener('resize', scheduleDraw)
})
</script>

<template>
  <div ref="stageRef" class="image-stage" data-testid="image-stage">
    <div class="stage-toolbar">
      <div class="stage-id">
        <span class="stage-label">当前图像</span>
        <span class="source-name" data-testid="source-name" :title="imageName ?? undefined">
          {{ imageName ?? '未选择图片' }}
        </span>
      </div>
      <div class="stage-modes" role="group" aria-label="图像交互模式">
        <button
          type="button"
          class="mode-button"
          :class="{ 'is-active': mode === 'browse' }"
          data-testid="mode-browse"
          :aria-pressed="mode === 'browse'"
          @click="setMode('browse')"
        >
          浏览
        </button>
        <button
          type="button"
          class="mode-button"
          :class="{ 'is-active': mode === 'draw' }"
          data-testid="mode-draw"
          :aria-pressed="mode === 'draw'"
          @click="setMode('draw')"
        >
          绘框标记
        </button>
      </div>
    </div>

    <div class="stage-canvas">
      <div v-if="imageUrl" ref="frameRef" class="image-frame">
        <img
          :src="imageUrl"
          :alt="imageName ? `待识别显微图像：${imageName}` : '待识别显微图像'"
          class="stage-image"
          draggable="false"
          @load="handleImageLoad"
        />
        <canvas
          v-if="result"
          ref="canvasRef"
          class="box-overlay"
          :class="{ 'is-drawing': mode === 'draw' }"
          data-testid="box-overlay"
          aria-label="检测框与手动标记覆盖层"
          @pointerdown.prevent="onPointerDown"
          @pointermove.prevent="onPointerMove"
          @pointerup.prevent="onPointerUp"
          @pointercancel="cancelDraft"
        />
      </div>

      <div
        v-if="!result && (!imageUrl || loading)"
        class="stage-placeholder"
        :class="{ 'is-loading': loading }"
        data-testid="stage-placeholder"
      >
        <span v-if="loading" class="spinner" aria-hidden="true" />
        <p class="placeholder-title">{{ placeholderText }}</p>
        <p v-if="!loading && !imageUrl" class="placeholder-hint">
          PNG / JPG / WebP / BMP，单张不超过 20 MB
        </p>
      </div>
    </div>

    <div v-if="result" class="stage-footer">
      <div class="stage-legend" aria-hidden="true">
        <span class="legend-item"><i class="swatch is-target" />目标</span>
        <span class="legend-item"><i class="swatch is-non-target" />干扰</span>
        <span class="legend-item"><i class="swatch is-manual" />待复核</span>
        <span class="legend-item"><i class="swatch is-confirmed" />已确认</span>
      </div>
      <p class="stage-hint">
        {{
          mode === 'draw'
            ? '按住左键在图上拖拽即可生成手动框（最小 4 px）；手动框不会改变目标/干扰计数。'
            : '点击框可选中；切到「绘框标记」可补充手动待复核框。'
        }}
      </p>
    </div>
  </div>
</template>

<style scoped>
.image-stage {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  min-width: 0;
}

.stage-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.55rem;
}

.stage-id {
  display: flex;
  align-items: baseline;
  gap: 0.45rem;
  min-width: 0;
}

.stage-label {
  flex: 0 0 auto;
  font-size: 0.74rem;
  color: var(--text-muted);
}

.source-name {
  min-width: 0;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
}

.stage-modes {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  background-color: var(--bg-subtle);
}

.mode-button {
  padding: 0.25rem 0.65rem;
  border: 0;
  border-radius: 6px;
  background-color: transparent;
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-weight: 500;
  cursor: pointer;
}

.mode-button:hover {
  color: var(--text-primary);
}

.mode-button:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 1px;
}

.mode-button.is-active {
  background-color: var(--bg-surface);
  color: var(--accent-primary);
  box-shadow: var(--shadow-sm);
}

.stage-canvas {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 320px;
  max-height: 620px;
  padding: 0.75rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-default);
  background-color: var(--bg-stage);
  overflow: hidden;
}

.image-frame {
  position: relative;
  display: inline-block;
  max-width: 100%;
  line-height: 0;
}

.stage-image {
  display: block;
  max-width: 100%;
  max-height: 56vh;
  width: auto;
  height: auto;
  border-radius: 3px;
  user-select: none;
}

.box-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  touch-action: none;
  cursor: default;
}

.box-overlay.is-drawing {
  cursor: crosshair;
}

.stage-placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.4rem;
  padding: 1.5rem;
  background-color: rgba(17, 24, 39, 0.88);
  color: #e2e8f0;
  text-align: center;
  z-index: 2;
}

.stage-placeholder.is-loading {
  background-color: rgba(17, 24, 39, 0.72);
}

.placeholder-title {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 600;
}

.placeholder-hint {
  margin: 0;
  font-size: 0.8rem;
  color: #94a3b8;
}

.spinner {
  width: 26px;
  height: 26px;
  border-radius: 999px;
  border: 3px solid rgba(226, 232, 240, 0.25);
  border-top-color: #5eead4;
  animation: aquascope-spin 0.8s linear infinite;
}

@keyframes aquascope-spin {
  to {
    transform: rotate(360deg);
  }
}

.stage-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.4rem 0.8rem;
}

.stage-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.65rem;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  font-size: 0.74rem;
  color: var(--text-secondary);
}

.swatch {
  width: 14px;
  height: 0;
  border-top-width: 3px;
  border-top-style: solid;
}

.swatch.is-target {
  border-top-color: #22c55e;
}

.swatch.is-non-target {
  border-top-color: #f97316;
}

.swatch.is-manual {
  border-top-color: #3b82f6;
  border-top-style: dashed;
}

.swatch.is-confirmed {
  border-top-color: #06b6d4;
}

.stage-hint {
  margin: 0;
  font-size: 0.74rem;
  color: var(--text-muted);
}

@media (max-width: 520px) {
  .source-name {
    max-width: 150px;
  }

  .stage-canvas {
    min-height: 220px;
  }
}
</style>
