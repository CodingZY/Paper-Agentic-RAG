// 知识图谱 API（README「前后端 API 契约」/api/graph）
// dev 经 vite 代理到后端 http://localhost:8001

export interface GraphNode {
  paper_id: number
  title: string
  year: number | null
  date: string | null
  pdf_url: string | null
  top_keywords: string[]
  top_entities: { name: string; type: string }[]
  top_summary: string
}

// B3 语义连边：shared_entities 为 top-3 语义实体对 [{a,b,cos}]，非旧精确共享串 list[str]
export interface SharedEntityPair {
  a: string
  b: string
  cos: number
}

export interface GraphEdge {
  id: number
  src: number
  dst: number
  shared_entities: SharedEntityPair[]
  weight: number
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  count: { nodes: number; edges: number }
}

export interface Neighbor {
  paper_id: number
  title: string
  weight: number
  shared: SharedEntityPair[]
}

const BASE = import.meta.env.BASE_URL

export async function fetchGraph(): Promise<GraphData> {
  const r = await fetch(`${BASE}api/graph`)
  if (!r.ok) throw new Error(`/api/graph ${r.status}`)
  return r.json()
}

export async function fetchNeighbors(paperId: number): Promise<{ paper_id: number; neighbors: Neighbor[]; count: number }> {
  const r = await fetch(`${BASE}api/graph/neighbors/${paperId}`)
  if (!r.ok) throw new Error(`/api/graph/neighbors ${r.status}`)
  return r.json()
}
