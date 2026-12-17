<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { splitParagraphs } from "./paragraphs"
import { requestReview, type ReviewResponse } from "./review"
import ModelConnection from "./ModelConnection.vue"
import { localDefault, type Connection } from "./connection"
import ReviewActions from "./ReviewActions.vue"
import ReviewResult from "./ReviewResult.vue"

const sample = `今天试着用 Python 把刷题记录导出成 Markdown。

我在下载目录运行 python export_notes.py，报错 can't open file。
切回项目目录重新运行，这次生成了 review.md。

下次想给文件名加日期，目前还没写。`

// 原文只保留一份。用户编辑时，Vue 会跟着更新下面两个计算结果。
const note = ref(sample)
const characterCount = computed(() => Array.from(note.value.replace(/\s/g, "")).length)
const paragraphs = computed(() => splitParagraphs(note.value))

// 布局和正文分开保存。切换排列方式时，note 和分段规则都保持原样。
const layout = ref("columns")

const reading = ref(false)
const fileError = ref("")
const importedName = ref("")
const pendingFile = ref<{ name: string; text: string } | null>(null)

const generating = ref(false)
const connection = ref<Connection>(localDefault)
const connectionReady = ref(true)
const resultModel = ref("")
const review = ref<ReviewResponse | null>(null)
const reviewError = ref("")
const showReview = ref(false)
const noteName = computed(() => importedName.value || (note.value === sample ? "示例笔记.txt" : "粘贴笔记.txt"))
const canGenerate = computed(() => connectionReady.value && paragraphs.value.length > 0
  && !generating.value && !reading.value && !pendingFile.value)
const generateLabel = computed(() => {
  if (generating.value) return "生成中…"
  if (reviewError.value) return "重试"
  if (connection.value.mode === "cloud") return review.value ? "云端重新生成" : "云端生成"
  return review.value ? "重新生成" : "生成复盘"
})

function updateConnection(settings: Connection, ready: boolean) {
  connection.value = settings
  connectionReady.value = ready
  reviewError.value = ""
}

// 只在笔记变化时清掉旧结果。切换布局不会影响复盘。
watch([note, noteName], () => {
  review.value = null
  reviewError.value = ""
  showReview.value = false
})

async function generateReview() {
  // 按钮禁用时，即使再次调用函数，也不会发出第二个请求。
  if (!canGenerate.value) return
  const name = noteName.value
  const text = note.value
  const settings = connection.value
  generating.value = true
  reviewError.value = ""
  try {
    const result = await requestReview(name, text, settings)
    // 等待期间仍可编辑，旧笔记的结果不能显示在新笔记旁边。
    if (text !== note.value || name !== noteName.value) return
    review.value = result
    resultModel.value = settings.mode === "cloud"
      ? "云端 · " + settings.model : "本地 · " + (settings.model || "Ollama")
    showReview.value = true
  } catch (error) {
    if (text !== note.value || name !== noteName.value) return
    // 只更新错误提示，保留笔记和上一次成功生成的复盘。
    reviewError.value = error instanceof Error ? error.message : "生成失败，请稍后重试。"
  } finally {
    // 成功、失败、甚至在 try 或 catch 中提前 return，都会执行这里。
    generating.value = false
  }
}

function applyNote(name: string, text: string) {
  note.value = text
  importedName.value = name
  pendingFile.value = null
  fileError.value = ""
}

// 选文件只触发浏览器本地读取，预览仍然使用上面的两个 computed。
async function importNote(event: Event) {
  const input = event.currentTarget as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  input.value = "" // 允许再次选择同一份文件
  pendingFile.value = null
  fileError.value = ""

  if (!/\.(txt|md)$/i.test(file.name)) {
    fileError.value = "请选择 .txt 或 .md 笔记。"
    return
  }

  reading.value = true
  try {
    const text = await file.text()
    // 只用 trim 判断是否为空，保留原文开头的空行，避免行号偏移。
    if (!text.trim()) {
      fileError.value = "文件里没有正文，请换一份笔记。"
      return
    }
    if (note.value.trim() && note.value !== sample && note.value !== text) {
      pendingFile.value = { name: file.name, text }
      return
    }
    applyNote(file.name, text)
  } catch {
    fileError.value = "文件读取失败，原来的笔记已保留。请重新选择文件。"
  } finally {
    reading.value = false
  }
}
</script>

<template>
  <header class="masthead">
    <div class="brand"><span class="book" aria-hidden="true"></span>学习复盘</div>
    <span class="storage-hint">笔记仅在本页保留，刷新后重置</span>
  </header>

  <main>
    <div class="toolbar">
      <div>
        <h1>整理笔记</h1>
        <p class="intro">粘贴正文或导入 .txt、.md 文件，用空行分隔笔记。</p>
      </div>

      <div class="layout-picker" role="radiogroup" aria-label="笔记和预览的排列方式">
        <label>
          <input type="radio" name="layout" v-model="layout" value="columns">
          <span>
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <rect x="2" y="3" width="16" height="14" rx="2" />
              <path d="M11 3v14" />
            </svg>
            左右并排
          </span>
        </label>
        <label>
          <input type="radio" name="layout" v-model="layout" value="stacked">
          <span>
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <rect x="2" y="3" width="16" height="14" rx="2" />
              <path d="M2 10h16" />
            </svg>
            上下排列
          </span>
        </label>
      </div>
    </div>

    <ModelConnection :busy="generating" @change="updateConnection" />

    <!-- 同一组子元素，由父容器的 CSS 类决定排列方式。 -->
    <div class="workspace" :class="layout">
      <section class="editor" aria-labelledby="editor-title">
        <div class="section-heading">
          <h2 id="editor-title"><label for="note">笔记正文</label></h2>
          <div class="editor-actions">
            <button v-if="note === sample && !importedName" type="button" @click="applyNote('', '')">清空示例</button>
            <button v-else-if="!note.trim()" type="button" @click="applyNote('', sample)">填入示例</button>
            <label class="file-picker">
              <input type="file" accept=".txt,.md" :disabled="reading" @change="importNote">
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <path d="M4 3h6l5 5v9H4z M10 3v5h5 M7 11h5 M7 14h4" />
              </svg>
              {{ reading ? "读取中…" : "导入文件" }}
            </label>
          </div>
        </div>

        <div aria-live="polite">
          <div v-if="pendingFile" class="file-status">
            <p>用「{{ pendingFile.name }}」替换当前正文？</p>
            <button type="button" @click="applyNote(pendingFile.name, pendingFile.text)">替换正文</button>
            <button type="button" @click="pendingFile = null">取消</button>
          </div>
          <p v-else-if="fileError" class="file-status error">{{ fileError }}</p>
          <p v-else-if="importedName" class="file-status">已导入 {{ importedName }}，编辑不会修改原文件。</p>
        </div>

        <textarea id="note" v-model="note" @input="importedName = ''; fileError = ''"
          placeholder="在这里粘贴或写下你的笔记…" spellcheck="false"></textarea>

        <footer class="counts" aria-live="polite">
          <span><strong>{{ characterCount }}</strong> 字符</span>
          <span><strong>{{ paragraphs.length }}</strong> 段</span>
          <span class="count-hint">字符数不含空白</span>
        </footer>
      </section>

      <section class="preview" aria-labelledby="preview-title">
        <div class="section-heading">
          <h2 id="preview-title">{{ showReview ? "学习复盘" : "分段预览" }}</h2>
          <ReviewActions
            :label="generateLabel"
            :can-generate="canGenerate"
            :has-review="review !== null"
            :show-review="showReview"
            @generate="generateReview"
            @toggle="showReview = !showReview"
          />
        </div>
        <div role="status">
          <p v-if="generating" class="review-status">正在等待复盘结果。修改正文后需重新生成。</p>
          <div v-else-if="reviewError" class="review-status error">
            <strong>{{ reviewError }}</strong>
            <p>笔记已保留在本页。{{ review ? "上次成功生成的复盘仍可查看。" : "" }}</p>
          </div>
          <p v-else-if="pendingFile" class="review-status">请先选择替换正文或取消导入。</p>
        </div>
        <ReviewResult v-if="review && showReview" :result="review" :source-model="resultModel" />
        <ol v-else-if="paragraphs.length">
          <li v-for="paragraph in paragraphs" :key="paragraph.line">
            <span class="line-number">第 {{ paragraph.line }} 行</span>
            <p>{{ paragraph.text }}</p>
          </li>
        </ol>
        <p v-else class="empty">输入正文后，这里会显示分好的段落。</p>
      </section>
    </div>
  </main>
</template>
