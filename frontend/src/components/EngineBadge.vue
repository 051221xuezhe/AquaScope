<script setup lang="ts">
import { computed } from 'vue'
import type { HealthState } from '../lib/types'

const props = defineProps<{
  health: HealthState | null
}>()

const label = computed(() => {
  if (!props.health) {
    return '引擎状态未知'
  }
  if (props.health.modelLoaded === true) {
    return '模型已加载'
  }
  if (props.health.modelLoaded === false) {
    return '模型未加载'
  }
  return '引擎状态未知'
})

const tone = computed(() => {
  if (props.health?.modelLoaded === true) {
    return 'is-ready'
  }
  if (props.health?.modelLoaded === false) {
    return 'is-down'
  }
  return 'is-unknown'
})

const deviceLabel = computed(() => props.health?.device ?? 'device 未知')

const title = computed(() => {
  const parts = [props.health?.name ? `服务：${props.health.name}` : '服务名称未报告']
  if (props.health?.models.length) {
    parts.push(`模型：${props.health.models.join('、')}`)
  }
  return parts.join('；')
})
</script>

<template>
  <span class="engine-badge" :class="tone" :title="title" data-testid="engine-badge">
    <span class="engine-dot" aria-hidden="true" />
    <span class="engine-label">{{ label }}</span>
    <span class="engine-device">{{ deviceLabel }}</span>
  </span>
</template>

<style scoped>
.engine-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.28rem 0.65rem;
  border-radius: 999px;
  border: 1px solid transparent;
  font-size: 0.78rem;
  font-weight: 600;
  white-space: nowrap;
}

.engine-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background-color: currentColor;
  flex: 0 0 auto;
}

.engine-device {
  padding-left: 0.45rem;
  border-left: 1px solid currentColor;
  font-weight: 500;
  opacity: 0.78;
}

.is-ready {
  border-color: var(--status-ok-border);
  background-color: var(--status-ok-bg);
  color: var(--status-ok-text);
}

.is-down {
  border-color: var(--danger-border);
  background-color: var(--danger-bg);
  color: var(--danger-text);
}

.is-unknown {
  border-color: var(--status-warn-border);
  background-color: var(--status-warn-bg);
  color: var(--status-warn-text);
}
</style>
