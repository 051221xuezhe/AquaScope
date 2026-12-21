<script setup lang="ts">
import { onMounted, ref } from 'vue'
import ModelStatusNotice from './components/ModelStatusNotice.vue'
import PredictionWorkbench from './components/PredictionWorkbench.vue'
import { fetchHealth } from './lib/api'
import type { HealthState } from './lib/types'

const health = ref<HealthState | null>(null)

onMounted(async () => {
  health.value = await fetchHealth()
})
</script>

<template>
  <div class="page-shell">
    <header class="welcome-header card">
      <div class="brand-row">
        <div class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <circle cx="11" cy="11" r="6.5" />
            <circle cx="11" cy="11" r="2.5" />
            <path d="M16 16l4.5 4.5" stroke-linecap="round" />
          </svg>
        </div>
        <div class="brand-copy">
          <div class="title-line">
            <h1 class="brand-title">AquaScope</h1>
            <span class="phase-tag">静态显微图预测工作台</span>
          </div>
          <p class="welcome-subtitle">
            水生浮游植物显微图像识别与计数课程项目。上传单张静态图调用识别接口，查看目标/干扰计数与检测框，并在图上补充人工复核标记。
          </p>
        </div>
      </div>
    </header>

    <main class="workspace-grid">
      <PredictionWorkbench :health="health" />

      <aside class="side-column" aria-label="项目说明">
        <ModelStatusNotice :health="health" />

        <section class="card scope-panel" aria-labelledby="scope-title">
          <h2 id="scope-title" class="scope-title">工作台说明</h2>
          <dl class="scope-list">
            <div>
              <dt>输入类型</dt>
              <dd>单张本地静态显微图像（PNG / JPG / WebP / BMP），不涉及视频流。</dd>
            </div>
            <div>
              <dt>识别与统计</dt>
              <dd>
                通过 <code>POST /api/predict</code> 返回目标数、干扰数、阈值与 EXIF
                校正后的原图尺寸；计数只在成功响应后展示。
              </dd>
            </div>
            <div>
              <dt>人工复核</dt>
              <dd>
                切到「绘框标记」可拖拽生成手动框，计入待复核；确认与删除仅影响手动复核统计。
              </dd>
            </div>
            <div>
              <dt>错误排查</dt>
              <dd>4xx/5xx 与网络失败会展示状态、detail 与排查提示，并允许重试上次文件。</dd>
            </div>
          </dl>
        </section>
      </aside>
    </main>

    <footer class="page-footer">
      AquaScope · 水生浮游植物静态显微图像识别与计数课程项目
    </footer>
  </div>
</template>

<style scoped>
.page-shell {
  max-width: 1400px;
  margin: 0 auto;
  padding: 1.5rem 1.25rem 2.25rem;
  display: flex;
  flex-direction: column;
  gap: 1.1rem;
}

.welcome-header {
  padding: 1.35rem 1.6rem;
}

.brand-row {
  display: flex;
  align-items: flex-start;
  gap: 1rem;
}

.brand-mark {
  flex: 0 0 auto;
  width: 46px;
  height: 46px;
  border-radius: 12px;
  background-color: var(--accent-soft);
  color: var(--accent-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.brand-mark svg {
  width: 24px;
  height: 24px;
}

.brand-copy {
  min-width: 0;
}

.title-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.65rem;
}

.brand-title {
  margin: 0;
  font-size: 1.45rem;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--text-primary);
}

.phase-tag {
  display: inline-flex;
  align-items: center;
  padding: 0.15rem 0.6rem;
  border-radius: 999px;
  background-color: var(--accent-soft);
  color: var(--accent-primary);
  font-size: 0.78rem;
  font-weight: 600;
}

.welcome-subtitle {
  margin: 0.45rem 0 0;
  max-width: 90ch;
  font-size: 0.93rem;
  color: var(--text-secondary);
}

.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 330px);
  gap: 1.1rem;
  align-items: start;
}

.side-column {
  display: flex;
  flex-direction: column;
  gap: 1.1rem;
  min-width: 0;
}

.scope-panel {
  padding: 1.35rem;
}

.scope-title {
  margin: 0 0 0.85rem;
  font-size: 1.04rem;
  font-weight: 600;
  color: var(--text-primary);
}

.scope-list {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.scope-list dt {
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 0.15rem;
}

.scope-list dd {
  margin: 0;
  font-size: 0.86rem;
  color: var(--text-secondary);
}

.scope-list code {
  padding: 0.04rem 0.28rem;
  border-radius: 4px;
  background-color: var(--bg-subtle);
  font-size: 0.9em;
}

.page-footer {
  text-align: center;
  font-size: 0.82rem;
  color: var(--text-muted);
  padding-top: 0.2rem;
}

@media (max-width: 1080px) {
  .workspace-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .side-column {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  }
}

@media (max-width: 720px) {
  .page-shell {
    padding: 1rem 0.85rem 1.75rem;
  }

  .welcome-header {
    padding: 1.1rem 1.15rem;
  }

  .brand-mark {
    width: 38px;
    height: 38px;
  }
}
</style>
