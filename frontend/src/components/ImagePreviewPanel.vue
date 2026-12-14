<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'

interface SelectedImageMeta {
  name: string
  sizeBytes: number
  mimeType: string
  width: number | null
  height: number | null
}

const ACCEPTED_MIME_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/webp',
  'image/bmp',
])
const ACCEPTED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.bmp']
const INPUT_ACCEPT = 'image/png,image/jpeg,image/webp,image/bmp'

const fileInputRef = ref<HTMLInputElement | null>(null)
const previewUrl = ref<string | null>(null)
const imageMeta = ref<SelectedImageMeta | null>(null)
const errorMessage = ref('')
const isDragging = ref(false)

function isSupportedStaticImage(file: File): boolean {
  const mime = file.type.toLowerCase()
  if (mime) {
    return ACCEPTED_MIME_TYPES.has(mime)
  }

  const lowerName = file.name.toLowerCase()
  return ACCEPTED_EXTENSIONS.some((ext) => lowerName.endsWith(ext))
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  const kb = bytes / 1024
  if (kb < 1024) {
    return `${kb.toFixed(1)} KB`
  }
  const mb = kb / 1024
  return `${mb.toFixed(2)} MB`
}

function revokeCurrentUrl(): void {
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = null
  }
}

function loadSelectedFile(file: File): void {
  if (!isSupportedStaticImage(file)) {
    errorMessage.value =
      '仅支持 PNG、JPG、WebP、BMP 格式的静态图片文件，不支持视频或其他文件格式。'
    return
  }

  errorMessage.value = ''
  revokeCurrentUrl()
  previewUrl.value = URL.createObjectURL(file)
  imageMeta.value = {
    name: file.name,
    sizeBytes: file.size,
    mimeType: file.type || '静态图片',
    width: null,
    height: null,
  }
}

function triggerFileSelect(): void {
  fileInputRef.value?.click()
}

function handleFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) {
    loadSelectedFile(file)
  }
  input.value = ''
}

function handleDragOver(): void {
  isDragging.value = true
}

function handleDragLeave(): void {
  isDragging.value = false
}

function handleDrop(event: DragEvent): void {
  isDragging.value = false
  const file = event.dataTransfer?.files?.[0]
  if (file) {
    loadSelectedFile(file)
  }
}

function handleImageLoad(event: Event): void {
  const img = event.target as HTMLImageElement
  if (imageMeta.value) {
    imageMeta.value = {
      ...imageMeta.value,
      width: img.naturalWidth,
      height: img.naturalHeight,
    }
  }
}

function handleImageError(): void {
  revokeCurrentUrl()
  imageMeta.value = null
  errorMessage.value = '图像无法解析，请确认所选文件未损坏且为有效的静态图片。'
}

function removeImage(): void {
  revokeCurrentUrl()
  imageMeta.value = null
  errorMessage.value = ''
  if (fileInputRef.value) {
    fileInputRef.value.value = ''
  }
}

onBeforeUnmount(() => {
  revokeCurrentUrl()
})
</script>

<template>
  <section class="card preview-panel" aria-labelledby="preview-panel-title">
    <div class="panel-header">
      <div>
        <h2 id="preview-panel-title" class="panel-title">静态显微图像本地预览</h2>
        <p class="panel-desc">
          选择单张本地静态显微图进行查看。图像仅在浏览器本地加载，不会上传至服务器。
        </p>
      </div>
      <div class="panel-actions">
        <button type="button" class="btn btn-primary" @click="triggerFileSelect">
          {{ previewUrl ? '更换图片' : '选择静态图片' }}
        </button>
        <button
          v-if="previewUrl"
          type="button"
          class="btn btn-danger"
          @click="removeImage"
        >
          移除图片
        </button>
      </div>
    </div>

    <input
      ref="fileInputRef"
      type="file"
      class="sr-only"
      :accept="INPUT_ACCEPT"
      aria-label="选择静态显微图片文件"
      @change="handleFileChange"
    />

    <p v-if="errorMessage" class="error-banner" role="alert">
      {{ errorMessage }}
    </p>

    <div
      v-if="!previewUrl"
      class="dropzone"
      :class="{ 'dropzone-active': isDragging }"
      role="button"
      tabindex="0"
      aria-label="点击或拖拽静态显微图片到此处"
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
      <p class="dropzone-title">点击选择或拖拽单张静态显微图片至此处</p>
      <p class="dropzone-hint">支持 PNG、JPG、WebP、BMP 静态格式（不支持视频）</p>
    </div>

    <div v-else class="preview-workspace">
      <div
        class="image-stage"
        :class="{ 'image-stage-dragging': isDragging }"
        @dragover.prevent="handleDragOver"
        @dragleave.prevent="handleDragLeave"
        @drop.prevent="handleDrop"
      >
        <img
          :src="previewUrl"
          :alt="imageMeta ? `显微图像预览：${imageMeta.name}` : '静态显微图像预览'"
          class="preview-image"
          @load="handleImageLoad"
          @error="handleImageError"
        />
      </div>

      <dl v-if="imageMeta" class="meta-grid" aria-label="图片文件信息">
        <div class="meta-item">
          <dt>文件名</dt>
          <dd :title="imageMeta.name">{{ imageMeta.name }}</dd>
        </div>
        <div class="meta-item">
          <dt>分辨率</dt>
          <dd>
            {{
              imageMeta.width && imageMeta.height
                ? `${imageMeta.width} × ${imageMeta.height} px`
                : '读取中...'
            }}
          </dd>
        </div>
        <div class="meta-item">
          <dt>文件大小</dt>
          <dd>{{ formatFileSize(imageMeta.sizeBytes) }}</dd>
        </div>
        <div class="meta-item">
          <dt>文件类型</dt>
          <dd>{{ imageMeta.mimeType }}</dd>
        </div>
      </dl>
    </div>
  </section>
</template>

<style scoped>
.preview-panel {
  padding: 1.5rem;
}

.panel-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 1.25rem;
}

.panel-title {
  margin: 0;
  font-size: 1.15rem;
  font-weight: 600;
  color: var(--text-primary);
}

.panel-desc {
  margin: 0.3rem 0 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.panel-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.65rem;
}

.error-banner {
  margin: 0 0 1rem;
  padding: 0.75rem 1rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--danger-border);
  background-color: var(--danger-bg);
  color: var(--danger-text);
  font-size: 0.9rem;
}

.dropzone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  min-height: 300px;
  padding: 2.25rem 1.5rem;
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background-color: var(--bg-subtle);
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.dropzone:hover,
.dropzone-active {
  border-color: var(--accent-primary);
  background-color: var(--accent-soft);
}

.dropzone:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
}

.dropzone-icon {
  width: 44px;
  height: 44px;
  color: var(--accent-primary);
  margin-bottom: 0.85rem;
}

.dropzone-title {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--text-primary);
}

.dropzone-hint {
  margin: 0.35rem 0 0;
  font-size: 0.86rem;
  color: var(--text-muted);
}

.preview-workspace {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.image-stage {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 320px;
  max-height: 540px;
  padding: 1rem;
  border-radius: var(--radius-md);
  background-color: var(--bg-stage);
  border: 1px solid var(--border-default);
  overflow: hidden;
}

.image-stage-dragging {
  outline: 2px dashed var(--accent-primary);
  outline-offset: -4px;
}

.preview-image {
  display: block;
  max-width: 100%;
  max-height: 500px;
  width: auto;
  height: auto;
  object-fit: contain;
  border-radius: 4px;
}

.meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 0.75rem;
  margin: 0;
  padding: 0.95rem 1rem;
  border-radius: var(--radius-md);
  background-color: var(--bg-subtle);
  border: 1px solid var(--border-default);
}

.meta-item {
  min-width: 0;
}

.meta-item dt {
  font-size: 0.78rem;
  color: var(--text-muted);
  margin-bottom: 0.15rem;
}

.meta-item dd {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
