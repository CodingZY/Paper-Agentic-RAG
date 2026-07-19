// 语雀 Lakebook 导入 API（/api/yuque）
import { postJson } from './client'

export interface YuqueDoc { title: string; slug: string }
export interface YuqueBook { file: string; doc_count: number; docs: YuqueDoc[]; error?: string }

export const scanYuque = () =>
  postJson<{ books: YuqueBook[]; count: number }>('/api/yuque/scan', {})

export const importYuque = (docs: { file: string; slug: string }[]) =>
  postJson<{ task_id: string; count: number }>('/api/yuque/import', { docs })
