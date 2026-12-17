<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { connectionProblem, deepSeek, parseBaseUrl, testConnection, type Connection, type Profile } from "./connection"
import { deleteProfile, listProfiles, saveProfile } from "./profiles"

const props = defineProps<{ busy: boolean }>()
const emit = defineEmits<{ change: [settings: Connection, ready: boolean] }>()
const cloud = ref(false)
const expanded = ref(false)
const baseUrl = ref(deepSeek)
const endpoint = computed(() => parseBaseUrl(baseUrl.value))
const isDeepSeek = computed(() => [deepSeek, deepSeek + "/v1"].includes(endpoint.value))
const cloudModel = ref("deepseek-flash")
const localModel = ref("")
const key = ref("")
const reveal = ref(false)
const testing = ref(false)
const failure = ref("")
const profiles = ref<Profile[]>([])
const selected = ref<Profile>()
const profileName = ref("")
const saving = ref(false)
const status = ref("")
const profileError = ref("")
const localDefaultModel = ref("")
const models = ref<string[]>([])
const choosing = ref(false)
const locked = computed(() => props.busy || testing.value || saving.value)
const name = computed({
  get: () => cloud.value ? cloudModel.value : localModel.value,
  set: (value: string) => {
    if (cloud.value) cloudModel.value = value
    else localModel.value = value
  },
})
const settings = computed<Connection>(() => ({
  mode: cloud.value ? "cloud" : "local",
  baseUrl: cloud.value ? endpoint.value : "",
  model: name.value.trim(),
  apiKey: cloud.value ? key.value.trim() : "",
  saved: selected.value,
}))
const problem = computed(() => connectionProblem(settings.value))
const needsName = computed(() => cloud.value && !settings.value.model)
const unsavedModel = computed(() => !!selected.value &&
  (settings.value.model !== selected.value.connection.model || !!settings.value.apiKey))
const dirty = computed(() => unsavedModel.value || profileName.value.trim() !== selected.value?.name)
const canSave = computed(() => !locked.value && !problem.value && !!settings.value.model &&
  !!profileName.value.trim() && dirty.value)
const suggestions = computed(() => models.value.length ? models.value :
  cloud.value && isDeepSeek.value ? ["deepseek-flash", "deepseek-v4-pro"] : [])

watch([settings, problem, testing, saving, unsavedModel], () => {
  emit("change", settings.value, !problem.value && !needsName.value && !testing.value
    && !saving.value && !unsavedModel.value)
}, { immediate: true })

watch([profileName, settings], () => {
  status.value = ""
  profileError.value = ""
}, { flush: "sync" })

onMounted(async () => {
  // 只读取非敏感配置，打开网页时不连接外部服务。
  try {
    const response = await fetch("/notes/models/config")
    if (!response.ok) return
    const data = await response.json()
    localDefaultModel.value = data.local_model
    if (!localModel.value && !props.busy && !selected.value) localModel.value = data.local_model
  } catch {
    // 后端暂不可用时仍然允许编辑，模型名留空时使用服务端的本地默认值。
  }
})

onMounted(loadProfiles)

function showProfileError(error: unknown) {
  profileError.value = error instanceof Error && error.constructor === Error
    ? error.message : "配置服务暂不可用，请重新加载。"
}

async function loadProfiles() {
  if (locked.value) return
  saving.value = true
  try {
    profiles.value = await listProfiles()
    if (selected.value) useProfile(profiles.value.find(p => p.id === selected.value?.id))
    profileError.value = ""
  } catch (error) {
    showProfileError(error)
  } finally {
    saving.value = false
  }
}

function useProfile(profile?: Profile) {
  clearKey()
  selected.value = profile
  profileName.value = profile?.name || ""
  if (profile) cloud.value = profile.connection.mode === "cloud"
  baseUrl.value = cloud.value && profile ? profile.connection.base_url : deepSeek
  localModel.value = localDefaultModel.value
  cloudModel.value = "deepseek-flash"
  if (profile) name.value = profile.connection.model
  profileError.value = status.value = ""
}

function selectProfile(event: Event) {
  const id = (event.target as HTMLSelectElement).value
  useProfile(profiles.value.find(p => p.id === id))
  if (!id) expanded.value = true
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  try {
    const profile = await saveProfile(profileName.value, settings.value)
    profiles.value = [profile, ...profiles.value.filter(p => p.id !== profile.id)]
    useProfile(profile)
    status.value = "已加密保存。下次可直接从连接列表选择。"
  } catch (error) {
    showProfileError(error)
  } finally {
    saving.value = false
  }
}

async function remove() {
  const profile = selected.value
  if (!profile || locked.value || !window.confirm("确认删除「" + profile.name + "」及其保存的连接信息？")) return
  saving.value = true
  try {
    await deleteProfile(profile)
    profiles.value = profiles.value.filter(p => p.id !== profile.id)
    useProfile()
    status.value = "已删除配置，当前使用临时连接。"
  } catch (error) {
    showProfileError(error)
  } finally {
    saving.value = false
  }
}

function clearTest() {
  models.value = []
  choosing.value = false
  failure.value = ""
}

function clearKey() {
  key.value = ""
  reveal.value = false
  clearTest()
}

function switchMode(useCloud: boolean) {
  if (useCloud !== cloud.value) {
    if (selected.value) useProfile()
    else clearKey()
    cloud.value = useCloud
  }
  expanded.value = useCloud
}

// 切换服务时清除凭据和旧列表。同一服务末尾多一个斜杠不影响已填的密钥。
watch(endpoint, () => {
  clearKey()
  cloudModel.value = isDeepSeek.value ? "deepseek-flash" : ""
}, { flush: "sync" })

function normalizeInput() {
  if (endpoint.value) baseUrl.value = endpoint.value
}

function selectModel(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  if (value) name.value = value
  else choosing.value = false
}

async function test() {
  if (locked.value || problem.value) return
  clearTest()
  testing.value = true
  try {
    models.value = await testConnection(settings.value)
    choosing.value = !name.value || models.value.includes(name.value.trim())
  } catch (error) {
    failure.value = error instanceof Error && error.constructor === Error
      ? error.message : "无法完成连接测试，请检查复盘服务和网络。"
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <section class="connection" aria-label="模型连接">
    <div class="bar">
      <div class="switch" role="group" aria-label="模型来源">
        <button type="button" :aria-pressed="!cloud" :disabled="locked" @click="switchMode(false)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2" y="3" width="16" height="11" rx="2"/><path d="M10 14v3m-4 0h8"/></svg>
          本地 Ollama
        </button>
        <button type="button" :aria-pressed="cloud" :disabled="locked" @click="switchMode(true)">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 15h9a3.5 3.5 0 0 0 .3-7 5.5 5.5 0 0 0-10.6 1A3.1 3.1 0 0 0 6 15Z"/></svg>
          云端 API
        </button>
      </div>
      <select class="profile-picker" aria-label="选择连接配置" :value="selected?.id || ''"
        :disabled="locked" @change="selectProfile">
        <option value="">临时连接</option>
        <option v-for="profile in profiles" :key="profile.id" :value="profile.id">
          {{ profile.name }} · {{ profile.connection.mode === "local" ? "本地" : "云端" }}
        </option>
      </select>
      <span class="current">{{ settings.model || (cloud ? "待选择模型" : "本地默认模型") }}</span>
      <button type="button" class="expand" :aria-expanded="expanded" aria-controls="model-settings"
        @click="expanded = !expanded; reveal = false">
        {{ expanded ? "收起设置" : "连接设置" }}
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 8 5 5 5-5"/></svg>
      </button>
    </div>

    <div id="model-settings" v-show="expanded" class="settings">
      <div class="fields" :class="{ local: !cloud }">
        <template v-if="cloud">
          <div>
            <div class="key-head">
              <label for="base-url">接口地址（Base URL）</label>
              <button v-if="!selected && baseUrl !== deepSeek" type="button" :disabled="locked"
                @click="baseUrl = deepSeek">恢复默认</button>
            </div>
            <input id="base-url" v-model="baseUrl" type="url" :disabled="locked" :readonly="!!selected"
              autocomplete="off" autocapitalize="off" spellcheck="false"
              placeholder="https://api.example.com/v1" maxlength="512"
              :aria-invalid="!endpoint" aria-describedby="model-notice" @blur="normalizeInput">
          </div>
          <div>
            <div class="key-head">
              <label for="api-key">API Key</label>
              <button v-if="!selected || key" type="button" :disabled="locked || !key" @click="clearKey">{{ selected ? "取消更换" : "清除密钥" }}</button>
              <span v-else class="protected">已加密保存</span>
            </div>
            <div class="secret">
              <input id="api-key" v-model="key" :disabled="locked || !endpoint" :type="reveal ? 'text' : 'password'"
                autocomplete="off" autocapitalize="off" spellcheck="false"
                :placeholder="selected ? '留空沿用，输入新 Key 可更换' : '粘贴自己的 API Key'"
                maxlength="1024" @input="clearTest">
              <button type="button" :aria-label="reveal ? '隐藏密钥' : '显示密钥'" :aria-pressed="reveal"
                :disabled="!key" @click="reveal = !reveal">{{ reveal ? "隐藏" : "显示" }}</button>
            </div>
          </div>
        </template>
        <label>模型名称
          <select v-if="choosing" :value="name" :disabled="locked" @change="selectModel">
            <option v-if="!name" value="" disabled>选择可用模型</option>
            <option v-for="item in models" :key="item" :value="item">{{ item }}</option>
            <option value="">手动填写…</option>
          </select>
          <input v-else v-model="name" :disabled="locked" list="model-options" maxlength="160"
            :placeholder="cloud ? '输入模型名或测试连接' : '使用本地默认模型'" spellcheck="false">
          <datalist id="model-options">
            <option v-for="item in suggestions" :key="item" :value="item"></option>
          </datalist>
        </label>
        <button type="button" class="test" :disabled="locked || !!problem" @click="test">
          {{ testing ? "连接中…" : "测试连接" }}
        </button>
      </div>
      <div role="status" class="feedback">
        <span v-if="failure" class="bad">{{ failure }}</span>
        <span v-else-if="testing">正在读取模型列表，不发送笔记。</span>
        <span v-else-if="models.length">
          已连接，读取到 {{ models.length }} 个模型。
          <template v-if="name && !models.includes(name.trim())">列表里未找到当前模型，请核对名称。</template>
          <button v-if="!choosing" type="button" @click="choosing = true; name = ''" :disabled="locked">从列表选择</button>
        </span>
        <span v-else-if="selected && cloud">已保存的密钥仅用于原服务地址。切换到其他服务时请新建连接。</span>
        <span v-else-if="cloud">临时密钥只在本页使用，换地址、切回本地或刷新会清除。需要下次使用时请保存配置。</span>
        <span v-else>本地模式使用部署电脑上的 Ollama。测试连接可查看已安装的模型。</span>
      </div>
      <div class="management">
        <label for="profile-name">配置名称</label>
        <input id="profile-name" v-model="profileName" maxlength="60" :disabled="locked"
          autocomplete="off" :placeholder="cloud ? '例如：我的 DeepSeek' : '例如：本地学习助手'" @keydown.enter.prevent="save">
        <button type="button" class="save" :disabled="!canSave" @click="save">
          {{ selected ? "保存修改" : "保存配置" }}
        </button>
        <template v-if="selected">
          <button type="button" :disabled="locked" @click="useProfile()">新建连接</button>
          <button v-if="dirty" type="button" :disabled="locked" @click="useProfile(selected)">撤销修改</button>
          <button type="button" class="bad" :disabled="locked" @click="remove">删除配置</button>
        </template>
        <button type="button" class="reload" :disabled="locked" @click="loadProfiles">重新加载</button>
      </div>
      <p class="feedback" role="status">
        <span v-if="profileError" class="bad">{{ profileError }}</span>
        <span v-else-if="status" class="protected">{{ status }}</span>
        <span v-else-if="unsavedModel">模型或密钥已改动，请先保存或撤销修改，再生成复盘。</span>
        <span v-else>配置加密保存在本机服务中。能使用本机服务的人也能调用已保存的配置。</span>
      </p>
    </div>
    <p v-if="cloud" id="model-notice" class="notice" role="status">
      <template v-if="endpoint">
        测试时将向 <strong>{{ endpoint }}</strong> 发送密钥，生成时还会发送笔记正文，可能产生费用。
      </template>
      <span v-if="problem || needsName">{{ problem || "请填写云端模型名称。" }}</span>
      <span v-else-if="unsavedModel && !expanded">请展开设置并保存或撤销修改。</span>
    </p>
  </section>
</template>

<style scoped>
.connection {
  margin-bottom: 18px;
  padding: 10px 16px;
  border: 1px solid var(--rule);
  background: #fff;
  border-radius: 14px;
  font-size: 14px;
}
.bar, .switch, button, .key-head { display: flex; align-items: center; gap: 6px; }
.bar { gap: 12px; flex-wrap: wrap; }
.current { color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
.switch { padding: 3px; gap: 2px; border-radius: 9px; background: #eff4ef; flex-shrink: 0; }
button { margin: 0; padding: 8px 11px; border-radius: 7px; justify-content: center; }
button:disabled { cursor: default; }
button:disabled:not([aria-pressed="true"]) { color: var(--muted); opacity: .72; }
button:disabled:hover { background: transparent; }
.switch [aria-pressed="true"] { background: var(--green); color: white; font-weight: 600; }
svg { width: 18px; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
.expand { margin-left: auto; padding-inline: 6px; flex-shrink: 0; }
.expand[aria-expanded="true"] svg { transform: rotate(180deg); }
.settings { margin-top: 10px; padding: 14px 0 5px; border-top: 1px solid var(--rule); }
.fields { display: grid; grid-template-columns: 1.2fr 1.1fr 1fr auto; gap: 14px; align-items: end; }
.fields.local { grid-template-columns: minmax(0, 360px) auto; justify-content: start; }
.fields > * { min-width: 0; }
label { display: block; line-height: 24px; font-weight: 600; }
select, input {
  display: block; width: 100%; font: inherit; font-weight: 400;
  color: inherit; background: #fbfdfb; border: 1px solid #bdcec4;
  border-radius: 8px; padding: 0 10px; height: 42px; margin-top: 6px;
}
select:focus, input:focus { outline: 2px solid var(--green); outline-offset: 1px; }
.test { height: 42px; border: 1px solid #9abab0; font-weight: 600; }
.key-head { justify-content: space-between; flex-wrap: wrap; }
input[aria-invalid="true"] { border-color: #b35a38; }
.key-head button, .feedback button { padding: 0 4px; min-height: 24px; font-size: 13px; }
.feedback button { display: inline-flex; text-decoration: underline; }
.secret { position: relative; }
.secret input { padding-right: 54px; }
.secret button { position: absolute; right: 0; top: 0; padding: 0 10px; height: 100%; font-size: 13px; }
.feedback, .notice { font-size: 13px; line-height: 1.7; margin-top: 10px; overflow-wrap: anywhere; }
.feedback { color: var(--muted); }
.bad { color: #913421; }
.notice { padding: 8px 12px; color: #765023; background: #fff6e5; border-radius: 7px; }
.profile-picker { width: min(224px, 100%); height: 38px; margin: 0; }
.management { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; border-top: 1px solid var(--rule); margin-top: 14px; padding-top: 14px; }
.management input { width: min(260px, 100%); margin: 0; }
.management .save { background: var(--green); color: #fff; height: 42px; padding-inline: 16px; }
.management .save:disabled { background: #e5ece8; color: #41584b; }
.reload { margin-left: auto; }
.protected { color: var(--green); font-size: 13px; }
input:read-only { background: #f0f4f0; color: var(--muted); }
@media(max-width: 960px) {
  .fields { grid-template-columns: 1fr 1fr; }
}
@media(max-width: 760px) {
  .bar { flex-wrap: wrap; gap: 6px; }
  .connection { padding: 10px; }
  .profile-picker { order: 3; width: 100%; }
  .current { order: 4; flex-basis: 100%; padding-left: 4px; }
  .management { gap: 6px; }
  .management input { width: 100%; }
  .management button { padding-inline: 8px; }
  .fields, .fields.local { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .fields.local { justify-content: stretch; }
  select, input, .test { height: 44px; font-size: 16px; }
  .switch button { padding-inline: 8px; }
  .key-head button, .feedback button { min-height: 36px; }
}
@media(max-width: 415px) {
  .switch svg { display: none; }
  .switch button, .expand { font-size: 13px; padding-inline: 6px; }
  .expand { gap: 2px; }
}
</style>
