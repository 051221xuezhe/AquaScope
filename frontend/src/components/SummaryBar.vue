<script setup lang="ts">
import { computed } from 'vue'
import { EMPTY_VALUE, type PredictionResult } from '../lib/types'

const props = defineProps<{
  result: PredictionResult | null
  hasResult: boolean
  reviewCount: number
  confirmedCount: number
}>()

const targetText = computed(() =>
  props.hasResult && props.result ? String(props.result.targetCount) : EMPTY_VALUE,
)
const nonTargetText = computed(() =>
  props.hasResult && props.result ? String(props.result.nonTargetCount) : EMPTY_VALUE,
)
const reviewText = computed(() =>
  props.hasResult ? String(props.reviewCount) : EMPTY_VALUE,
)
const confirmedText = computed(() =>
  props.hasResult ? String(props.confirmedCount) : EMPTY_VALUE,
)
const thresholdText = computed(() =>
  props.hasResult && props.result ? props.result.threshold.toFixed(2) : EMPTY_VALUE,
)
const imageSizeText = computed(() =>
  props.hasResult && props.result
    ? `${props.result.width} × ${props.result.height} px`
    : EMPTY_VALUE,
)
</script>

<template>
  <dl
    class="summary-grid"
    data-testid="counts"
    aria-label="识别统计"
    aria-live="polite"
  >
    <div class="summary-item is-target">
      <dt>目标数</dt>
      <dd data-testid="count-target">{{ targetText }}</dd>
    </div>
    <div class="summary-item is-non-target">
      <dt>干扰数</dt>
      <dd data-testid="count-non-target">{{ nonTargetText }}</dd>
    </div>
    <div class="summary-item is-review">
      <dt>待复核</dt>
      <dd data-testid="count-review">{{ reviewText }}</dd>
    </div>
    <div class="summary-item is-confirmed">
      <dt>已确认</dt>
      <dd data-testid="count-confirmed">{{ confirmedText }}</dd>
    </div>
    <div class="summary-item">
      <dt>阈值</dt>
      <dd data-testid="threshold-value">{{ thresholdText }}</dd>
    </div>
    <div class="summary-item">
      <dt>原图尺寸</dt>
      <dd data-testid="image-size">{{ imageSizeText }}</dd>
    </div>
  </dl>
</template>

<style scoped>
.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 0.6rem;
  margin: 0;
}

.summary-item {
  padding: 0.55rem 0.7rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-default);
  background-color: var(--bg-subtle);
  min-width: 0;
}

.summary-item dt {
  font-size: 0.74rem;
  color: var(--text-muted);
  margin-bottom: 0.1rem;
  white-space: nowrap;
}

.summary-item dd {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 650;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.summary-item.is-target {
  border-color: #bbf7d0;
  background-color: #f0fdf4;
}

.summary-item.is-target dd {
  color: #15803d;
}

.summary-item.is-non-target {
  border-color: #fed7aa;
  background-color: #fff7ed;
}

.summary-item.is-non-target dd {
  color: #c2410c;
}

.summary-item.is-review {
  border-color: #bfdbfe;
  background-color: #eff6ff;
}

.summary-item.is-review dd {
  color: #1d4ed8;
}

.summary-item.is-confirmed {
  border-color: #a5f3fc;
  background-color: #ecfeff;
}

.summary-item.is-confirmed dd {
  color: #0e7490;
}
</style>
