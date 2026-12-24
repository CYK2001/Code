<template>
  <div>
    <div class="toolbar">
      <el-select v-model="filters.status" placeholder="任务状态" clearable style="width: 130px" @change="search">
        <el-option v-for="(l, k) in statusLabels" :key="k" :label="l" :value="k" />
      </el-select>
      <el-input v-model="filters.keyword" placeholder="任务名称 / 任务ID" clearable style="width: 200px" @keyup.enter="search" />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="reset">重置</el-button>
      <span class="spacer"></span>
      <span class="muted" v-if="hasActive">有任务正在执行，每 3 秒自动刷新</span>    </div>
    <el-table border :data="list" v-loading="loading" size="small">
      <el-table-column prop="id" label="ID" width="52" />
      <el-table-column label="任务名称" min-width="160">
        <template #default="{ row }"><span class="link" @click="openDetail(row.id)">{{ row.name }}</span></template>
      </el-table-column>
      <el-table-column prop="env_name" label="环境" width="92" show-overflow-tooltip />
      <el-table-column label="触发" width="80">
        <template #default="{ row }">{{ triggerLabel(row.trigger_type) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="88">
        <template #default="{ row }"><el-tag :type="statusType(row.status)" size="small">{{ statusLabels[row.status] || row.status }}</el-tag></template>
      </el-table-column>
      <el-table-column label="用例(总/过/败)" width="118">
        <template #default="{ row }">{{ row.total_cases }} / <span style="color:#16a34a">{{ row.passed_cases }}</span> / <span style="color:#dc2626">{{ row.failed_cases }}</span></template>
      </el-table-column>
      <el-table-column label="通过率" width="76"><template #default="{ row }">{{ row.pass_rate }}%</template></el-table-column>
      <el-table-column label="耗时" width="82"><template #default="{ row }">{{ fmtDuration(row.duration_ms) }}</template></el-table-column>
      <el-table-column label="邮件通知" width="90">
        <template #default="{ row }">
          <el-tag v-if="row.notify_email" :type="row.notify_email.state" size="small" :title="row.notify_email.text">{{ row.notify_email.short }}</el-tag>
          <span v-else class="muted">-</span>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" width="134"><template #default="{ row }">{{ fmt(row.created_at) }}</template></el-table-column>
      <el-table-column label="操作" width="176" fixed="right">
        <template #default="{ row }">
          <span class="link" @click="openDetail(row.id)">详情</span>
          <span class="link" style="margin-left:8px" v-if="row.report_id" @click="$router.push(`/reports/${row.report_id}`)">报告</span>
          <span class="link" style="margin-left:8px" v-if="!isActive(row.status) && row.report_id && canWrite" @click="resendEmail(row)">重发邮件</span>
          <span class="link danger" style="margin-left:8px" v-if="isActive(row.status) && canWrite" @click="cancelTask(row)">取消</span>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">本项目暂无任务，可在「测试计划」中立即执行计划，或在「测试用例」中调试运行</div></template>
    </el-table>
    <div class="pager">
      <el-pagination background layout="total, sizes, prev, pager, next" :total="total" v-model:current-page="page"
                     v-model:page-size="pageSize" :page-sizes="[10, 20, 50]" @current-change="load" @size-change="search" />
    </div>

    <el-drawer v-model="drawer.visible" :title="detail ? `任务详情 #${detail.id}` : '任务详情'" size="72%" destroy-on-close>
      <div v-if="detail" v-loading="drawer.loading">
        <div class="toolbar">
          <el-tag :type="statusType(detail.status)">{{ statusLabels[detail.status] }}</el-tag>
          <b style="font-size:15px">{{ detail.name }}</b>
          <span class="spacer"></span>
          <el-button v-if="detail.report_id" type="primary" size="small" @click="$router.push(`/reports/${detail.report_id}`)">查看报告</el-button>
          <el-button v-if="!isActive(detail.status) && detail.report_id && canWrite" size="small" @click="resendEmail(detail)">重发邮件</el-button>
          <el-button v-if="isActive(detail.status) && canWrite" type="danger" size="small" @click="cancelTask(detail)">取消任务</el-button>
        </div>
        <el-alert v-if="detail.error_msg" type="error" :closable="false" :title="'任务执行异常'" :description="detail.error_msg" style="margin-bottom:10px" />
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="测试计划">{{ detail.plan_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="测试环境">{{ detail.env_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="触发方式">{{ triggerLabel(detail.trigger_type) }}</el-descriptions-item>
          <el-descriptions-item label="执行节点">{{ detail.worker_id || '-' }}</el-descriptions-item>
          <el-descriptions-item label="执行人">{{ detail.created_by_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="耗时">{{ fmtDuration(detail.duration_ms) }}</el-descriptions-item>
          <el-descriptions-item label="开始时间">{{ fmt(detail.started_at) || '-' }}</el-descriptions-item>
          <el-descriptions-item label="结束时间">{{ fmt(detail.finished_at) || '-' }}</el-descriptions-item>
          <el-descriptions-item label="通过率">{{ detail.pass_rate }}%</el-descriptions-item>
          <el-descriptions-item label="用例总数">{{ detail.total_cases }}</el-descriptions-item>
          <el-descriptions-item label="通过 / 失败 / 跳过 / 错误">
            <span style="color:#2e8b57">{{ detail.passed_cases }}</span> /
            <span style="color:#c0392b">{{ detail.failed_cases }}</span> /
            {{ detail.skipped_cases }} / {{ detail.error_cases }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detail.notify_status" label="邮件通知">
            <el-tag :type="detail.notify_status.state" size="small">{{ detail.notify_status.text }}</el-tag>
          </el-descriptions-item>
        </el-descriptions>

        <div class="section-title">用例执行明细</div>
        <div v-if="!detail.case_results || !detail.case_results.length" class="empty-tip">暂无用例结果</div>
        <el-collapse v-model="activeNames">
          <el-collapse-item v-for="cr in detail.case_results" :key="cr.id" :name="cr.id">
            <template #title>
              <span style="margin-right:10px">{{ cr.seq }}. {{ cr.case_code }} {{ cr.case_name }}</span>
              <el-tag :type="resultType(cr.result)" size="small" style="margin-right:8px">{{ resultLabel(cr.result) }}</el-tag>
              <span class="muted">{{ fmtDuration(cr.duration_ms) }}<span v-if="cr.retry_no"> · 重试 {{ cr.retry_no }} 次</span></span>
            </template>
            <el-alert v-if="cr.error_msg" type="error" :closable="false" :title="cr.error_msg" style="margin-bottom:8px" />
            <el-table border :data="cr.steps" size="small">
              <el-table-column prop="step_seq" label="步" width="46" />
              <el-table-column prop="operation" label="操作" width="110" />
              <el-table-column prop="description" label="步骤描述" min-width="140" show-overflow-tooltip />
              <el-table-column label="结果" width="74">
                <template #default="{ row }"><el-tag :type="resultType(row.result)" size="small">{{ resultLabel(row.result) }}</el-tag></template>
              </el-table-column>
              <el-table-column label="耗时" width="74"><template #default="{ row }">{{ row.duration_ms }}ms</template></el-table-column>
              <el-table-column label="日志 / 错误" min-width="220">
                <template #default="{ row }">
                  <div class="step-log" :style="row.error_msg ? 'color:#c0392b' : ''">{{ row.error_msg || row.log }}</div>
                </template>
              </el-table-column>
              <el-table-column label="截图" width="110">
                <template #default="{ row }">
                  <el-image v-if="row.screenshot_url" :src="row.screenshot_url" :preview-src-list="[row.screenshot_url]"
                            preview-teleported fit="cover" style="width:84px;height:56px;border:1px solid #dcdfe6;border-radius:3px" />
                </template>
              </el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { reactive, ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { isProjWriter } from '../../store'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const props = defineProps({ project: { type: Object, required: true }, focus: { type: [Number, String], default: '' } })
const canWrite = computed(() => isProjWriter(props.project))
const route = useRoute()
const router = useRouter()

const statusLabels = { pending: '待执行', queued: '排队中', running: '执行中', done: '已完成', cancelled: '已取消', error: '执行异常' }
const loading = ref(false)
const list = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive({ status: '', keyword: '' })
const drawer = reactive({ visible: false, loading: false })
const detail = ref(null)
const activeNames = ref([])
let timer = null

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function fmtDuration(ms) {
  ms = Number(ms || 0)
  if (ms < 1000) return ms + ' ms'
  const s = ms / 1000
  return s < 60 ? s.toFixed(1) + ' s' : `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒`
}
function statusType(s) { return { pending: 'info', queued: 'info', running: 'warning', done: 'success', cancelled: 'info', error: 'danger' }[s] || 'info' }
function triggerLabel(t) { return { manual: '手动执行', cron: '定时调度', debug: '用例调试' }[t] || t }
function isActive(s) { return ['pending', 'queued', 'running'].includes(s) }
function resultLabel(r) { return { passed: '通过', failed: '失败', skipped: '跳过', error: '错误' }[r] || r }
function resultType(r) { return { passed: 'success', failed: 'danger', skipped: 'info', error: 'warning' }[r] || 'info' }
const hasActive = computed(() => list.value.some((t) => isActive(t.status)))

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const data = await api.get('/tasks/', { page: page.value, page_size: pageSize.value,
      project: props.project.id, status: filters.status || undefined, keyword: filters.keyword || undefined }, { silent })
    list.value = data.results
    total.value = data.count
    if (detail.value && drawer.visible) {
      detail.value = await api.get(`/tasks/${detail.value.id}/`, null, { silent: true })
    }
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { filters.status = ''; filters.keyword = ''; search() }

async function openDetail(id) {
  drawer.visible = true
  drawer.loading = true
  try {
    detail.value = await api.get(`/tasks/${id}/`)
    activeNames.value = (detail.value.case_results || []).filter((c) => c.result !== 'passed').map((c) => c.id)
    if (!activeNames.value.length) activeNames.value = (detail.value.case_results || []).slice(0, 1).map((c) => c.id)
  } catch (e) { drawer.visible = false } finally { drawer.loading = false }
}
async function cancelTask(row) {
  try { await ElMessageBox.confirm(`确定取消任务 #${row.id}「${row.name}」吗？执行中的任务将在当前步骤结束后终止。`, '取消任务', { type: 'warning' }) } catch (e) { return }
  try {
    await api.post(`/tasks/${row.id}/cancel/`, {})
    ElMessage.success('任务已取消')
    load()
    if (detail.value && detail.value.id === row.id) detail.value = await api.get(`/tasks/${row.id}/`)
  } catch (e) { /* ignore */ }
}
async function resendEmail(row) {
  try { await ElMessageBox.confirm(`确定重发任务 #${row.id}「${row.name}」的通知邮件吗？收件人按当前计划/项目配置重新计算，HTML 报告随邮件附上。`, '重发邮件', { type: 'info' }) } catch (e) { return }
  try {
    await api.post(`/tasks/${row.id}/resend-email/`, {})
    ElMessage.success('通知邮件已发送')
    load()
    if (detail.value && detail.value.id === row.id) detail.value = await api.get(`/tasks/${row.id}/`)
  } catch (e) { /* ignore */ }
}

onMounted(async () => {
  await load()
  timer = setInterval(() => { if (hasActive.value) load(true) }, 3000)
  // 不自动打开任何详情；若地址栏残留 focus 参数则清掉
  if (route.query.focus !== undefined) {
    const q = { ...route.query }
    delete q.focus
    router.replace({ query: q })
  }
})
onBeforeUnmount(() => { if (timer) clearInterval(timer) })
</script>
