<template>
  <div class="page">
    <div class="page-head">
      <h2>项目列表</h2>
      <el-button type="primary" v-perm="'project:create'" @click="openCreate">新建项目</el-button>
    </div>
    <div class="page-card">
      <div class="toolbar">
        <el-input v-model="filters.keyword" placeholder="项目名称 / 编码" clearable style="width: 220px" @keyup.enter="search" />
        <el-select v-model="filters.status" placeholder="项目状态" clearable style="width: 130px">
          <el-option label="进行中" value="active" /><el-option label="已归档" value="archived" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>
      <el-table border :data="list" v-loading="loading" size="small">
        <el-table-column prop="code" label="项目编码" width="104" />
        <el-table-column label="项目名称" min-width="140">
          <template #default="{ row }"><span class="link" @click="$router.push(`/projects/${row.id}`)">{{ row.name }}</span></template>
        </el-table-column>
        <el-table-column prop="description" label="描述" min-width="140" show-overflow-tooltip />
        <el-table-column prop="owner_name" label="负责人" width="90" />
        <el-table-column prop="member_count" label="成员" width="58" />
        <el-table-column prop="page_count" label="页面对象" width="80" />
        <el-table-column prop="case_count" label="用例" width="58" />
        <el-table-column label="状态" width="82">
          <template #default="{ row }">
            <el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small">{{ row.status === 'active' ? '进行中' : '已归档' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="132"><template #default="{ row }">{{ fmt(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" width="270" fixed="right">
          <template #default="{ row }">
            <span class="link" @click="$router.push(`/projects/${row.id}`)">进入项目</span>
            <span class="link" style="margin-left:8px" v-perm="'report:view'" @click="openBundle(row)">报告集</span>
            <span class="link" style="margin-left:8px" v-perm="'project:edit'" @click="openEdit(row)">编辑</span>
            <span class="link" style="margin-left:8px" v-perm="'project:edit'" @click="toggleArchive(row)">{{ row.status === 'active' ? '归档' : '恢复' }}</span>
            <span class="link danger" style="margin-left:8px" v-perm="'project:delete'" @click="removeProject(row)">删除</span>
          </template>
        </el-table-column>
        <template #empty><div class="empty-tip">暂无项目，点击右上角“新建项目”开始</div></template>
      </el-table>
      <div class="pager">
        <el-pagination background layout="total, sizes, prev, pager, next" :total="total" v-model:current-page="page"
                       v-model:page-size="pageSize" :page-sizes="[10, 20, 50]" @current-change="load" @size-change="search" />
      </div>
    </div>

    <el-dialog v-model="dlg.visible" :title="dlg.id ? '编辑项目' : '新建项目'" width="480px" destroy-on-close>
      <el-form :model="form" label-width="86px">
        <el-form-item label="项目编码" required><el-input v-model="form.code" placeholder="如 SHOP-2026，2-32 位字母数字下划线" /></el-form-item>
        <el-form-item label="项目名称" required><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="项目描述"><el-input v-model="form.description" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="save">确定</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="ov.visible" size="62%" destroy-on-close>
      <template #header>
        <div style="display:flex;align-items:center;gap:12px">
          <span style="font-size:16px;font-weight:600">{{ ov.project ? ov.project.name : '' }} · 报告集</span>
          <el-button type="primary" size="small" :loading="ov.exporting" @click="exportBundle">导出报告集 (ZIP)</el-button>
        </div>
      </template>
      <div v-loading="ov.loading">
        <template v-if="ov.data">
          <div class="section-title" style="margin-top:0">执行总览</div>
          <el-descriptions :column="4" border size="small" style="margin-bottom:12px">
            <el-descriptions-item label="任务总数">{{ ov.data.total }}</el-descriptions-item>
            <el-descriptions-item label="已完成">{{ ov.data.done }}</el-descriptions-item>
            <el-descriptions-item label="执行中 / 排队">{{ ov.data.active }}</el-descriptions-item>
            <el-descriptions-item label="异常 / 取消">
              <span style="color:#c0392b">{{ ov.data.error }}</span> / {{ ov.data.cancelled }}
            </el-descriptions-item>
            <el-descriptions-item label="用例执行总数">{{ ov.data.totalCases }}</el-descriptions-item>
            <el-descriptions-item label="通过 / 失败">
              <span style="color:#2e8b57">{{ ov.data.passed }}</span> /
              <span style="color:#c0392b">{{ ov.data.failed }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="总体通过率">
              <el-tag :type="Number(ov.data.passRate) >= 90 ? 'success' : Number(ov.data.passRate) >= 60 ? 'warning' : 'danger'" size="small">{{ ov.data.passRate }}%</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="累计执行耗时">{{ fmtDuration(ov.data.duration) }}</el-descriptions-item>
          </el-descriptions>
          <el-alert v-if="ov.data.failedTasks" type="warning" :closable="false" style="margin-bottom:10px"
                    :title="`有 ${ov.data.failedTasks} 个任务存在失败用例，可点对应报告查看失败明细与截图`" />
          <el-alert v-else type="success" :closable="false" style="margin-bottom:10px" title="所有已完成任务用例全部通过" />
          <div class="section-title">任务明细</div>
          <el-table border :data="ov.data.tasks" size="small">
            <el-table-column prop="id" label="ID" width="52" />
            <el-table-column label="任务名称" min-width="150">
              <template #default="{ row }">{{ row.name }}</template>
            </el-table-column>
            <el-table-column label="触发" width="80">
              <template #default="{ row }">{{ { manual: '手动执行', cron: '定时调度', debug: '用例调试' }[row.trigger_type] || row.trigger_type }}</template>
            </el-table-column>
            <el-table-column label="用例(总/过/败)" width="118">
              <template #default="{ row }">{{ row.total_cases }} / <span style="color:#16a34a">{{ row.passed_cases }}</span> / <span style="color:#dc2626">{{ row.failed_cases }}</span></template>
            </el-table-column>
            <el-table-column label="通过率" width="76"><template #default="{ row }">{{ row.pass_rate }}%</template></el-table-column>
            <el-table-column label="耗时" width="82"><template #default="{ row }">{{ fmtDuration(row.duration_ms) }}</template></el-table-column>
            <el-table-column label="结束时间" width="134"><template #default="{ row }">{{ fmt(row.finished_at || row.created_at) }}</template></el-table-column>
            <el-table-column label="报告" width="64">
              <template #default="{ row }">
                <span class="link" v-if="row.report_id" @click="$router.push(`/reports/${row.report_id}`)">查看</span>
                <span v-else class="muted">-</span>
              </template>
            </el-table-column>
          </el-table>
          <div class="muted" style="margin-top:8px;font-size:12px">统计范围：该项目最近 {{ ov.data.tasks.length }} 个任务（含未完成）；导出的报告集为离线 HTML 文档集，总报告可点击跳转各任务子报告。</div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'

const loading = ref(false)
const list = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive({ keyword: '', status: '' })
const dlg = reactive({ visible: false, id: null, saving: false })
const form = reactive({ code: '', name: '', description: '' })

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function fmtDuration(ms) {
  ms = Number(ms || 0)
  if (ms < 1000) return ms + ' ms'
  const s = ms / 1000
  return s < 60 ? s.toFixed(1) + ' s' : `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒`
}

const ov = reactive({ visible: false, loading: false, exporting: false, project: null, data: null })
function isActive(s) { return ['pending', 'queued', 'running'].includes(s) }
async function openBundle(row) {
  ov.project = row
  ov.visible = true
  ov.loading = true
  ov.data = null
  try {
    const data = await api.get('/tasks/', { project: row.id, page: 1, page_size: 200 })
    const tasks = data.results || []
    const done = tasks.filter((t) => t.status === 'done')
    const sum = (k) => done.reduce((a, t) => a + Number(t[k] || 0), 0)
    const totalCases = sum('total_cases')
    const passed = sum('passed_cases')
    const failed = sum('failed_cases')
    ov.data = {
      total: data.count ?? tasks.length,
      done: done.length,
      active: tasks.filter((t) => isActive(t.status)).length,
      cancelled: tasks.filter((t) => t.status === 'cancelled').length,
      error: tasks.filter((t) => t.status === 'error').length,
      totalCases, passed, failed,
      passRate: totalCases ? ((passed / totalCases) * 100).toFixed(1) : '0.0',
      duration: sum('duration_ms'),
      failedTasks: done.filter((t) => t.failed_cases > 0).length,
      tasks,
    }
  } catch (e) { ov.visible = false } finally { ov.loading = false }
}
async function exportBundle() {
  ov.exporting = true
  try {
    await api.download(`/projects/${ov.project.id}/export-bundle/`, {},
      `报告集_${ov.project.name}_${new Date().toISOString().slice(0, 10)}.zip`)
    ElMessage.success('报告集已开始下载，解压后双击 index.html 即可离线查看')
  } catch (e) { /* ignore */ } finally { ov.exporting = false }
}

async function load() {
  loading.value = true
  try {
    const data = await api.get('/projects/', { page: page.value, page_size: pageSize.value, ...filters })
    list.value = data.results
    total.value = data.count
  } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { filters.keyword = ''; filters.status = ''; search() }

function openCreate() {
  dlg.id = null
  Object.assign(form, { code: '', name: '', description: '' })
  dlg.visible = true
}
function openEdit(row) {
  dlg.id = row.id
  Object.assign(form, { code: row.code, name: row.name, description: row.description })
  dlg.visible = true
}
async function save() {
  dlg.saving = true
  try {
    if (dlg.id) {
      await api.put(`/projects/${dlg.id}/`, { ...form })
      ElMessage.success('保存成功')
    } else {
      await api.post('/projects/', { ...form })
      ElMessage.success('创建成功')
    }
    dlg.visible = false
    load()
  } catch (e) { /* ignore */ } finally { dlg.saving = false }
}
async function toggleArchive(row) {
  const target = row.status === 'active' ? 'archived' : 'active'
  const tip = target === 'archived' ? '归档后项目及其测试资产只读，不能修改、提交任务或执行计划。' : '恢复后项目可继续编辑和执行。'
  try { await ElMessageBox.confirm(tip, target === 'archived' ? '归档项目' : '恢复项目', { type: 'warning' }) } catch (e) { return }
  try {
    await api.post(`/projects/${row.id}/archive/`, { status: target })
    ElMessage.success(target === 'archived' ? '项目已归档' : '项目已恢复')
    load()
  } catch (e) { /* 错误已由拦截器提示 */ }
}
async function removeProject(row) {
  try { await ElMessageBox.confirm(`确定删除项目「${row.name}」吗？项目下的页面对象、用例、计划、任务与报告将一并删除，且不可恢复。`, '删除项目', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/projects/${row.id}/`)
    ElMessage.success('已删除')
    load()
  } catch (e) { /* ignore */ }
}
onMounted(load)
</script>
