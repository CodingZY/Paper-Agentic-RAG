// 语雀 Lakebook 导入 API（v2：预检匹配 + 人工确认）
import { postJson } from './client'

export interface YuqueDoc { title: string; slug: string; imported?: boolean; imported_paper_id?: number; _reimporting?: boolean }
export interface YuqueBook { file: string; doc_count: number; docs: YuqueDoc[]; error?: string }

export interface PrecheckItem {
  slug: string; yuque_title: string; arxiv_title: string
  aid: string; abstract: string; matched: boolean
}

export const scanYuque = () =>
  postJson<{ books: YuqueBook[]; count: number }>('/api/yuque/scan', {})

export const precheckYuque = (docs: { file: string; slug: string }[]) =>
  postJson<{ items: PrecheckItem[] }>('/api/yuque/precheck', { docs })

export const recheckYuque = (query: string, is_id: boolean) =>
  postJson<{ arxiv_title: string; aid: string; abstract: string }>('/api/yuque/recheck', { query, is_id })

export const importYuque = (docs: { file: string; slug: string; aid?: string }[]) =>
  postJson<{ task_id: string; count: number }>('/api/yuque/import', { docs })
