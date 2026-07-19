<script setup lang="ts">
// 知识图谱可视化（README「知识图谱页 /graph」）
// 论文级节点（graph_nodes）+ 跨文档连边（graph_edges），ECharts 力导向图。
import { computed, ref, shallowRef } from 'vue'
import { ElMessage } from 'element-plus'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { GraphChart } from 'echarts/charts'
import { TooltipComponent, LegendComponent, TitleComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { fetchGraph, fetchNeighbors, type GraphData, type GraphNode, type SharedEntityPair } from '../api/graph'
import { useTheme } from '../stores/theme'

use([CanvasRenderer, GraphChart, TooltipComponent, LegendComponent, TitleComponent])

const { effective } = useTheme()

// ---- 状态 ----
const data = shallowRef<GraphData | null>(null)
const loading = ref(true)
const error = ref('')
const selected = ref<GraphNode | null>(null)      // 点击节点详情
const neighborIds = ref<Set<number>>(new Set())     // 当前高亮的 1 跳邻居
const drawerOpen = ref(false)
const kwFilter = ref('')                            // 关键词/实体过滤
const yearMin = ref<number | null>(null)             // 年份下限过滤
const WEIGHT_THRESHOLD = 0.55                       // B3 语义连边阈值（与后端 graph.COS_THRESHOLD 一致）

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchGraph()
  } catch (e: any) {
    error.value = e?.message || String(e)
    ElMessage.error('加载图谱失败：' + error.value)
  } finally {
    loading.value = false
  }
}
load()

// ---- 年份类别（颜色编码；null year 归入"未知"类）----
const years = computed(() => {
  const ys = (data.value?.nodes || []).map(n => n.year).filter((y): y is number => y != null)
  const uniq = [...new Set(ys)].sort()
  // 有 null-year 节点时追加"未知"类（本地上传来源无年份）
  if ((data.value?.nodes || []).some(n => n.year == null)) uniq.push(-1)
  return uniq
})
// 真实年份（排除 UNKNOWN_YEAR=-1），供 el-slider min/max
const realYears = computed(() => {
  const ys = (data.value?.nodes || []).map(n => n.year).filter((y): y is number => y != null)
  return [...new Set(ys)].sort()
})
const UNKNOWN_YEAR = -1
const PALETTE = ['#5470c6', '#91cc75', '#fac858', '#ee6666', '#73c0de', '#3ba272', '#fc8452', '#9a60b4']
function colorOfYear(year: number | null): string {
  if (year == null) return effective.value === 'night' ? '#A89C86' : '#7A8678'
  const idx = years.value.indexOf(year)
  return idx >= 0 ? PALETTE[idx % PALETTE.length] : (effective.value === 'night' ? '#A89C86' : '#7A8678')
}

// ---- 过滤后的节点/边 ----
const visibleNodes = computed<GraphNode[]>(() => {
  const kw = kwFilter.value.trim().toLowerCase()
  return (data.value?.nodes || []).filter(n => {
    // year 为 null（本地上传来源无年份）不受 yearMin 过滤——只过滤「有年份但早于下限」的
    if (yearMin.value != null && n.year != null && n.year < yearMin.value) return false
    if (!kw) return true
    const hay = [n.title, ...n.top_keywords, ...n.top_entities.map(e => e.name)].join(' ').toLowerCase()
    return hay.includes(kw)
  })
})
const visibleIds = computed(() => new Set(visibleNodes.value.map(n => n.paper_id)))
const visibleEdges = computed(() =>
  (data.value?.edges || []).filter(e =>
    e.weight >= WEIGHT_THRESHOLD && visibleIds.value.has(e.src) && visibleIds.value.has(e.dst))
)

// ---- ECharts option ----
const option = computed(() => {
  const isNight = effective.value === 'night'
  const bgColor = isNight ? '#221E1A' : '#F5F4EC'
  const textColor = isNight ? '#EFE6D6' : '#2F3A30'
  const lineColor = isNight ? '#4A4137' : '#CDD6BF'
  const nodes = visibleNodes.value.map(n => {
    const isSeed = selected.value?.paper_id === n.paper_id
    const isNb = neighborIds.value.has(n.paper_id)
    const dim = selected.value && !isSeed && !isNb        // 选中后非种子非邻居淡出
    return {
      id: String(n.paper_id),
      name: n.title.length > 28 ? n.title.slice(0, 28) + '…' : n.title,
      symbolSize: 24 + Math.min((n.top_keywords.length + n.top_entities.length), 20),
      category: years.value.indexOf(n.year ?? -1),
      itemStyle: { color: colorOfYear(n.year), opacity: dim ? 0.25 : 1,
                   borderColor: isSeed ? '#000' : (isNb ? '#f00' : undefined), borderWidth: isSeed || isNb ? 3 : 1 },
      label: { show: true, position: 'bottom', fontSize: 11, color: textColor },
      // 原始数据（点击用）
      _raw: n,
    }
  })
  const links = visibleEdges.value.map(e => ({
    source: String(e.src), target: String(e.dst),
    lineStyle: { width: 1 + (e.weight || 0) * 5, opacity: selected.value ? 0.5 : 0.9 },
    value: e.weight,
    _shared: e.shared_entities,
  }))
  return {
    backgroundColor: bgColor,
    tooltip: {
      formatter: (p: any) => {
        if (p.dataType === 'edge') {
          // B3: shared_entities 为 top-3 语义实体对 [{a,b,cos}]
          const sh: SharedEntityPair[] = p.data._shared || []
          const pairs = sh.map(s => `${s.a} ↔ ${s.b} <b>(${(s.cos ?? 0).toFixed(3)})</b>`)
            .join('<br/>&nbsp;&nbsp;• ')
          return `weight: <b>${p.data.value?.toFixed(4)}</b><br/>语义实体对 (top-${sh.length}):<br/>&nbsp;&nbsp;• ${pairs || '—'}`
        }
        const n: GraphNode = p.data._raw
        return `<b>${n.title}</b><br/>year: ${n.year ?? '—'}<br/>关键词: ${n.top_keywords.join(', ') || '—'}<br/>实体: ${n.top_entities.map(e => e.name).join(', ') || '—'}`
      },
    },
    legend: [{ data: years.value.map(y => y === UNKNOWN_YEAR ? '未知年份' : String(y)), top: 10, textStyle: { color: textColor } }],
    series: [{
      type: 'graph', layout: 'force', roam: true, draggable: true,
      categories: years.value.map(y => ({ name: y === UNKNOWN_YEAR ? '未知年份' : String(y) })),
      force: { repulsion: 240, edgeLength: [80, 200], gravity: 0.08 },
      data: nodes, links, focusNodeAdjacency: true,
      edgeSymbol: ['none', 'none'],
      lineStyle: { color: lineColor, curveness: 0.1 },
      emphasis: { focus: 'adjacency', lineStyle: { width: 6 } },
    }],
  }
})

// ---- 节点点击：详情 + 1 跳邻居高亮 ----
async function onChartClick(p: any) {
  if (p.dataType !== 'node' || !p.data?._raw) return
  const n: GraphNode = p.data._raw
  selected.value = n
  drawerOpen.value = true
  neighborIds.value = new Set()
  try {
    const res = await fetchNeighbors(n.paper_id)
    neighborIds.value = new Set(res.neighbors.map(x => x.paper_id))
  } catch {
    /* 邻居接口失败则只高亮种子 */
  }
}
function clearHighlight() {
  selected.value = null
  neighborIds.value = new Set()
  drawerOpen.value = false
}
</script>

<template>
  <div style="display:flex;height:100%">
    <!-- 左侧控制栏 -->
    <div style="width:260px;padding:12px;border-right:1px solid var(--border);overflow:auto">
      <h3 class="pa-title-serif" style="margin:4px 0 12px">🕸️ 知识图谱</h3>
      <el-button type="primary" :loading="loading" @click="load" style="margin-bottom:12px">刷新数据</el-button>
      <el-input v-model="kwFilter" placeholder="按关键词/实体过滤" clearable style="margin-bottom:12px" />
      <div style="margin-bottom:4px;font-size:13px;color:var(--ink-2)">年份下限：{{ yearMin ?? '不限' }}</div>
      <el-slider v-model="yearMin" :min="realYears[0] ?? 2010" :max="realYears[realYears.length - 1] ?? 2026"
                 :step="1" show-stopper :marks="false" />
      <el-button size="small" @click="yearMin = null; kwFilter = ''" style="margin-top:8px">重置过滤</el-button>
      <el-divider />
      <div style="font-size:13px;color:var(--muted)">
        节点：{{ data?.count?.nodes ?? 0 }} · 边：{{ visibleEdges.length }}（weight≥{{ WEIGHT_THRESHOLD }}）
      </div>
      <div style="font-size:12px;color:var(--muted);margin-top:8px">
        点击节点高亮 1 跳邻居（推理类图扩展路径）；滚轮缩放、拖拽平移。
      </div>
    </div>

    <!-- 图谱画布 -->
    <div style="flex:1;position:relative">
      <div v-if="loading" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--muted)">
        加载中…
      </div>
      <div v-else-if="error" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--danger)">
        {{ error }}
      </div>
      <div v-else-if="!data?.nodes?.length" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--muted)">
        暂无图谱数据，请先上传 / 检索论文入库
      </div>
      <v-chart v-else :option="option" autoresize style="height:100%;width:100%" @click="onChartClick" />
    </div>

    <!-- 节点详情抽屉 -->
    <el-drawer v-model="drawerOpen" :title="selected?.title" size="360px" direction="rtl">
      <template v-if="selected">
        <p style="color:var(--muted)">{{ selected.year ?? '—' }} · paper_id {{ selected.paper_id }}</p>
        <h4>关键词</h4>
        <el-tag v-for="k in selected.top_keywords" :key="k" style="margin:2px">{{ k }}</el-tag>
        <h4 style="margin-top:12px">类型化实体</h4>
        <el-tag v-for="(e, i) in selected.top_entities" :key="i" type="info" style="margin:2px">
          {{ e.name }}<span style="opacity:.6"> · {{ e.type }}</span>
        </el-tag>
        <h4 style="margin-top:12px">摘要</h4>
        <p style="font-size:13px;line-height:1.6">{{ selected.top_summary }}</p>
        <h4 style="margin-top:12px">1 跳邻居（weight≥{{ WEIGHT_THRESHOLD }}）</h4>
        <div v-if="neighborIds.size === 0" style="color:var(--muted);font-size:13px">无邻居</div>
        <div v-for="pid in neighborIds" :key="pid" style="font-size:13px;margin:2px 0">
          {{ data?.nodes.find(n => n.paper_id === pid)?.title ?? '#' + pid }}
        </div>
        <div style="margin-top:16px;display:flex;gap:8px;align-items:center">
          <el-link v-if="selected.pdf_url" type="primary" :href="selected.pdf_url" target="_blank">
            打开 PDF
          </el-link>
          <el-button size="small" @click="clearHighlight">取消高亮</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>
