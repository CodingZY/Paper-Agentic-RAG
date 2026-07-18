// arxiv 检索下载 API（/api/arxiv）
import { postJson } from './client'

export interface ArxivResult {
  aid: string
  title: string
  abstract: string
  authors: string[]
  date: string
  pdf_url: string
  published: string
  filename: string
}

export const searchArxiv = (question?: string, query?: string, max_results = 10) =>
  postJson<{ query: string; results: ArxivResult[]; count: number }>(
    '/api/arxiv/search', { question, query, max_results })

export const downloadArxiv = (req: { aid?: string; query?: string; question?: string; max_results?: number }) =>
  postJson<{ task_id: string }>('/api/arxiv/download', req)
