<template>
  <div>
    <div class="toolbar">
      <el-button type="primary" v-if="canWrite" @click="openCreate">新增测试计划</el-button>
    </div>
    <el-table border :data="pagedList" v-loading="loading" size="small">
      <el-table-column prop="name" label="计划名称" min-width="160" />
      <el-table-column prop="suite_name" label="测试套件" min-width="130" />
      <el-table-column prop="env_name" label="测试环境" min-width="120" />
      <el-table-column label="触发方式" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.trigger_type === 'cron' ? 'warning' : 'info'">{{ row.trigger_type === 'cron' ? '定时调度' : '手动执行' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="cron_expr" label="Cron 表达式" width="160" />
      <el-table-column prop="retry_times" label="重试次数" width="80" />
      <el-table-column label="邮件通知" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="emailOn(row) ? 'success' : 'info'">{{ emailOn(row) ? '已开启' : '已关闭' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="76">
        <template #default="{ row }"><el-tag size="small" :type="row.status === 'enabled' ? 'success' : 'info'">{{ row.status === 'enabled' ? '启用' : '停用' }}</el-tag></template>
      </el-table-column>
      <el-table-column label="最近触发" width="140"><template #default="{ row }">{{ fmt(row.last_run_at) }}</template></el-table-column>
      <el-table-column label="操作" width="210" fixed="right">
        <template #default="{ row }">
          <span class="link" v-if="canWrite" @click="runPlan(row)">立即执行</span>
          <span class="link" style="margin-left:8px" v-if="canWrite" @click="openEdit(row)">编辑</span>
          <span class="link danger" style="margin-left:8px" v-if="canWrite" @click="remove(row)">删除</span>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">暂无测试计划，需先创建套件与测试环境</div></template>
    </el-table>
    <div class="pager">
      <el-pagination background layout="total, prev, pager, next" :total="list.length" v-model:current-page="pageNo" :page-size="10" />
    </div>

    <el-dialog v-model="dlg.visible" :title="dlg.id ? '编辑测试计划' : '新增测试计划'" width="560px" destroy-on-close>
      <el-form :model="form" label-width="110px">
        <el-form-item label="计划名称" required><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="测试套件" required>
          <el-select v-model="form.suite" style="width: 100%" placeholder="选择套件">
            <el-option v-for="s in suites" :key="s.id" :label="`${s.name}（${s.case_count} 条用例）`" :value="s.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="测试环境" required>
          <el-select v-model="form.env" style="width: 100%" placeholder="选择环境">
            <el-option v-for="e in envs" :key="e.id" :label="`${e.name}（${e.base_url}）`" :value="e.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="触发方式">
          <el-radio-group v-model="form.trigger_type">
            <el-radio value="manual">手动执行</el-radio>
            <el-radio value="cron">定时调度</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.trigger_type === 'cron'" label="Cron 表达式" required>
          <el-input v-model="form.cron_expr" placeholder="分 时 日 月 周" />
        </el-form-item>
        <el-form-item label="失败重试"><el-input-number v-model="form.retry_times" :min="0" :max="5" /></el-form-item>
        <el-form-item label="邮件通知" required>
          <div style="display:flex;align-items:flex-start;width:100%">
            <el-switch v-model="form.email_enabled" style="margin-right:10px;flex:none;margin-top:5px" />
            <el-select v-if="form.email_enabled" v-model="pickedIds" multiple filterable collapse-tags collapse-tags-tooltip clearable
                       placeholder="选择接收通知的项目成员" style="flex:1;min-width:0">
              <el-option v-for="m in memberOptions" :key="m.id" :label="m.name || m.username" :value="m.id" />
            </el-select>
            <span v-else class="muted" style="flex:1;padding-top:5px">开启后选择接收通知的项目成员</span>
          </div>
        </el-form-item>
        <el-form-item label="Webhook">
          <el-input v-model="form.webhook" placeholder="接收结果推送的 URL，留空不推送" />        </el-form-item>
        <el-form-item label="启用状态"><el-switch v-model="form.enabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted, watch } from 'vue'
import { isProjWriter } from '../../store'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const props = defineProps({ project: { type: Object, required: true } })
const canWrite = computed(() => isProjWriter(props.project))
const router = useRouter()
const loading = ref(false)
const list = ref([])
const pageNo = ref(1)
const pagedList = computed(() => { const m = Math.max(1, Math.ceil(list.value.length / 10)); const p = Math.min(pageNo.value, m); return list.value.slice((p - 1) * 10, p * 10) })
const suites = ref([])
const envs = ref([])
const members = ref([])
const pickedIds = ref([])
const memberOptions = computed(() => members.value.filter((m) => m.email))
const dlg = reactive({ visible: false, id: null, saving: false })
const form = reactive({ name: '', suite: null, env: null, trigger_type: 'manual', cron_expr: '', retry_times: 0, email_enabled: true, webhook: '', enabled: true })

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function emailOn(row) {
  const em = (row.notify_config || {}).email
  return !!(em && em.enabled !== false && ((Array.isArray(em.to) && em.to.length) || (!Array.isArray(em.to) && em.to)))
}

async function load() {
  loading.value = true
  try {
    const data = await api.get('/plans/', { project: props.project.id, page_size: 200 })
    list.value = data.results
  } finally { loading.value = false }
}
async function loadOptions() {
  const [s, e, ms] = await Promise.all([
    api.get('/suites/', { project: props.project.id, page_size: 200 }),
    api.get(`/projects/${props.project.id}/environments/`),
    api.get(`/projects/${props.project.id}/members/`).catch(() => []),
  ])
  suites.value = s.results
  envs.value = e
  members.value = ms
}

// ---- 收件人 = 选中的项目成员（无手动输入） ----
function pickedEmails() {
  return members.value.filter((m) => pickedIds.value.includes(m.id) && m.email).map((m) => m.email)
}
function openCreate() {
  dlg.id = null
  const defEnv = envs.value.find((e) => e.is_default) || envs.value[0]
  Object.assign(form, { name: '', suite: null, env: defEnv ? defEnv.id : null, trigger_type: 'manual', cron_expr: '', retry_times: 0, email_enabled: true, webhook: '', enabled: true })
  pickedIds.value = []
  dlg.visible = true
}
function openEdit(row) {
  dlg.id = row.id
  const nc = row.notify_config || {}
  const emailTo = nc.email && nc.email.to ? (Array.isArray(nc.email.to) ? nc.email.to.join(',') : nc.email.to) : ''
  const emailEnabled = nc.email ? nc.email.enabled !== false : true
  const webhook = nc.webhook && nc.webhook.url ? nc.webhook.url : ''
  Object.assign(form, { name: row.name, suite: row.suite, env: row.env, trigger_type: row.trigger_type,
    cron_expr: row.cron_expr, retry_times: row.retry_times, email_enabled: emailEnabled, webhook, enabled: row.status === 'enabled' })
  // 回显：历史收件邮箱中匹配到项目成员的自动勾选（不匹配的手动邮箱不再保留）
  const set = new Set(emailTo.split(/[,，;；]/).map((s) => s.trim()).filter(Boolean))
  pickedIds.value = members.value.filter((m) => m.email && set.has(m.email)).map((m) => m.id)
  dlg.visible = true
}
async function save() {
  if (!form.name.trim() || !form.suite || !form.env) { ElMessage.warning('请填写计划名称并选择套件与环境'); return }
  const emails = form.email_enabled ? pickedEmails() : []
  if (form.email_enabled && !emails.length) { ElMessage.warning('已开启邮件通知，请选择至少一个接收成员'); return }
  const notify = {}
  if (emails.length) notify.email = { to: emails, enabled: form.email_enabled }
  if (form.webhook.trim()) notify.webhook = { url: form.webhook.trim() }
  const payload = { project: props.project.id, name: form.name, suite: form.suite, env: form.env,
    trigger_type: form.trigger_type, cron_expr: form.trigger_type === 'cron' ? form.cron_expr : '',
    retry_times: form.retry_times, notify_config: notify, status: form.enabled ? 'enabled' : 'disabled' }
  dlg.saving = true
  try {
    if (dlg.id) await api.put(`/plans/${dlg.id}/`, payload)
    else await api.post('/plans/', payload)
    ElMessage.success('保存成功')
    dlg.visible = false
    load()
  } catch (e) { /* ignore */ } finally { dlg.saving = false }
}
async function runPlan(row) {
  try { await ElMessageBox.confirm(`立即执行计划「${row.name}」？将生成一个测试任务并进入执行队列。`, '立即执行', { type: 'info' }) } catch (e) { return }
  try {
    const data = await api.post(`/plans/${row.id}/run/`, {})
    ElMessage.success(`已提交任务 #${data.task_id}`)
    router.push({ path: `/projects/${props.project.id}`, query: { tab: 'tasks', focus: data.task_id } })
  } catch (e) { /* ignore */ }
}
async function remove(row) {
  try { await ElMessageBox.confirm(`确定删除测试计划「${row.name}」吗？`, '删除计划', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/plans/${row.id}/`)
    ElMessage.success('已删除')
    load()
  } catch (e) { /* ignore */ }
}
onMounted(() => { load(); loadOptions() })
watch(() => props.project.id, () => { load(); loadOptions() })
</script>
