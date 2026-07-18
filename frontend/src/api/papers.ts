// 论文库管理 API（/api/papers, /api/tasks）
import { getJson, postJson, delJson } from './client'

export interface Paper {
  id: number
  filename: string
  title: string
  year: number | null
  date: string | null
  pdf_url: string | null
  abstract: string
  chunks: number
  has_report: boolean
  has_node: boolean
  source: 'local' | 'arxiv'
}

export interface PaperDetail extends Paper {
  report: Record<string, any>
  top_keywords: string[]
  top_entities: { name: string; type: string }[]
  authors: any
}

export interface TaskStatus {
  task_id: string
  kind: string
  status: 'queued' | 'parsing' | 'done' | 'failed' | string
  stage: string
  msg: string
  paper_ids: number[]
  results: any[]
  error: string | null
  created_at: number
  updated_at: number
  finished_at: number | null
}

export const fetchPapers = () => getJson<{ papers: Paper[]; count: number }>('/api/papers')
export const fetchPaperDetail = (id: number) => getJson<PaperDetail>(`/api/papers/${id}`)
export const deletePaper = (id: number) => delJson<{ deleted: boolean }>(`/api/papers/${id}`)

export async function uploadPapers(files: File[]) {
  const fd = new FormData()
  for (const f of files) fd.append('files', f)
  const r = await fetch('/api/papers/upload', { method: 'POST', body: fd })
  if (!r.ok) throw new Error(`upload ${r.status}`)
  return r.json()
}

export const pollTask = (tid: string) => getJson<TaskStatus>(`/api/tasks/${tid}`)
