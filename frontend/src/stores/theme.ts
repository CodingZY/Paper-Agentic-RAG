// 主题：auto 按时辰自动（6:00-18:00 白天，其余夜里）；day/night 为手动覆盖，存 localStorage。
import { ref, computed, watch } from 'vue'

type Mode = 'auto' | 'day' | 'night'
type Eff = 'day' | 'night'

const LS_KEY = 'pa:theme:override'
const DAY_START = 6
const DAY_END = 18

const STORED = localStorage.getItem(LS_KEY)
const mode = ref<Mode>(STORED === 'day' || STORED === 'night' || STORED === 'auto' ? STORED : 'auto')
let timer: number | undefined
let initialized = false

function hourNow(): number {
  // 直接 new Date() —— 浏览器侧无限制（脚本限制只在 workflow 里）
  return new Date().getHours()
}
function effByClock(): Eff {
  const h = hourNow()
  return h >= DAY_START && h < DAY_END ? 'day' : 'night'
}

const effective = computed<Eff>(() => {
  if (mode.value === 'auto') return effByClock()
  return mode.value
})

function apply() {
  document.documentElement.dataset.theme = effective.value
}

function setOverride(m: Mode) {
  mode.value = m
  localStorage.setItem(LS_KEY, m)
}

function scheduleNextCross() {
  // 每 10 分钟轮询一次时辰跨越（简单可靠）
  if (timer) window.clearInterval(timer)
  timer = window.setInterval(() => {
    if (mode.value === 'auto') apply()
  }, 10 * 60 * 1000)
}

export function useTheme() {
  return { mode, effective, setOverride }
}

export function initTheme() {
  if (initialized) return
  initialized = true
  apply()
  watch(effective, apply)
  scheduleNextCross()
}
