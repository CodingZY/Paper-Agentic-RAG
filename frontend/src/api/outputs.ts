// 输出文档 API（/api/outputs）
import { getJson, postJson, delJson } from './client'

export interface OutputDoc { name: string; title: string; mtime: number; size: number }

export const fetchOutputs = () => getJson<{ outputs: OutputDoc[]; count: number }>('/api/outputs')
export const fetchOutput = (name: string) => getJson<{ name: string; content: string }>(`/api/outputs/${encodeURIComponent(name)}`)
export const saveOutput = (title: string, content: string) =>
  postJson<{ name: string; size: number }>('/api/outputs', { title, content })
export const deleteOutput = (name: string) => delJson<{ deleted: boolean }>(`/api/outputs/${encodeURIComponent(name)}`)
