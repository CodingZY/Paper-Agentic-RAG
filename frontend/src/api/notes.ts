import { getJson, postJson, delJson } from './client'

export type NoteTag = '方法' | '心得' | '复现' | '灵感'
export interface Note {
  name: string; title: string; tag: string;
  trigger_paper_id?: number; trigger_title?: string;
  created: string; preview: string;
}
export interface NoteDetail extends Note { content: string }

export const fetchNotes = (q?: { limit?: number }) =>
  getJson<{ notes: Note[]; count: number }>('/api/notes' + (q?.limit ? `?limit=${q.limit}` : ''))
export const fetchNote = (name: string) => getJson<NoteDetail>(`/api/notes/${encodeURIComponent(name)}`)
export const saveNote = (body: { title: string; tag: string; content: string; trigger_paper_id?: number }) =>
  postJson<{ name: string }>('/api/notes', body)
export const deleteNote = (name: string) => delJson<{ deleted: boolean }>(`/api/notes/${encodeURIComponent(name)}`)
