export type Connection = {
  mode: "local" | "cloud"
  model: string
  baseUrl: string
  apiKey: string
  saved?: Profile
}

export type Profile = {
  id: string
  revision: number
  name: string
  connection: { mode: "local" | "cloud"; model: string; base_url: string }
}

export const deepSeek = "https://api.deepseek.com"
export const localDefault: Connection = { mode: "local", model: "", baseUrl: "", apiKey: "" }

// 测试和生成共用同一根地址。粘贴完整端点时保留 /v1 等服务前缀。
export function parseBaseUrl(input: string): string {
  const raw = input.trim()
  if (!/^https:\/\/[^/]/i.test(raw) || /[\s\\?#\u0000-\u001f\u007f]/.test(raw)
      || /%(?:2e|2f|5c)/i.test(raw) || /\/\.{1,2}(?:\/|$)/.test(raw)) return ""
  try {
    const url = new URL(raw)
    const host = url.hostname
    const authority = raw.slice(8).split("/")[0]
    if (authority.includes("@") || authority.endsWith(":") || url.port === "0"
        || !/^[a-z0-9.-]+(?::\d+)?$/i.test(authority) || host.length > 253
        || !/\.[a-z][a-z0-9-]*$/.test(host) || /\.(localhost|local|internal|lan|arpa)$/.test(host)
        || /^api\.(deepseek|openai)\.com\./.test(host)
        || host.split(".").some(part => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(part))) return ""
    const path = url.pathname.replace(/\/+$/, "").replace(/\/(chat\/completions|models)$/, "")
    if (/\/(chat\/completions|models)\/*$/.test(path)) return ""
    return (url.origin + path).replace(/\/+$/, "")
  } catch {
    return ""
  }
}

export function connectionProblem(settings: Connection) {
  if (settings.mode === "local") return ""
  if (!settings.baseUrl) return "请填写有效的 HTTPS 公网接口地址，地址中不要带密钥或查询参数。"
  if (!settings.apiKey) return settings.saved ? "" : "请填写 API Key。"
  if (!/^[!-~]{1,1024}$/.test(settings.apiKey)) return "请检查密钥中是否有空格、换行或其他无效字符。"
  return ""
}

// 明确列出可放入正文的字段。密钥只在云端请求的 Authorization 请求头中传递。
export function connectionRequest(settings: Connection, saving = false) {
  const headers: Record<string, string> = { "Content-Type": "application/json" }
  if (settings.saved && !saving && !settings.apiKey) {
    return { headers, config: { profile_id: settings.saved.id, revision: settings.saved.revision } }
  }
  if (settings.mode === "cloud" && settings.apiKey) headers.Authorization = "Bearer " + settings.apiKey
  const config = settings.mode === "cloud"
    ? { mode: settings.mode, model: settings.model, base_url: settings.baseUrl }
    : { mode: settings.mode, model: settings.model }
  return { headers, config }
}

export async function testConnection(settings: Connection): Promise<string[]> {
  const { headers, config } = connectionRequest(settings)
  const response = await fetch("/notes/models/test", {
    method: "POST", headers, body: JSON.stringify(config),
    signal: AbortSignal.timeout(15_000), redirect: "error",
  })
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "测试连接失败。")
  if (!Array.isArray(data.models) || !data.models.every((name: unknown) => typeof name === "string")) {
    throw new Error("未收到模型列表。")
  }
  return data.models
}
