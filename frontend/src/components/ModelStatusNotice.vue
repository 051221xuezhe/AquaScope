<template>
  <section class="card notice-panel" aria-labelledby="model-notice-title">
    <div class="notice-header">
      <span class="status-badge">模型未接入</span>
      <h2 id="model-notice-title" class="notice-title">识别模型接入说明</h2>
    </div>

    <p class="notice-lead">
      当前前端处于初始化阶段，尚未接入水生浮游植物显微图像识别与计数模型，也不会展示模拟结果。
    </p>

    <ul class="notice-list">
      <li>
        <strong>无自动推理：</strong>选择图片后仅完成本地预览，不会调用识别接口，也不生成假计数或假标注。
      </li>
      <li>
        <strong>仅本地读取：</strong>所选静态图像只保存在当前浏览器内存中，点击「移除图片」或刷新页面后立即释放。
      </li>
      <li>
        <strong>后续规划：</strong>完成模型训练与后端接口联调后，将在此接入独立目标、群体、非目标干扰及待复核项的识别与统计视图。
      </li>
    </ul>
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
  border: 1px solid var(--status-warn-border);
  background-color: var(--status-warn-bg);
  color: var(--status-warn-text);
  font-size: 0.8rem;
  font-weight: 600;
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

.notice-list {
  margin: 0;
  padding-left: 1.15rem;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
  font-size: 0.88rem;
  color: var(--text-secondary);
}

.notice-list strong {
  color: var(--text-primary);
  font-weight: 600;
}
</style>
