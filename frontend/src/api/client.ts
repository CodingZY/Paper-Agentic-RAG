// 通用 HTTP 客户端：dev 经 vite 代理到后端 8001
// path 统一带前导 /（如 /api/papers），直接 fetch(path) 走当前 origin → vite 代理。
// 注意：勿再拼 import.meta.env.BASE_URL（='/'）+ '/api/x'，否则得 '//api/x'（协议相对 → host=api）。

export async function getJson<T = any>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${path} ${r.status}`)
  return r.json()
}

export async function postJson<T = any>(path: string, body: any): Promise<T> {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const txt = await r.text().catch(() => '')
    throw new Error(`${path} ${r.status} ${txt}`)
  }
  return r.json()
}

export async function delJson<T = any>(path: string): Promise<T> {
  const r = await fetch(path, { method: 'DELETE' })
  if (!r.ok) throw new Error(`${path} ${r.status}`)
  return r.json()
}

export interface SseEvent { event: string; data: any }

/** POST 一个 JSON body，按 text/event-stream 读 SSE 帧（chat 用）。
 *  对每个 {event, data} 调 onEvent；data 自动 JSON.parse。 */
export async function postSse(
  path: string,
  body: any,
  onEvent: (e: SseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!r.ok || !r.body) throw new Error(`${path} ${r.status}`)
  const reader = r.body.getReader()
  const dec = new TextDecoder('utf-8')
  let buf = ''
  let curEvent = 'message'
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    // 按空行分帧
    let idx
    while ((idx = buf.indexOf('\n\n')) >= 0) {
      const frame = buf.slice(0, idx)
      buf = buf.slice(idx + 2)
      let dataLine = ''
      for (const line of frame.split('\n')) {
        if (line.startsWith('event:')) curEvent = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLine += line.slice(5).trim()
      }
      if (dataLine) {
        let data: any = dataLine
        try { data = JSON.parse(dataLine) } catch { /* 非 JSON 原样 */ }
        onEvent({ event: curEvent, data })
      }
    }
  }
}
