// 全局任务跟踪 store：跨页保留上传/arxiv 下载进度（模块级单例，组件销毁不丢）
import { reactive } from 'vue'
import { pollTask, type TaskStatus } from '../api/papers'

export interface TaskItem extends TaskStatus {
  kind: 'upload' | 'arxiv_download' | 'yuque_import'
  label: string
  _stale?: boolean
}

const state = reactive<{ items: TaskItem[] }>({ items: [] })
const timers = new Map<string, ReturnType<typeof setInterval>>()

export function useTasks() {
  return state
}

/** 注册任务并启动模块级轮询（幂等：重复 track 同一 task_id 忽略）。 */
export function trackTask(task_id: string, kind: 'upload' | 'arxiv_download' | 'yuque_import', label = '') {
  if (!task_id || state.items.find(t => t.task_id === task_id)) return
  state.items.unshift({
    task_id, kind, label,
    status: 'queued', stage: 'queued', msg: '',
    paper_ids: [], results: [], error: null,
    created_at: Date.now() / 1000, updated_at: Date.now() / 1000, finished_at: null,
  })
  _startPoll(task_id)
}

function _startPoll(tid: string) {
  if (timers.has(tid)) return
  const item = state.items.find(t => t.task_id === tid)
  if (!item) return
  const poll = async () => {
    try {
      const t = await pollTask(tid)
      Object.assign(item, t)
      // T6.4 超时兜底：5min 无更新提示卡住
      const idle = Date.now() / 1000 - (t.updated_at || 0)
      if (idle > 300 && t.status !== 'done' && t.status !== 'failed' && !item._stale) {
        item._stale = true
        if (!(item.msg || '').includes('可能卡住'))
          item.msg = '⚠ 任务可能卡住（5min 无更新），可清除后重试'
      }
      if (t.status === 'done' || t.status === 'failed') {
        const tm = timers.get(tid)
        if (tm) { clearInterval(tm); timers.delete(tid) }
      }
    } catch {
      // 任务过期/后端重启
      const tm = timers.get(tid)
      if (tm) { clearInterval(tm); timers.delete(tid) }
      if (item.status !== 'done' && item.status !== 'failed') {
        item.status = 'failed'
        item.error = '任务已过期或后端重启'
      }
    }
  }
  poll()
  timers.set(tid, setInterval(poll, 2000))
}

export function clearTask(tid: string) {
  const tm = timers.get(tid)
  if (tm) { clearInterval(tm); timers.delete(tid) }
  const i = state.items.findIndex(t => t.task_id === tid)
  if (i >= 0) state.items.splice(i, 1)
}

export function clearDone() {
  for (let i = state.items.length - 1; i >= 0; i--) {
    if (state.items[i].status === 'done' || state.items[i].status === 'failed') {
      const tm = timers.get(state.items[i].task_id)
      if (tm) clearInterval(tm)
      state.items.splice(i, 1)
    }
  }
}
