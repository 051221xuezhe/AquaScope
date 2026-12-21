<script setup lang="ts">
import type { BoxLabel, ManualBox, PredictionBox, Selection } from '../lib/types'

const props = defineProps<{
  autoBoxes: PredictionBox[]
  manualBoxes: ManualBox[]
  selected: Selection | null
  ready: boolean
  loading: boolean
}>()

const emit = defineEmits<{
  (event: 'select', selection: Selection | null): void
  (event: 'confirm', id: string): void
  (event: 'remove', id: string): void
}>()

function isSelected(kind: 'auto' | 'manual', id: number | string): boolean {
  return props.selected?.kind === kind && props.selected.id === id
}

function labelText(label: BoxLabel): string {
  return label === 'target' ? '目标' : '干扰'
}

function scoreText(score: number): string {
  return score.toFixed(2)
}

function selectAuto(id: number): void {
  emit('select', { kind: 'auto', id })
}

function selectManual(id: string): void {
  emit('select', { kind: 'manual', id })
}
</script>

<template>
  <aside class="review-panel card" aria-labelledby="review-title">
    <header class="review-header">
      <div>
        <h2 id="review-title" class="review-title">检测框复核</h2>
        <p class="review-desc">点击行选中，选中框会在图上以白色描边并显示标签。</p>
      </div>
      <span v-if="ready" class="review-total">
        {{ autoBoxes.length }} 自动 · {{ manualBoxes.length }} 手动
      </span>
    </header>

    <template v-if="ready">
      <section class="review-section" aria-labelledby="auto-section-title">
        <div class="section-heading">
          <h3 id="auto-section-title" class="section-title">自动检测</h3>
          <span class="section-count">{{ autoBoxes.length }}</span>
        </div>

        <div class="review-list" data-testid="auto-box-list">
          <div
            v-for="box in autoBoxes"
            :key="box.id"
            class="review-row"
            :class="{ 'is-selected': isSelected('auto', box.id) }"
            :data-testid="`box-${box.id}`"
            role="button"
            tabindex="0"
            :aria-pressed="isSelected('auto', box.id)"
            @click="selectAuto(box.id)"
            @keydown.enter.prevent="selectAuto(box.id)"
            @keydown.space.prevent="selectAuto(box.id)"
          >
            <span class="row-id">#{{ box.id }}</span>
            <span class="row-main">
              <span class="row-title">
                <span class="label-dot" :class="`is-${box.label}`" aria-hidden="true" />
                {{ labelText(box.label) }}
              </span>
              <span class="row-meta">
                分数 {{ scoreText(box.score) }}
                <template v-if="box.verifier"> · 复核 {{ box.verifier }}</template>
              </span>
              <span v-if="box.className" class="row-meta">
                分类 {{ box.className
                }}<template v-if="box.classScore !== null">
                  （{{ scoreText(box.classScore) }}）</template
                >
              </span>
            </span>
          </div>
        </div>

        <p v-if="autoBoxes.length === 0" class="empty-state" data-testid="auto-empty">
          本次没有保留的自动检测框。
        </p>
      </section>

      <section class="review-section" aria-labelledby="manual-section-title">
        <div class="section-heading">
          <h3 id="manual-section-title" class="section-title">手动标记</h3>
          <span class="section-count">{{ manualBoxes.length }}</span>
        </div>

        <div class="review-list" data-testid="manual-box-list">
          <div
            v-for="box in manualBoxes"
            :key="box.id"
            class="review-row is-manual"
            :class="{ 'is-selected': isSelected('manual', box.id) }"
            :data-testid="`manual-${box.id}`"
            role="button"
            tabindex="0"
            :aria-pressed="isSelected('manual', box.id)"
            @click="selectManual(box.id)"
            @keydown.enter.prevent="selectManual(box.id)"
            @keydown.space.prevent="selectManual(box.id)"
          >
            <span class="row-id">{{ box.id }}</span>
            <span class="row-main">
              <span class="row-title">
                <span class="label-dot" :class="box.confirmed ? 'is-confirmed' : 'is-manual'" aria-hidden="true" />
                手动框
              </span>
              <span class="row-meta">
                坐标 {{ Math.round(box.xyxy[0]) }},{{ Math.round(box.xyxy[1]) }} →
                {{ Math.round(box.xyxy[2]) }},{{ Math.round(box.xyxy[3]) }}
              </span>
              <span class="row-meta">
                <span class="review-state" :class="{ 'is-confirmed': box.confirmed }">
                  {{ box.confirmed ? '已确认' : '待复核' }}
                </span>
              </span>
            </span>
            <span class="row-actions">
              <button
                type="button"
                class="btn btn-sm btn-secondary"
                :data-testid="`confirm-${box.id}`"
                :disabled="box.confirmed"
                @click.stop="emit('confirm', box.id)"
              >
                {{ box.confirmed ? '已确认' : '确认' }}
              </button>
              <button
                type="button"
                class="btn btn-sm btn-danger"
                :data-testid="`delete-${box.id}`"
                @click.stop="emit('remove', box.id)"
              >
                删除
              </button>
            </span>
          </div>
        </div>

        <p v-if="manualBoxes.length === 0" class="empty-state" data-testid="manual-empty">
          尚未手动标记。切换到“绘框标记”后在图上拖拽即可补充待复核框。
        </p>
      </section>
    </template>

    <div v-else class="review-disabled">
      <p>
        {{ loading ? '正在识别，请稍候…' : '上传图片并完成识别后，这里会显示自动检测与手动标记。' }}
      </p>
    </div>
  </aside>
</template>

<style scoped>
.review-panel {
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.9rem;
  min-width: 0;
}

.review-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.5rem;
}

.review-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
  color: var(--text-primary);
}

.review-desc {
  margin: 0.2rem 0 0;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.review-total {
  padding: 0.15rem 0.5rem;
  border-radius: 999px;
  background-color: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 0.74rem;
  white-space: nowrap;
}

.review-section {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding-bottom: 0.3rem;
  border-bottom: 1px solid var(--border-default);
}

.section-title {
  margin: 0;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.section-count {
  min-width: 22px;
  padding: 0 0.35rem;
  border-radius: 999px;
  background-color: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 0.73rem;
  text-align: center;
}

.review-list {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  max-height: 290px;
  overflow-y: auto;
  padding-right: 2px;
}

.review-row {
  display: flex;
  align-items: flex-start;
  gap: 0.55rem;
  padding: 0.45rem 0.55rem;
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  background-color: var(--bg-surface);
  cursor: pointer;
  text-align: left;
  transition:
    border-color 0.12s ease,
    background-color 0.12s ease;
}

.review-row:hover {
  border-color: var(--border-strong);
  background-color: var(--bg-subtle);
}

.review-row:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 1px;
}

.review-row.is-selected {
  border-color: var(--accent-primary);
  background-color: var(--accent-soft);
  box-shadow: inset 0 0 0 1px var(--accent-primary);
}

.row-id {
  flex: 0 0 auto;
  min-width: 34px;
  font-size: 0.76rem;
  font-weight: 700;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
  padding-top: 0.05rem;
}

.row-main {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  min-width: 0;
  flex: 1 1 auto;
}

.row-title {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--text-primary);
}

.label-dot {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex: 0 0 auto;
}

.label-dot.is-target {
  background-color: #22c55e;
}

.label-dot.is-non-target {
  background-color: #f97316;
}

.label-dot.is-manual {
  border: 1.5px dashed #3b82f6;
  background-color: transparent;
}

.label-dot.is-confirmed {
  background-color: #06b6d4;
}

.row-meta {
  font-size: 0.72rem;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}

.review-state {
  display: inline-flex;
  padding: 0 0.35rem;
  border-radius: 999px;
  background-color: #eff6ff;
  color: #1d4ed8;
  font-size: 0.7rem;
  font-weight: 600;
}

.review-state.is-confirmed {
  background-color: #ecfeff;
  color: #0e7490;
}

.row-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 0.3rem;
}

.empty-state {
  margin: 0;
  padding: 0.65rem 0.7rem;
  border: 1px dashed var(--border-default);
  border-radius: var(--radius-md);
  background-color: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 0.78rem;
}

.review-disabled {
  padding: 1.4rem 0.8rem;
  border: 1px dashed var(--border-default);
  border-radius: var(--radius-md);
  background-color: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 0.84rem;
  text-align: center;
}

.review-disabled p {
  margin: 0;
}
</style>
