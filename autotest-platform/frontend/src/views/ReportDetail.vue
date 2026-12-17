<template>
  <div class="page" v-loading="loading">
    <div class="report-hero">
      <div class="rh-left">
        <el-button class="back-btn" circle plain @click="$router.back()"><el-icon><ArrowLeft /></el-icon></el-button>
        <div>
          <div class="rh-title">
            <span class="name">测试报告 {{ report.report_no }}</span>
            <el-tag v-if="report.archived" size="small" type="info">已归档</el-tag>
          </div>
          <div class="rh-sub" v-if="detail">{{ detail.project_name }} · {{ detail.task_name }}</div>
        </div>
      </div>
      <div class="rh-actions">
        <el-button v-perm="'report:export'" @click="exportReport('html')"><el-icon><Document /></el-icon>导出 HTML</el-button>
        <el-button v-perm="'report:export'" type="primary" :loading="wordLoading" @click="exportReport('docx')"><el-icon><Download /></el-icon>导出 Word</el-button>
        <el-button v-perm="'report:share'" @click="openShare"><el-icon><Share /></el-icon>分享</el-button>
        <el-button v-perm="'report:archive'" @click="toggleArchive">{{ report.archived ? '取消归档' : '归档' }}</el-button>
      </div>
    </div>

    <template v-if="detail">
      <div class="cards-row" style="margin-bottom:14px">
        <div class="stat-card">
          <span class="stat-icon"><el-icon><Tickets /></el-icon></span>
          <div><div class="num">{{ c.total || 0 }}</div><div class="label">用例总数</div></div>
        </div>
        <div class="stat-card">
          <span class="stat-icon green"><el-icon><CircleCheck /></el-icon></span>
          <div><div class="num green">{{ c.passed || 0 }}</div><div class="label">通过</div></div>
        </div>
        <div class="stat-card">
          <span class="stat-icon red"><el-icon><CircleClose /></el-icon></span>
          <div><div class="num red">{{ c.failed || 0 }}</div><div class="label">失败</div></div>
        </div>
        <div class="stat-card">
          <span class="stat-icon cyan"><el-icon><Remove /></el-icon></span>
          <div><div class="num">{{ c.skipped || 0 }}</div><div class="label">跳过</div></div>
        </div>
        <div class="stat-card">
          <span class="stat-icon orange"><el-icon><Warning /></el-icon></span>
          <div><div class="num orange">{{ c.error || 0 }}</div><div class="label">错误</div></div>
        </div>
        <div class="stat-card">
          <span class="stat-icon"><el-icon><TrendCharts /></el-icon></span>
          <div><div class="num primary">{{ c.pass_rate || 0 }}%</div><div class="label">通过率</div></div>
        </div>
      </div>

      <div class="page-card" style="margin-bottom:14px">
        <div class="section-title" style="margin-top:0">一、执行信息</div>
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="报告编号">{{ detail.report_no }}</el-descriptions-item>
          <el-descriptions-item label="项目">{{ detail.project_name }}</el-descriptions-item>
          <el-descriptions-item label="任务">
            <span class="link" @click="$router.push({ path: `/projects/${detail.project}`, query: { tab: 'tasks', focus: detail.task } })">{{ detail.task_name }}（#{{ detail.task }}）</span>
          </el-descriptions-item>
          <el-descriptions-item label="测试环境">{{ s.env?.name }}　{{ s.env?.base_url }}</el-descriptions-item>
          <el-descriptions-item label="浏览器">{{ s.env?.browser }}</el-descriptions-item>
          <el-descriptions-item label="触发方式">{{ s.task?.trigger_label }}</el-descriptions-item>
          <el-descriptions-item label="执行节点">{{ s.task?.worker_id || '-' }}</el-descriptions-item>
          <el-descriptions-item label="执行人">{{ s.task?.created_by || '-' }}</el-descriptions-item>
          <el-descriptions-item label="耗时">{{ fmtDuration(s.task?.duration_ms) }}</el-descriptions-item>
          <el-descriptions-item label="开始时间">{{ s.task?.started_at }}</el-descriptions-item>
          <el-descriptions-item label="结束时间">{{ s.task?.finished_at }}</el-descriptions-item>
          <el-descriptions-item label="生成时间">{{ fmt(detail.created_at) }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <div class="page-card" style="margin-bottom:14px">
        <div class="section-title" style="margin-top:0">二、用例执行结果</div>
        <el-table border :data="s.cases || []" size="small">
          <el-table-column type="index" label="#" width="50" />
          <el-table-column prop="case_code" label="用例编号" width="130" />
          <el-table-column prop="case_name" label="用例名称" min-width="200" />
          <el-table-column label="结果" width="84">
            <template #default="{ row }"><el-tag :type="resultType(row.result)" size="small">{{ resultLabel(row.result) }}</el-tag></template>
          </el-table-column>
          <el-table-column label="耗时" width="84"><template #default="{ row }">{{ fmtDuration(row.duration_ms) }}</template></el-table-column>
          <el-table-column prop="retry_no" label="重试" width="60" />
          <el-table-column prop="error_msg" label="说明" min-width="240" show-overflow-tooltip />
        </el-table>
      </div>

      <div class="page-card" style="margin-bottom:14px">
        <div class="section-title" style="margin-top:0">三、用例步骤明细（含截图）</div>
        <div v-if="!stepCases.length" class="empty-tip">本次执行的步骤无明细</div>
        <div v-for="cs in stepCases" :key="cs.case_id" class="case-steps">
          <div class="case-steps-title">
            <el-tag :type="resultType(cs.result)" size="small">{{ cs.case_code }}</el-tag>
            <b style="margin-left:8px">{{ cs.case_name }}</b>
            <span class="muted" style="margin-left:10px">共 {{ (cs.steps || []).length }} 步 · 耗时 {{ fmtDuration(cs.duration_ms) }}</span>
          </div>
          <el-table border :data="cs.steps || []" size="small" style="margin:8px 0">
            <el-table-column label="步骤" width="70">
              <template #default="{ row }">第 {{ row.seq }} 步</template>
            </el-table-column>
            <el-table-column label="操作/描述" min-width="170">
              <template #default="{ row }">{{ row.description || row.operation || '-' }}</template>
            </el-table-column>
            <el-table-column label="结果" width="76">
              <template #default="{ row }"><el-tag :type="resultType(row.result)" size="small">{{ resultLabel(row.result) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="耗时" width="84">
              <template #default="{ row }">{{ fmtDuration(row.duration_ms) }}</template>
            </el-table-column>
            <el-table-column prop="log" label="执行日志" min-width="240" show-overflow-tooltip />
            <el-table-column label="截图" width="110">
              <template #default="{ row }">
                <el-image v-if="row.screenshot" :src="'/media/' + row.screenshot"
                          :preview-src-list="shotList(cs)" :initial-index="shotList(cs).indexOf('/media/' + row.screenshot)"
                          preview-teleported fit="cover" style="width:84px;height:56px;border:1px solid #dcdfe6;border-radius:3px" />
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>

      <div class="page-card">
        <div class="section-title" style="margin-top:0">四、失败用例详情</div>
        <div v-if="!(s.failed_cases || []).length" class="empty-tip">本次执行无失败用例</div>
        <div v-for="fc in s.failed_cases || []" :key="fc.case_code" class="fail-box">
          <div class="fail-title">
            <el-tag type="danger" size="small">{{ fc.case_code }}</el-tag>
            <b style="margin-left:8px">{{ fc.case_name }}</b>
            <span class="muted" style="margin-left:10px">耗时 {{ fmtDuration(fc.duration_ms) }} · 重试 {{ fc.retry_no }} 次</span>
          </div>
          <div class="fail-msg">{{ fc.error_msg }}</div>
          <template v-if="fc.failed_step">
            <el-descriptions :column="3" border size="small" style="margin:8px 0">
              <el-descriptions-item label="失败步骤">第 {{ fc.failed_step.seq }} 步</el-descriptions-item>
              <el-descriptions-item label="操作">{{ fc.failed_step.operation }}</el-descriptions-item>
              <el-descriptions-item label="步骤描述">{{ fc.failed_step.description || '-' }}</el-descriptions-item>
            </el-descriptions>
            <div class="step-log" style="color:#c0392b;margin-bottom:8px">{{ fc.failed_step.error_msg }}</div>
          </template>
        </div>
      </div>
    </template>

    <el-dialog v-model="share.visible" title="分享报告" width="520px">
      <el-form label-width="90px">
        <el-form-item label="有效期">
          <el-input-number v-model="share.days" :min="1" :max="30" /> 天
        </el-form-item>
      </el-form>
      <div v-if="share.url">
        <el-alert type="success" :closable="false" title="分享链接已生成，任何人可在有效期内免登录查看该报告" />
        <div class="share-row">
          <el-input v-model="share.url" readonly />
          <el-button type="primary" @click="copyShare">复制</el-button>
        </div>
        <div class="muted" style="margin-top:6px">过期时间：{{ fmt(share.expiresAt) }}</div>
      </div>
      <template #footer>
        <el-button @click="share.visible = false">关闭</el-button>
        <el-button type="primary" :loading="share.loading" @click="createShare">生成分享链接</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const route = useRoute()
const loading = ref(false)
const wordLoading = ref(false)
const report = ref({})
const detail = ref(null)
const share = reactive({ visible: false, days: 7, loading: false, url: '', expiresAt: '' })

const s = computed(() => (detail.value && detail.value.summary) || {})
const c = computed(() => s.value.counts || {})
const stepCases = computed(() => (s.value.cases || []).filter(cs => (cs.steps || []).length))
function shotSteps(cs) { return (cs.steps || []).filter(st => st.screenshot) }
function shotList(cs) { return shotSteps(cs).map(st => '/media/' + st.screenshot) }

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 19) : '' }
function fmtDuration(ms) {
  ms = Number(ms || 0)
  if (ms < 1000) return ms + ' ms'
  const sec = ms / 1000
  return sec < 60 ? sec.toFixed(1) + ' s' : `${Math.floor(sec / 60)} 分 ${Math.round(sec % 60)} 秒`
}
function resultLabel(r) { return { passed: '通过', failed: '失败', skipped: '跳过', error: '错误' }[r] || r }
function resultType(r) { return { passed: 'success', failed: 'danger', skipped: 'info', error: 'warning' }[r] || 'info' }

async function load() {
  loading.value = true
  try {
    detail.value = await api.get(`/reports/${route.params.id}/`)
    report.value = detail.value
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
async function exportReport(fmt) {
  if (fmt === 'docx') wordLoading.value = true
  try {
    await api.download(`/reports/${route.params.id}/export/`, { fmt }, `测试报告_${report.value.report_no}.${fmt}`)
    ElMessage.success(fmt === 'docx' ? 'Word 已开始下载' : 'HTML 已开始下载')
  } catch (e) { /* ignore */ } finally { wordLoading.value = false }
}
async function toggleArchive() {
  try {
    await api.post(`/reports/${route.params.id}/archive/`, { archived: !report.value.archived })
    ElMessage.success(report.value.archived ? '已取消归档' : '已归档')
    await load()
  } catch (e) { /* ignore */ }
}
function openShare() { share.url = detail.value?.share_url || ''; share.days = 7; share.expiresAt = detail.value?.share_expires_at || ''; share.visible = true }
async function createShare() {
  share.loading = true
  try {
    const data = await api.post(`/reports/${route.params.id}/share/`, { days: share.days })
    share.url = data.share_url
    share.expiresAt = data.share_expires_at
    ElMessage.success('分享链接已生成')
  } catch (e) { /* ignore */ } finally { share.loading = false }
}
async function copyShare() {
  try { await navigator.clipboard.writeText(share.url); ElMessage.success('链接已复制') } catch (e) { ElMessage.warning('复制失败，请手动复制') }
}

onMounted(load)
watch(() => route.params.id, load)
</script>

<style scoped>
.report-hero {
  position: relative; overflow: hidden; display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 16px 22px; margin-bottom: 14px; border-radius: 14px;
  background:
    radial-gradient(380px 200px at 100% 0%, rgba(191, 212, 255, .55) 0%, transparent 70%),
    linear-gradient(100deg, #ffffff 0%, #f7faff 55%, #eef4ff 100%);
  border: 1px solid var(--line); box-shadow: var(--shadow-sm);
}
.report-hero::before {
  content: ''; position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
  background: linear-gradient(180deg, #60a5fa, #2563eb);
}
.rh-left { display: flex; align-items: center; gap: 14px; min-width: 0; }
.rh-title { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.rh-title .name { font-size: 20px; font-weight: 700; color: var(--ink-900); letter-spacing: .3px; }
.rh-sub { margin-top: 5px; font-size: 12.5px; color: var(--ink-400); }
.rh-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.rh-actions .el-button { margin-left: 0; }
.fail-box { border: 1px solid #fbd5d5; background: #fffafa; border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }
.case-steps { border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; margin-bottom: 12px; }
.case-steps-title { display: flex; align-items: center; }
.fail-title { display: flex; align-items: center; }
.fail-msg { color: #dc2626; margin: 8px 0 4px; font-weight: 600; }
.share-row { display: flex; gap: 8px; margin-top: 10px; }
</style>
