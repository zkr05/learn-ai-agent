<script setup lang="ts">
// 父组件传入按钮文字和显示状态。子组件只读取这些值。
defineProps<{
  label: string
  canGenerate: boolean
  hasReview: boolean
  showReview: boolean
}>()

// 点击时通知父组件，由父组件负责请求和切换视图。
const emit = defineEmits(["generate", "toggle"])
</script>

<template>
  <div class="preview-actions">
    <button v-if="hasReview" type="button" @click="emit('toggle')">
      {{ showReview ? "查看分段" : "查看复盘" }}
    </button>
    <button class="generate" type="button" :disabled="!canGenerate" @click="emit('generate')">
      {{ label }}
    </button>
  </div>
</template>

<style scoped>
.preview-actions { display: flex; align-items: center; gap: 6px; }
.preview-actions button { margin: 0; }
.generate {
  background: var(--green);
  color: white;
  border-radius: 8px;
  padding: 8px 14px;
  font-weight: 600;
}
.generate:hover:enabled { background: #0e5743; }
.generate:disabled { background: #e2ebe5; color: var(--muted); cursor: default; }
</style>
