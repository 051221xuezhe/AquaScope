<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { isAbortError, predictImage, PredictError } from '../lib/api'
import { useManualReview } from '../lib/review'
import type {
  HealthState,
  ManualBox,
  PredictionResult,
  RectTuple,
  Selection,
  UiError,
  WorkbenchMode,
} from '../lib/types'
import BoxReviewList from './BoxReviewList.vue'
import EngineBadge from './EngineBadge.vue'
import ImageStage from './ImageStage.vue'
import SampleGallery from './SampleGallery.vue'
import SummaryBar from './SummaryBar.vue'

withDefaults(
  defineProps<{
    health?: HealthState | null
  }>(),
  { health: null },
)

const MAX_FILE_BYTES = 20 * 1024 * 1024
const ACCEPTED_MIME_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/jpg',
  'image/webp',
  'image/bmp',
  'image/x-ms-bmp',
])
const ACCEPTED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.bmp']
const INPUT_ACCEPT = 'image/png,image/jpeg,image/webp,image/bmp'

type Status = 'idle' | 'loading' | 'success' | 'error'

const status = ref<Status>('idle')
const mode = ref<WorkbenchMode>('browse')
const result = ref<PredictionResult | null>(null)
const error = ref<UiError | null>(null)
const previewUrl = ref<string | null>(null)
const currentFileName = ref<string | null>(null)
const currentSampleId = ref<string | null>(null)
const lastFile = ref<File | null>(null)
const isDragging = ref(false)
const fileInputRef = ref<HTMLInputElement | null>(null)
const selection = ref<Selection | null>(null)

const {
  boxes: manualBoxes,
  reviewCount,
  confirmedCount,
  add: addManualBox,
  confirm: confirmManualBox,
  remove: removeManualBox,
  reset: resetManualBoxes,
} = useManualReview()

let requestToken = 0
let controller: AbortController | null = null

const hasResult = computed(() => status.value === 'success' && result.value !== null)
const isLoading = computed(() => status.value === 'loading')
const autoBoxes = computed(() => result.value?.boxes ?? [])
const currentFileLabel = computed(() => currentFileName.value ?? '尚未选择文件')
const canRetry = computed(() => {
  const current = error.value
  if (!current || current.kind === 'local') {
    return false
  }
  return lastFile.value !== null || (current.kind === 'sample' && currentSampleId.value !== null)
})

const ERROR_HINTS: Record<number, string> = {
  0: '无法连接后端：确认后端已启动，并检查开发/预览代理是否指向正确的 AQUASCOPE_API_BASE。',
  400: '请求内容无法解析：确认图片完整、未损坏，长宽比不超过 1000，且使用单张静态图。',
  413: '文件超过服务端限制（32 MiB 或 2400 万像素）：压缩、裁剪或降低分辨率后重试。',
  415: '图片格式不受支持或包含多帧：只上传单帧 PNG、JPEG、WebP 或 BMP。',
  422: '请求字段不符合要求：必须提供单个 file 字段；重新选择一张图片后再试。',
  500: '推理异常或输出不符合接口约定：记录 X-Request-ID，查看后端日志与模型输出。',
  503: '模型尚未就绪：检查模型权重、加载日志与后端配置，就绪后点击重试。',
}

const DEFAULT_HINT = '请稍后重试；若持续失败，请在启动终端的同一行日志中按 X-Request-ID 排查。'

function hintForStatus(statusCode: number | null): string {
  if (statusCode === null) {
    return '请检查文件后重新选择。'
  }
  return ERROR_HINTS[statusCode] ?? DEFAULT_HINT
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  const kb = bytes / 1024
  if (kb < 1024) {
    return `${kb.toFixed(1)} KB`
  }
  return `${(kb / 1024).toFixed(2)} MB`
}

function isSupportedImage(file: File): boolean {
  const mime = file.type.toLowerCase()
  if (mime) {
    return ACCEPTED_MIME_TYPES.has(mime)
  }
  const lowerName = file.name.toLowerCase()
  return ACCEPTED_EXTENSIONS.some((extension) => lowerName.endsWith(extension))
}

function validateFile(file: File): UiError | null {
  if (!isSupportedImage(file)) {
    return {
      kind: 'local',
      status: null,
      title: '文件不符合要求',
      detail: `「${file.name}」不是支持的静态图片格式。`,
      hint: '仅支持 PNG、JPG、WebP、BMP 单张静态图片，不支持视频或其他文件格式。',
    }
  }
  if (file.size > MAX_FILE_BYTES) {
    return {
      kind: 'local',
      status: null,
      title: '文件不符合要求',
      detail: `文件大小 ${formatFileSize(file.size)}，超过 20 MB 上限。`,
      hint: '请压缩、裁剪或降低分辨率后重试；当前请求不会发送到后端。',
    }
  }
  return null
}

function clearPreviewUrl(): void {
  if (!previewUrl.value) {
    return
  }
  try {
    URL.revokeObjectURL(previewUrl.value)
  } catch {
    // 忽略不支持 object URL 的环境。
  }
  previewUrl.value = null
}

function showPreview(file: File): void {
  clearPreviewUrl()
  try {
    if (typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
      previewUrl.value = URL.createObjectURL(file)
    } else {
      previewUrl.value = null
    }
  } catch {
    previewUrl.value = null
  }
  currentFileName.value = file.name
}

function startRequest(): { token: number; signal: AbortSignal } {
  controller?.abort()
  const nextController = new AbortController()
  controller = nextController
  requestToken += 1
  resetManualBoxes()
  selection.value = null
  result.value = null
  error.value = null
  status.value = 'loading'
  return { token: requestToken, signal: nextController.signal }
}

function toPredictUiError(cause: unknown): UiError {
  const statusCode = cause instanceof PredictError ? cause.status : 0
  let detail = cause instanceof PredictError ? cause.detail : null
  if (!detail && cause instanceof Error) {
    detail = cause.message
  }
  if (!detail) {
    detail =
      statusCode === 0
        ? '网络请求失败，未能连接到后端服务。'
        : `服务端返回 HTTP ${statusCode}，但未提供 detail。`
  }
  return {
    kind: 'predict',
    status: statusCode,
    title: `识别失败（HTTP ${statusCode}）`,
    detail,
    hint: hintForStatus(statusCode),
  }
}

async function runPrediction(file: File, token: number, signal: AbortSignal): Promise<void> {
  try {
    const response = await predictImage(file, signal)
    if (token !== requestToken) {
      return
    }
    result.value = response
    status.value = 'success'
  } catch (cause) {
    if (isAbortError(cause) || token !== requestToken) {
      return
    }
    result.value = null
    error.value = toPredictUiError(cause)
    status.value = 'error'
  }
}

async function predictFile(file: File): Promise<void> {
  lastFile.value = file
  const { token, signal } = startRequest()
  await runPrediction(file, token, signal)
}

async function acceptFile(file: File): Promise<void> {
  const problem = validateFile(file)
  if (problem) {
    error.value = problem
    return
  }
  currentSampleId.value = null
  showPreview(file)
  await predictFile(file)
}

function triggerFileSelect(): void {
  fileInputRef.value?.click()
}

function handleFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) {
    void acceptFile(file)
  }
}

function handleDragOver(event: DragEvent): void {
  event.preventDefault()
  isDragging.value = true
}

function handleDragLeave(event: DragEvent): void {
  event.preventDefault()
  isDragging.value = false
}

function handleDrop(event: DragEvent): void {
  event.preventDefault()
  isDragging.value = false
  const file = event.dataTransfer?.files?.[0]
  if (file) {
    void acceptFile(file)
  }
}

async function selectSample(id: string): Promise<void> {
  currentSampleId.value = id
  currentFileName.value = `${id}.png`
  clearPreviewUrl()
  lastFile.value = null
  const { token, signal } = startRequest()

  try {
    const response = await fetch(`/samples/${id}.png`, { signal })
    if (token !== requestToken) {
      return
    }
    if (!response.ok) {
      throw new PredictError(response.status, `无法加载样图 /samples/${id}.png。`)
    }
    const blob = await response.blob()
    if (token !== requestToken) {
      return
    }
    const file = new File([blob], `${id}.png`, { type: blob.type || 'image/png' })
    showPreview(file)
    lastFile.value = file
    await runPrediction(file, token, signal)
  } catch (cause) {
    if (isAbortError(cause) || token !== requestToken) {
      return
    }
    const statusCode = cause instanceof PredictError ? cause.status : 0
    const detail =
      cause instanceof PredictError && cause.detail
        ? cause.detail
        : '无法读取内置样图文件。'
    result.value = null
    error.value = {
      kind: 'sample',
      status: statusCode,
      title: `样图加载失败（HTTP ${statusCode}）`,
      detail,
      hint:
        statusCode === 404
          ? '确认 frontend/public/samples 下存在对应样图，并已随 Vite 启动被正确提供。'
          : '检查静态资源服务、开发代理与网络连接后重试。',
    }
    status.value = 'error'
  }
}

function retryLast(): void {
  const current = error.value
  if (current?.kind === 'sample' && currentSampleId.value) {
    void selectSample(currentSampleId.value)
    return
  }
  if (lastFile.value) {
    void predictFile(lastFile.value)
  }
}

function handleDraw(rect: RectTuple): void {
  const box: ManualBox = addManualBox(rect)
  selection.value = { kind: 'manual', id: box.id }
}

function handleSelect(next: Selection | null): void {
  selection.value = next
}

function handleConfirm(id: string): void {
  confirmManualBox(id)
  selection.value = { kind: 'manual', id }
}

function handleRemove(id: string): void {
  removeManualBox(id)
  if (selection.value?.kind === 'manual' && selection.value.id === id) {
    selection.value = null
  }
}

onBeforeUnmount(() => {
  controller?.abort()
  clearPreviewUrl()
})
</script>

<template>
  <section class="card workbench" aria-labelledby="workbench-title">
    <header class="workbench-header">
      <div class="workbench-heading">
        <div class="title-line">
          <h2 id="workbench-title" class="workbench-title">单图检测与人工复核</h2>
          <EngineBadge :health="health" />
        </div>
        <p class="workbench-desc">
          上传单张静态显微图或选择内置样图，调用 <code>POST /api/predict</code>
          获取目标/干扰计数。识别后可拖拽补充手动待复核框，手动框不影响自动计数。
        </p>
      </div>
    </header>

    <SampleGallery :current-id="currentSampleId" @select="selectSample" />

    <div class="upload-row">
      <div
        class="dropzone"
        :class="{ 'is-dragging': isDragging, 'has-file': currentFileName !== null }"
        data-testid="dropzone"
        role="button"
        tabindex="0"
        aria-label="点击或拖拽单张静态显微图片到此处"
        @click="triggerFileSelect"
        @keydown.enter.prevent="triggerFileSelect"
        @keydown.space.prevent="triggerFileSelect"
        @dragover.prevent="handleDragOver"
        @dragleave.prevent="handleDragLeave"
        @drop.prevent="handleDrop"
      >
        <svg
          class="dropzone-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.6"
          aria-hidden="true"
        >
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <circle cx="9" cy="10" r="1.5" />
          <path d="M21 16l-5-5-4 4-2-2-7 7" />
        </svg>
        <span class="dropzone-copy">
          <span class="dropzone-title">
            {{ currentFileName ? '更换图片' : '点击选择或拖拽单张静态图片' }}
          </span>
          <span class="dropzone-hint">PNG / JPG / WebP / BMP · 单张 ≤ 20 MB</span>
        </span>
        <span class="current-file" data-testid="current-file" :title="currentFileLabel">
          {{ currentFileLabel }}
        </span>
      </div>
      <input
        ref="fileInputRef"
        type="file"
        class="sr-only"
        data-testid="upload-input"
        :accept="INPUT_ACCEPT"
        aria-label="选择静态显微图片文件"
        @change="handleFileChange"
      />
    </div>

    <div v-if="error" class="error-banner" data-testid="error-banner" role="alert">
      <div class="error-heading">
        <strong class="error-title" data-testid="error-title">{{ error.title }}</strong>
        <span v-if="error.status !== null" class="error-status">HTTP {{ error.status }}</span>
      </div>
      <p class="error-detail" data-testid="error-detail">{{ error.detail }}</p>
      <p class="error-hint">{{ error.hint }}</p>
      <div v-if="canRetry" class="error-actions">
        <button type="button" class="btn btn-primary" data-testid="retry-button" @click="retryLast">
          重试上次文件
        </button>
      </div>
    </div>

    <SummaryBar
      :result="result"
      :has-result="hasResult"
      :review-count="reviewCount"
      :confirmed-count="confirmedCount"
    />

    <div class="workbench-body">
      <div
        class="stage-column"
        :class="{ 'is-dragging': isDragging }"
        @dragover.prevent="handleDragOver"
        @dragleave.prevent="handleDragLeave"
        @drop.prevent="handleDrop"
      >
        <ImageStage
          :image-url="previewUrl"
          :image-name="currentFileName"
          :result="result"
          :manual-boxes="manualBoxes"
          :selected="selection"
          :mode="mode"
          :loading="isLoading"
          @update:mode="mode = $event"
          @draw="handleDraw"
          @select="handleSelect"
        />
        <p
          v-if="result && (result.rejectedBoxes.length || result.duplicateBoxes.length)"
          class="stage-footnote"
        >
          模型复核剔除 {{ result.rejectedBoxes.length }} 个、去重
          {{ result.duplicateBoxes.length }} 个框，未计入目标/干扰统计。
        </p>
      </div>

      <BoxReviewList
        :auto-boxes="autoBoxes"
        :manual-boxes="manualBoxes"
        :selected="selection"
        :ready="hasResult"
        :loading="isLoading"
        @select="handleSelect"
        @confirm="handleConfirm"
        @remove="handleRemove"
      />
    </div>
  </section>
</template>

<style scoped>
.workbench {
  padding: 1.35rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  min-width: 0;
}

.workbench-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
}

.workbench-heading {
  min-width: 0;
}

.title-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
}

.workbench-title {
  margin: 0;
  font-size: 1.18rem;
  font-weight: 600;
  color: var(--text-primary);
}

.workbench-desc {
  margin: 0.3rem 0 0;
  max-width: 68ch;
  font-size: 0.87rem;
  color: var(--text-secondary);
}

.workbench-desc code {
  padding: 0.05rem 0.3rem;
  border-radius: 4px;
  background-color: var(--bg-subtle);
  font-size: 0.86em;
}

.upload-row {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.dropzone {
  display: flex;
  align-items: center;
  gap: 0.8rem;
  padding: 0.85rem 1rem;
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background-color: var(--bg-subtle);
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.dropzone:hover,
.dropzone.is-dragging,
.stage-column.is-dragging .stage-canvas {
  border-color: var(--accent-primary);
}

.dropzone:hover,
.dropzone.is-dragging {
  background-color: var(--accent-soft);
}

.dropzone:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
}

.dropzone.has-file {
  padding: 0.6rem 0.9rem;
}

.dropzone-icon {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  color: var(--accent-primary);
}

.dropzone-copy {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  min-width: 0;
  flex: 1 1 auto;
}

.dropzone-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--text-primary);
}

.dropzone-hint {
  font-size: 0.76rem;
  color: var(--text-muted);
}

.current-file {
  flex: 0 1 auto;
  max-width: 260px;
  padding: 0.2rem 0.55rem;
  border-radius: 999px;
  border: 1px solid var(--border-default);
  background-color: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.76rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.error-banner {
  padding: 0.85rem 1rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--danger-border);
  background-color: var(--danger-bg);
  color: var(--danger-text);
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.error-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.error-title {
  font-size: 0.94rem;
  font-weight: 700;
}

.error-status {
  padding: 0.05rem 0.45rem;
  border-radius: 999px;
  border: 1px solid var(--danger-border);
  background-color: #ffffff;
  font-size: 0.7rem;
  font-weight: 600;
}

.error-detail {
  margin: 0;
  font-size: 0.86rem;
  overflow-wrap: anywhere;
}

.error-hint {
  margin: 0;
  font-size: 0.8rem;
  color: #7a271a;
}

.error-actions {
  margin-top: 0.35rem;
}

.workbench-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 320px);
  gap: 1rem;
  align-items: start;
}

.stage-column {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 0;
}

.stage-footnote {
  margin: 0;
  font-size: 0.76rem;
  color: var(--text-muted);
}

@media (max-width: 1360px) {
  .workbench-body {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 720px) {
  .workbench {
    padding: 1rem;
  }

  .dropzone {
    flex-wrap: wrap;
  }

  .current-file {
    max-width: 100%;
  }
}
</style>
