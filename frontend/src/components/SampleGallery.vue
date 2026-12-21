<script setup lang="ts">
interface SampleItem {
  id: string
  source: string
}

defineProps<{
  currentId: string | null
}>()

const emit = defineEmits<{
  (event: 'select', id: string): void
}>()

const samples: SampleItem[] = [
  { id: 's1-01', source: 'S1 明场涂片' },
  { id: 's1-02', source: 'S1 明场涂片' },
  { id: 's2-01', source: 'S2 荧光核染色' },
  { id: 's2-02', source: 'S2 荧光核染色' },
  { id: 's3-01', source: 'S3 手机目镜' },
  { id: 's3-02', source: 'S3 手机目镜' },
]
</script>

<template>
  <section class="sample-gallery" aria-labelledby="sample-gallery-title">
    <div class="gallery-heading">
      <h3 id="sample-gallery-title" class="gallery-title">样图快速预测</h3>
      <p class="gallery-hint">点击样图会读取 <code>/samples/&lt;id&gt;.png</code> 并以同名文件发起预测。</p>
    </div>
    <div class="sample-grid">
      <button
        v-for="sample in samples"
        :key="sample.id"
        type="button"
        class="sample-button"
        :class="{ 'is-active': currentId === sample.id }"
        :data-testid="`sample-${sample.id}`"
        :aria-pressed="currentId === sample.id"
        @click="emit('select', sample.id)"
      >
        <span class="sample-id">{{ sample.id }}</span>
        <span class="sample-source">{{ sample.source }}</span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.sample-gallery {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
}

.gallery-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.35rem 0.75rem;
}

.gallery-title {
  margin: 0;
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--text-primary);
}

.gallery-hint {
  margin: 0;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.gallery-hint code {
  font-size: 0.92em;
}

.sample-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(118px, 1fr));
  gap: 0.55rem;
}

.sample-button {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.1rem;
  min-width: 0;
  padding: 0.5rem 0.7rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-default);
  background-color: var(--bg-surface);
  color: var(--text-primary);
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.sample-button:hover {
  border-color: var(--border-strong);
  background-color: var(--bg-subtle);
}

.sample-button:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
}

.sample-button.is-active {
  border-color: var(--accent-primary);
  background-color: var(--accent-soft);
  box-shadow: inset 0 0 0 1px var(--accent-primary);
}

.sample-id {
  font-size: 0.86rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.sample-source {
  max-width: 100%;
  font-size: 0.72rem;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
