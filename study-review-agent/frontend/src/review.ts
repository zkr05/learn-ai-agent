import { connectionRequest, type Connection } from "./connection"

type Source = { file: string; line: number; text: string }
type Entry = { summary: string; source: Source; fix: Source | null }

export type ReviewResponse = {
  paragraph_count: number
  markdown: string
  report: {
    progress: Entry[]
    issues: Entry[]
    advice: string | null
    rejected_issues: number
  }
}

// 后端模型请求的超时配置是 90 秒，浏览器给完整的请求和响应留出两分钟。
const reviewTimeoutMs = 120_000

export async function requestReview(name: string, text: string, settings: Connection): Promise<ReviewResponse> {
  const signal = AbortSignal.timeout(reviewTimeoutMs)
  const { headers, config } = connectionRequest(settings)
  let response: Response | undefined
  let data
  try {
    response = await fetch("/notes/review", {
      method: "POST",
      headers,
      body: JSON.stringify({ notes: [{ name, text }], connection: config }),
      signal, redirect: "error",
    })
    data = await response.json()
  } catch (error) {
    if (signal.aborted) {
      throw new Error("等待超过 2 分钟，后端可能仍在处理。请稍后再试。")
    }
    // 代理或服务可能返回空正文或 HTML，仍要保留原始 HTTP 状态码。
    if (!response || !(error instanceof SyntaxError)) {
      throw new Error("未能完整收到响应，请检查网络和本地服务。")
    }
  }

  // 422、502 也是 HTTP 响应，fetch 不会因为这些状态码自动报错。
  if (!response.ok) {
    const fallback = response.status === 422 ? "请检查笔记文件名和正文。" : "请检查本地复盘服务后重试。"
    const detail = typeof data?.detail === "string" && data.detail.trim() ? data.detail : fallback
    throw new Error(`HTTP ${response.status} · ${detail}`)
  }
  if (!Number.isInteger(data?.paragraph_count) || typeof data?.markdown !== "string"
      || !Array.isArray(data?.report?.progress) || !Array.isArray(data?.report?.issues)) {
    throw new Error("复盘结果格式不完整，请重试。")
  }
  return data
}
