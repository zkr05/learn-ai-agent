<script setup lang="ts">
import type { ReviewResponse } from "./review"

defineProps<{ result: ReviewResponse; sourceModel: string }>()
</script>

<template>
  <div class="review">
    <p class="review-meta" role="status">已分析 {{ result.paragraph_count }} 段笔记 · {{ sourceModel }}</p>

    <section>
      <h3>学习进展</h3>
      <p v-if="!result.report.progress.length">未找到可核对的学习进展。</p>
      <article v-for="(entry, index) in result.report.progress" :key="index">
        <p>{{ entry.summary }}</p>
        <details>
          <summary>原文 · {{ entry.source.file }} 第 {{ entry.source.line }} 行</summary>
          <blockquote>{{ entry.source.text }}</blockquote>
        </details>
      </article>
    </section>

    <section>
      <h3>实际遇到的问题</h3>
      <p v-if="!result.report.issues.length">暂无可核对的实际错误。</p>
      <article v-for="(entry, index) in result.report.issues" :key="index">
        <p>{{ entry.summary }}</p>
        <details>
          <summary>报错原文 · {{ entry.source.file }} 第 {{ entry.source.line }} 行</summary>
          <blockquote>{{ entry.source.text }}</blockquote>
        </details>
        <div class="fix">
          <strong>修正记录</strong>
          <template v-if="entry.fix">
            <p>{{ entry.fix.text }}</p>
            <span class="review-meta">{{ entry.fix.file }} 第 {{ entry.fix.line }} 行</span>
          </template>
          <p v-else>未找到可核对的修正原文。</p>
        </div>
      </article>
      <p v-if="result.report.rejected_issues" class="review-meta">
        已省略 {{ result.report.rejected_issues }} 条无法核对出处的候选问题。
      </p>
    </section>

    <section>
      <h3>下一步建议</h3>
      <p>{{ result.report.advice || "暂无建议。" }}</p>
    </section>
    <details class="response">
      <summary>查看接口响应 · JSON</summary>
      <pre>{{ JSON.stringify(result, null, 2) }}</pre>
    </details>
  </div>
</template>
