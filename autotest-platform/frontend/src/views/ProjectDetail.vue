<template>
  <div class="page">
    <div class="project-hero">
      <div class="ph-left">
        <el-button class="back-btn" circle plain @click="$router.push('/projects')"><el-icon><ArrowLeft /></el-icon></el-button>
        <div class="ph-info">
          <div class="ph-title">
            <span class="name">{{ project.name || '' }}</span>
            <el-tag v-if="project.status" size="small" :type="project.status === 'active' ? 'success' : 'info'" effect="light">
              {{ project.status === 'active' ? '进行中' : '已归档' }}
            </el-tag>
            <span class="code-chip">{{ project.code }}</span>
          </div>
          <div class="ph-sub">
            负责人 {{ project.owner_name || '-' }} · 创建于 {{ fmt(project.created_at) || '-' }}
            <template v-if="project.status === 'archived'"> · 项目已归档，只读</template>
          </div>
        </div>
      </div>
      <div class="ph-right">
        <div class="ph-mini"><span>页面对象</span><b>{{ stats.pages }}</b></div>
        <div class="ph-divider"></div>
        <div class="ph-mini"><span>测试用例</span><b>{{ stats.cases }}</b></div>
        <div class="ph-divider"></div>
        <div class="ph-mini"><span>测试任务</span><b>{{ stats.tasks }}</b></div>
      </div>
    </div>

    <div class="page-card tabs-card">
      <el-tabs v-model="tab">
        <el-tab-pane label="概览" name="overview" />
        <el-tab-pane label="项目成员" name="members" />
        <el-tab-pane label="测试环境" name="envs" />
        <el-tab-pane v-if="hasPerm('pom:view') || !!project.my_role" label="页面对象" name="pages" />
        <el-tab-pane v-if="hasPerm('case:view') || !!project.my_role" label="测试用例" name="cases" />
        <el-tab-pane v-if="hasPerm('suite:view') || !!project.my_role" label="测试套件" name="suites" />
        <el-tab-pane v-if="hasPerm('plan:view') || !!project.my_role" label="测试计划" name="plans" />
        <el-tab-pane v-if="hasPerm('task:view') || !!project.my_role" label="任务" name="tasks" />
      </el-tabs>

      <div v-if="tab === 'overview'" v-loading="loading">
        <div class="cards-row" style="margin-bottom:16px">
          <div class="stat-card">
            <span class="stat-icon cyan"><el-icon><Collection /></el-icon></span>
            <div><div class="num primary">{{ stats.pages }}</div><div class="label">页面对象</div></div>
          </div>
          <div class="stat-card">
            <span class="stat-icon purple"><el-icon><List /></el-icon></span>
            <div><div class="num">{{ stats.cases }}</div><div class="label">测试用例</div></div>
          </div>
          <div class="stat-card">
            <span class="stat-icon"><el-icon><Files /></el-icon></span>
            <div><div class="num">{{ stats.suites }}</div><div class="label">测试套件</div></div>
          </div>
          <div class="stat-card">
            <span class="stat-icon orange"><el-icon><Calendar /></el-icon></span>
            <div><div class="num">{{ stats.plans }}</div><div class="label">测试计划</div></div>
          </div>
          <div class="stat-card">
            <span class="stat-icon orange"><el-icon><VideoPlay /></el-icon></span>
            <div><div class="num orange">{{ stats.tasks }}</div><div class="label">测试任务</div></div>
          </div>
          <div class="stat-card">
            <span class="stat-icon"><el-icon><DataAnalysis /></el-icon></span>
            <div><div class="num">{{ stats.reports }}</div><div class="label">测试报告</div></div>
          </div>
          <div class="stat-card">
            <span class="stat-icon green"><el-icon><UserFilled /></el-icon></span>
            <div><div class="num">{{ stats.members }}</div><div class="label">项目成员</div></div>
          </div>
        </div>

        <div class="overview-grid">
          <div>
            <div class="section-title" style="margin-top:0">项目描述</div>
            <p class="desc">{{ project.description || '（暂无描述）' }}</p>
          </div>
          <div class="flow-card">
            <div class="flow-title">推荐流程</div>
            <div class="flow-steps">
              <span>配置测试环境</span><i>→</i>
              <span>定义页面对象与元素</span><i>→</i>
              <span>编排用例</span><i>→</i>
              <span>组建套件</span><i>→</i>
              <span>创建计划并执行</span><i>→</i>
              <span>查看报告</span>
            </div>
          </div>
        </div>

        <el-descriptions :column="3" border size="small" style="margin-top:16px">
          <el-descriptions-item label="项目编码">{{ project.code }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{ project.owner_name }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmt(project.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="测试环境">{{ stats.environments }} 个</el-descriptions-item>
          <el-descriptions-item label="我的项目角色">{{ roleLabel(project.my_role) }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">{{ fmt(project.updated_at) }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <MembersTab v-else-if="tab === 'members'" :project="project" @refresh="loadStats" />
      <EnvTab v-else-if="tab === 'envs'" :project="project" @refresh="loadStats" />
      <PagesTab v-else-if="tab === 'pages'" :project="project" />
      <CasesTab v-else-if="tab === 'cases'" :project="project" />
      <SuitesTab v-else-if="tab === 'suites'" :project="project" />
      <PlansTab v-else-if="tab === 'plans'" :project="project" />
      <TasksTab v-else-if="tab === 'tasks'" :project="project" :focus="route.query.focus" />
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { hasPerm } from '../store'
import MembersTab from './project/MembersTab.vue'
import EnvTab from './project/EnvTab.vue'
import PagesTab from './project/PagesTab.vue'
import CasesTab from './project/CasesTab.vue'
import SuitesTab from './project/SuitesTab.vue'
import PlansTab from './project/PlansTab.vue'
import TasksTab from './project/TasksTab.vue'

const route = useRoute()
const tab = ref('overview')
const loading = ref(false)
const project = ref({})
const stats = reactive({ members: 0, environments: 0, pages: 0, cases: 0, suites: 0, plans: 0, tasks: 0, reports: 0 })

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function roleLabel(r) { return { admin: '系统管理员（全部数据）', manager: '项目管理员', tester: '测试工程师', guest: '只读访客' }[r] || r || '-' }

async function loadProject() {
  project.value = await api.get(`/projects/${route.params.id}/`)
}
async function loadStats() {
  const data = await api.get(`/projects/${route.params.id}/stats/`, null, { silent: true })
  Object.assign(stats, data)
}

async function init() {
  loading.value = true
  try {
    await Promise.all([loadProject(), loadStats()])
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
onMounted(() => {
  if (route.query.tab) tab.value = String(route.query.tab)
  init()
})
watch(() => route.params.id, () => { tab.value = route.query.tab ? String(route.query.tab) : 'overview'; init() })
watch(() => route.query.tab, (t) => { if (t) tab.value = String(t) })
</script>

<style scoped>
.project-hero {
  position: relative; overflow: hidden; display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 18px 22px; margin-bottom: 14px; border-radius: 14px;
  background:
    radial-gradient(380px 200px at 100% 0%, rgba(191, 212, 255, .55) 0%, transparent 70%),
    linear-gradient(100deg, #ffffff 0%, #f7faff 55%, #eef4ff 100%);
  border: 1px solid var(--line); box-shadow: var(--shadow-sm);
}
.project-hero::before {
  content: ''; position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
  background: linear-gradient(180deg, #60a5fa, #2563eb);
}
.ph-left { display: flex; align-items: center; gap: 14px; min-width: 0; }
.back-btn { flex: none; }
.ph-info { min-width: 0; }
.ph-title { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.ph-title .name { font-size: 21px; font-weight: 700; color: var(--ink-900); letter-spacing: .3px; }
.code-chip {
  font-family: Consolas, Monaco, monospace; font-size: 12px; color: var(--brand-600);
  background: var(--brand-50); border: 1px solid var(--brand-100); padding: 2px 9px; border-radius: 6px;
}
.ph-sub { margin-top: 6px; font-size: 12.5px; color: var(--ink-400); }
.ph-right { display: flex; align-items: center; gap: 18px; flex: none; }
.ph-mini { display: flex; flex-direction: column; align-items: center; gap: 2px; }
.ph-mini span { font-size: 12px; color: var(--ink-400); }
.ph-mini b { font-size: 19px; font-weight: 700; color: var(--ink-900); font-variant-numeric: tabular-nums; }
.ph-divider { width: 1px; height: 26px; background: var(--line); }
.tabs-card { padding-top: 8px; }
.overview-grid { display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; align-items: stretch; }
.desc { white-space: pre-wrap; color: #4a586b; margin: 0; line-height: 1.75; font-size: 13.5px; }
.flow-card { background: #f8faff; border: 1px dashed #c9daf8; border-radius: 10px; padding: 12px 16px; }
.flow-title { font-size: 13px; font-weight: 600; color: var(--ink-700); margin-bottom: 8px; }
.flow-steps { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; color: var(--ink-600); }
.flow-steps span { background: #fff; border: 1px solid #dbe6fa; border-radius: 6px; padding: 3px 8px; }
.flow-steps i { font-style: normal; color: #9db6de; }
@media (max-width: 1100px) {
  .ph-right { display: none; }
  .overview-grid { grid-template-columns: 1fr; }
}
</style>
