<script setup lang="ts">
import ImagePreviewPanel from './components/ImagePreviewPanel.vue'
import ModelStatusNotice from './components/ModelStatusNotice.vue'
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
        <div>
          <div class="title-line">
            <h1 class="brand-title">AquaScope</h1>
            <span class="phase-tag">静态显微图前端</span>
          </div>
          <p class="welcome-subtitle">
            水生浮游植物显微图像识别与计数课程项目工作台。当前版本仅支持静态显微图像的本地预览与移除。
          </p>
        </div>
      </div>
    </header>

    <main class="workspace-grid">
      <ImagePreviewPanel />

      <aside class="side-column" aria-label="项目说明">
        <ModelStatusNotice />

        <section class="card scope-panel" aria-labelledby="scope-title">
          <h2 id="scope-title" class="scope-title">当前功能边界</h2>
          <dl class="scope-list">
            <div>
              <dt>输入类型</dt>
              <dd>单张本地静态显微图像（PNG / JPG / WebP / BMP），不涉及视频流。</dd>
            </div>
            <div>
              <dt>本地操作</dt>
              <dd>支持点击选择或拖拽预览、查看基础图像信息、更换图片及一键移除。</dd>
            </div>
            <div>
              <dt>识别统计</dt>
              <dd>待模型与后端接口接入后启用，当前界面不展示任何模拟分析数据。</dd>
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
  max-width: 1120px;
  margin: 0 auto;
  padding: 2rem 1.25rem 2.5rem;
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.welcome-header {
  padding: 1.5rem 1.75rem;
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
  font-size: 0.95rem;
  color: var(--text-secondary);
}

.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.7fr) minmax(280px, 1fr);
  gap: 1.25rem;
  align-items: start;
}

.side-column {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.scope-panel {
  padding: 1.4rem;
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
  font-size: 0.87rem;
  color: var(--text-secondary);
}

.page-footer {
  text-align: center;
  font-size: 0.82rem;
  color: var(--text-muted);
  padding-top: 0.4rem;
}

@media (max-width: 860px) {
  .page-shell {
    padding: 1.25rem 0.9rem 2rem;
  }

  .workspace-grid {
    grid-template-columns: 1fr;
  }
}
</style>
