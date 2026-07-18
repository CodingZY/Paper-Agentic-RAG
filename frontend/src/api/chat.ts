// 问答 SSE API（/api/chat）
import { postSse, type SseEvent } from './client'

export type { SseEvent }

export interface Citation { paper_id: number; title: string; year: any }
export interface TraceSpan { name: string; [k: string]: any }
export interface Trace {
  spans?: TraceSpan[]
  scenario?: string
  local_hits?: number
  arxiv_triggered?: boolean
  graph_expand_planned?: boolean
  [k: string]: any
}

export interface ChatState {
  progress: string
  trace: Trace | null
  answer: string
  citations: Citation[]
  source: string
  localHits: number
  error: string
}

/** 发起问答，逐事件回调更新 state。forceRefresh 跳过 FAQ 复用看全程。 */
export async function askQuestion(
  question: string,
  onEvent: (e: SseEvent) => void,
  signal?: AbortSignal,
  forceRefresh = false,
) {
  await postSse('/api/chat', { question, force_refresh: forceRefresh }, onEvent, signal)
}
