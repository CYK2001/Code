<template>
  <div class="page">
    <div class="hero">
      <div class="hero-left">
        <div class="hero-hi">{{ greeting }}，{{ userName }}</div>
        <div class="hero-sub">{{ today }} · 当前可访问 {{ c.projects }} 个项目，累计 {{ c.cases }} 条测试用例</div>
      </div>
      <div class="hero-actions">
        <el-button class="hero-btn" @click="$router.push('/projects')"><el-icon><Folder /></el-icon>进入项目</el-button>
      </div>
    </div>

    <div class="cards-row four" style="margin-top:14px">
      <div class="stat-card">
        <span class="stat-icon"><el-icon><Folder /></el-icon></span>
        <div><div class="num primary">{{ c.projects }}</div><div class="label">可访问项目</div></div>
      </div>
      <div class="stat-card">
        <span class="stat-icon cyan"><el-icon><Collection /></el-icon></span>
        <div><div class="num">{{ c.pages }}</div><div class="label">页面对象</div></div>
      </div>
      <div class="stat-card">
        <span class="stat-icon purple"><el-icon><List /></el-icon></span>
        <div><div class="num">{{ c.cases }}</div><div class="label">测试用例</div></div>
      </div>
      <div class="stat-card">
        <span class="stat-icon"><el-icon><DataAnalysis /></el-icon></span>
        <div><div class="num">{{ c.reports }}</div><div class="label">测试报告</div></div>
      </div>
    </div>
    <div class="cards-row three" style="margin-top:14px">
      <div class="stat-card">
        <span class="stat-icon orange"><el-icon><VideoPlay /></el-icon></span>
        <div><div class="num orange">{{ c.tasks_running }}</div><div class="label">进行中任务</div></div>
      </div>
      <div class="stat-card">
        <span class="stat-icon green"><el-icon><CircleCheck /></el-icon></span>
        <div><div class="num green">{{ c.tasks_today_done }}</div><div class="label">今日完成任务</div></div>
      </div>
      <div class="stat-card">
        <span class="stat-icon green"><el-icon><TrendCharts /></el-icon></span>
        <div><div class="num green">{{ c.pass_rate_avg }}%</div><div class="label">近10次平均通过率</div></div>
      </div>
    </div>

    <div class="grid2">
      <div class="page-card">
        <div class="card-head">
        <div class="section-title" style="margin:0">最近任务</div>
        </div>
        <el-table border :data="d.recent_tasks" size="small" style="width:100%" v-loading="loading">
          <el-table-column prop="id" label="#" width="56" />
          <el-table-column prop="name" label="任务名称" min-width="180" show-overflow-tooltip />
          <el-table-column prop="project" label="项目" min-width="110" show-overflow-tooltip />
          <el-table-column label="状态" width="92">
            <template #default="{ row }"><el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag></template>
          </el-table-column>
          <el-table-column label="通过率" width="84">
            <template #default="{ row }">{{ row.pass_rate }}%</template>
          </el-table-column>
          <el-table-column label="创建时间" width="150">
            <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
          </el-table-column>
          <template #empty><div class="empty-tip">暂无任务</div></template>
        </el-table>
      </div>
      <div class="page-card">
        <div class="card-head">
          <div class="section-title" style="margin:0">最近执行通过率趋势</div>
          <span class="muted">近 {{ d.trend.length }} 次</span>
        </div>
        <div v-if="!d.trend || !d.trend.length" class="empty-tip">暂无已完成任务</div>
        <div v-for="t in d.trend" :key="t.id" class="trend-row">
          <div class="trend-label" :title="t.name">#{{ t.id }} {{ t.name }}</div>
          <div class="trend-bar"><div class="trend-fill" :style="{ width: t.pass_rate + '%', background: barColor(t.pass_rate) }"></div></div>
          <div class="trend-val" :style="{ color: barColor(t.pass_rate) }">{{ t.pass_rate }}%</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { store } from '../store'

const loading = ref(false)
const c = reactive({ projects: 0, pages: 0, cases: 0, tasks: 0, reports: 0, tasks_running: 0, tasks_today_done: 0, pass_rate_avg: 0 })
const d = reactive({ recent_tasks: [], trend: [] })

const userName = computed(() => store.user?.name || store.user?.username || '用户')
const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '夜深了'
  if (h < 12) return '上午好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})
const today = computed(() => new Date().toLocaleDateString('zh-CN', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'long' }))

function statusLabel(s) {
  return { pending: '待执行', queued: '排队中', running: '执行中', done: '已完成', cancelled: '已取消', error: '执行异常' }[s] || s
}
function statusType(s) {
  return { pending: 'info', queued: 'info', running: 'warning', done: 'success', cancelled: 'info', error: 'danger' }[s] || 'info'
}
function barColor(v) { return v >= 90 ? '#16a34a' : v >= 60 ? '#d97706' : '#dc2626' }
function fmtTime(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }

async function load() {
  loading.value = true
  try {
    const data = await api.get('/dashboard')
    Object.assign(c, data.counts)
    d.recent_tasks = data.recent_tasks
    d.trend = data.trend
  } finally { loading.value = false }
}
onMounted(load)
</script>

<style scoped>
.hero {
  position: relative; overflow: hidden; display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 22px 26px; border-radius: 16px; color: #fff;
  background:
    radial-gradient(420px 200px at 96% -30%, rgba(125, 211, 252, .35) 0%, transparent 70%),
    linear-gradient(115deg, #1e3a8a 0%, #2563eb 55%, #3b82f6 100%);
  box-shadow: 0 14px 30px -16px rgba(37, 99, 235, .55);
}
.hero::after {
  content: ''; position: absolute; right: -40px; bottom: -110px; width: 220px; height: 220px; border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, .18); box-shadow: 0 0 0 36px rgba(255, 255, 255, .05);
}
.hero-left { position: relative; z-index: 1; min-width: 0; }
.hero-hi { font-size: 21px; font-weight: 600; letter-spacing: .5px; }
.hero-sub { margin-top: 7px; font-size: 13px; color: rgba(226, 236, 255, .82); }
.hero-actions { position: relative; z-index: 1; display: flex; gap: 10px; flex-wrap: wrap; }
.hero-btn {
  background: rgba(255, 255, 255, .14); border: 1px solid rgba(255, 255, 255, .28); color: #fff;
  border-radius: 9px; backdrop-filter: blur(4px);
}
.hero-btn:hover, .hero-btn:focus { background: rgba(255, 255, 255, .24); border-color: rgba(255, 255, 255, .4); color: #fff; }
.hero-btn .el-icon { margin-right: 5px; }
.cards-row.four { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.cards-row.three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.grid2 { display: grid; grid-template-columns: 1.5fr 1fr; gap: 14px; margin-top: 14px; align-items: start; }
.card-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.trend-row { display: flex; align-items: center; gap: 10px; margin: 13px 0; }
.trend-label { width: 150px; font-size: 12px; color: #56657a; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.trend-bar { flex: 1; height: 9px; background: #edf1f7; border-radius: 6px; overflow: hidden; }
.trend-fill { height: 100%; border-radius: 6px; transition: width .4s ease; }
.trend-val { width: 50px; text-align: right; font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
@media (max-width: 1100px) {
  .grid2 { grid-template-columns: 1fr; }
  .hero { flex-direction: column; align-items: flex-start; }
  .cards-row.four { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .cards-row.three { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
