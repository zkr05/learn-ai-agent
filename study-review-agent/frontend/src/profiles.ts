import { connectionRequest, type Connection, type Profile } from "./connection"

const path = "/notes/profiles"
function url(profile: Profile) {
  return path + "/" + profile.id + "?revision=" + profile.revision
}

async function request<T>(target: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(target, {
    ...options, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10_000),
  })
  if (response.status === 204) return undefined as T
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "配置操作失败。")
  return data
}

export function listProfiles() {
  return request<Profile[]>(path)
}

export function saveProfile(name: string, settings: Connection) {
  const { headers, config } = connectionRequest(settings, true)
  const profile = settings.saved
  return request<Profile>(profile ? url(profile) : path, {
    method: profile ? "PUT" : "POST", headers,
    body: JSON.stringify({ name: name.trim(), connection: config }),
  })
}

export function deleteProfile(profile: Profile) {
  return request<void>(url(profile), { method: "DELETE" })
}
