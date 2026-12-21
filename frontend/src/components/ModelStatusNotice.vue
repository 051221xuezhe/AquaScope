<script setup lang="ts">
import { computed } from 'vue'
import type { HealthState } from '../lib/types'

const props = defineProps<{
  health: HealthState | null
}>()

const state = computed<'ready' | 'down' | 'unknown'>(() => {
  if (!props.health) {
    return 'unknown'
  }
  if (props.health.modelLoaded === true) {
    return 'ready'
  }
  if (props.health.modelLoaded === false) {
    return 'down'
  }
  return 'unknown'
})

const badgeText = computed(() => {
  if (state.value === 'ready') {
    return '模型已加载'
  }
  if (state.value === 'down') {
    return '模型未加载'
  }
  return '引擎状态未知'
})

const deviceText = computed(() => props.health?.device ?? '未报告')
const serviceText = computed(() => props.health?.name ?? '未报告')
const modelsText = computed(() =>
  props.health?.models.length ? props.health.models.join('、') : '未报告',
)
</script>

<template>
  <section class="card notice-panel" aria-labelledby="model-notice-title">
    <div class="notice-header">
      <span class="status-badge" :class="`is-${state}`">{{ badgeText }}</span>
      <h2 id="model-notice-title" class="notice-title">识别引擎状态</h2>
    </div>

    <template v-if="state === 'ready'">
      <p class="notice-lead">
        <code>/api/health</code> 报告识别模型已就绪，可以上传图片并发送预测请求。
      </p>
      <dl class="notice-meta">
        <div>
          <dt>服务</dt>
          <dd>{{ serviceText }}</dd>
        </div>
        <div>
          <dt>设备</dt>
          <dd>{{ deviceText }}</dd>
        </div>
        <div>
          <dt>模型</dt>
          <dd>{{ modelsText }}</dd>
        </div>
      </dl>
      <ul class="notice-list">
        <li>预测会以单张静态图上传，返回 EXIF 校正后的原图坐标。</li>
        <li>手动框只用于人工复核，不改变后端返回的目标/干扰计数。</li>
        <li>若接口返回 4xx/5xx，页面会保留错误详情与按状态给出的排查提示。</li>
      </ul>
    </template>

    <template v-else-if="state === 'down'">
      <p class="notice-lead">
        后端服务可以访问，但 <code>/api/health</code> 报告模型尚未加载；此时预测请求会返回
        503。
      </p>
      <ul class="notice-list">
        <li>确认模型权重已还原、模型目录配置正确，并查看后端启动日志。</li>
        <li>修复后重启后端服务，再刷新本页读取新的引擎状态。</li>
        <li>在模型就绪前，页面会保持“计数为 —”的错误态，不会展示 0 目标。</li>
      </ul>
    </template>

    <template v-else>
      <p class="notice-lead">
        无法读取 <code>/api/health</code>，可能后端未启动、代理不可用或请求超时。
      </p>
      <ul class="notice-list">
        <li>启动后端后刷新页面；开发环境默认代理到 127.0.0.1:8000。</li>
        <li>仍可尝试上传，成功与否取决于后端与代理的实际状态。</li>
        <li>网络失败会以“识别失败（HTTP 0）”提示，并保留重试入口。</li>
      </ul>
    </template>
  </section>
</template>

<style scoped>
.notice-panel {
  padding: 1.4rem;
}

.notice-header {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.55rem;
  margin-bottom: 0.85rem;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  padding: 0.2rem 0.65rem;
  border-radius: 999px;
  border: 1px solid transparent;
  font-size: 0.8rem;
  font-weight: 600;
}

.status-badge.is-ready {
  border-color: var(--status-ok-border);
  background-color: var(--status-ok-bg);
  color: var(--status-ok-text);
}

.status-badge.is-down {
  border-color: var(--danger-border);
  background-color: var(--danger-bg);
  color: var(--danger-text);
}

.status-badge.is-unknown {
  border-color: var(--status-warn-border);
  background-color: var(--status-warn-bg);
  color: var(--status-warn-text);
}

.notice-title {
  margin: 0;
  font-size: 1.08rem;
  font-weight: 600;
  color: var(--text-primary);
}

.notice-lead {
  margin: 0 0 0.9rem;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.notice-lead code {
  padding: 0.05rem 0.3rem;
  border-radius: 4px;
  background-color: var(--bg-subtle);
  font-size: 0.82em;
}

.notice-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 0.65rem;
  margin: 0 0 0.9rem;
  padding: 0.8rem;
  border-radius: var(--radius-md);
  background-color: var(--bg-subtle);
}

.notice-meta dt {
  font-size: 0.75rem;
  color: var(--text-muted);
  margin-bottom: 0.1rem;
}

.notice-meta dd {
  margin: 0;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.notice-list {
  margin: 0;
  padding-left: 1.15rem;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
  font-size: 0.88rem;
  color: var(--text-secondary);
}
</style>
