<template>
  <div>
    <div class="toolbar">
      <el-input v-model="filters.keyword" placeholder="用例编号 / 名称 / 模块" clearable style="width: 200px" @keyup.enter="search" />
      <el-select v-model="filters.priority" placeholder="优先级" clearable style="width: 100px" @change="search">
        <el-option v-for="p in ['P0','P1','P2','P3']" :key="p" :label="p" :value="p" />
      </el-select>
      <el-select v-model="filters.status" placeholder="状态" clearable style="width: 100px" @change="search">
        <el-option label="启用" value="enabled" /><el-option label="停用" value="disabled" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
      <el-switch v-model="treeMode" active-text="按页面分组" style="margin-left:8px" @change="search" />
      <span class="spacer"></span>
      <el-button v-perm="'case:import'" @click="exportCases('json')">导出 JSON{{ selRows.length ? `（已选 ${selRows.length}）` : '' }}</el-button>
      <el-button v-perm="'case:import'" @click="exportCases('xlsx')">导出 XLSX{{ selRows.length ? `（已选 ${selRows.length}）` : '' }}</el-button>
      <el-button v-perm="'case:import'" @click="openImport">导入用例</el-button>
      <el-button type="primary" v-perm="'case:edit'" @click="openCreate">新增用例</el-button>
      <el-button v-perm="'case:edit'" type="danger" plain :disabled="!selRows.length" @click="removeSelected">
        删除选中{{ selRows.length ? `（${selRows.length}）` : '' }}</el-button>
    </div>

    <el-table border :data="displayList" v-loading="loading" size="small" row-key="rowKey"
              :default-expand-all="treeMode" :tree-props="{ children: 'children' }" @selection-change="onSelChange">
      <el-table-column type="selection" width="42" :selectable="r => !r.isPage" />
      <el-table-column label="用例编号 / 页面" width="200">
        <template #default="{ row }">
          <span v-if="row.isPage" style="font-weight:600;color:#1f2d3d">🗂 {{ row.pageName }}</span>
          <template v-else>{{ row.code }}</template>
        </template>
      </el-table-column>
      <el-table-column label="用例名称" min-width="200">
        <template #default="{ row }">
          <span v-if="row.isPage" class="muted">-</span>
          <span v-else class="link" @click="openEdit(row)">{{ row.name }}</span>
        </template>
      </el-table-column>
      <el-table-column label="模块" width="100">
        <template #default="{ row }">{{ row.isPage ? '-' : row.module }}</template>
      </el-table-column>
      <el-table-column label="优先级" width="80">
        <template #default="{ row }">
          <el-tag v-if="!row.isPage" size="small" :type="priorityType(row.priority)">{{ row.priority }}</el-tag>
          <span v-else class="muted">-</span>
        </template>
      </el-table-column>
      <el-table-column prop="step_count" label="步骤数" width="70">
        <template #default="{ row }">{{ row.isPage ? '-' : row.step_count }}</template>
      </el-table-column>
      <el-table-column label="状态" width="76">
        <template #default="{ row }">
          <template v-if="row.isPage"><span class="muted">-</span></template>
          <el-tag v-else size="small" :type="row.status === 'enabled' ? 'success' : 'info'">{{ row.status === 'enabled' ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="创建人" width="90">
        <template #default="{ row }">{{ row.isPage ? '-' : row.created_by_name }}</template>
      </el-table-column>
      <el-table-column label="更新时间" width="140">
        <template #default="{ row }">{{ row.isPage ? '-' : fmt(row.updated_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="200" fixed="right">
        <template #default="{ row }">
          <template v-if="!row.isPage">
            <span class="link" v-perm="'case:edit'" @click="openEdit(row)">编辑</span>
            <span class="link" style="margin-left:8px" v-perm="'case:run'" @click="openDebug(row)">调试运行</span>
            <span class="link danger" style="margin-left:8px" v-perm="'case:edit'" @click="removeCase(row)">删除</span>
          </template>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">暂无用例</div></template>
    </el-table>
    <div v-if="!treeMode" class="pager">
      <el-pagination background layout="total, sizes, prev, pager, next" :total="total" v-model:current-page="page"
                     v-model:page-size="pageSize" :page-sizes="[10, 20, 50]" @current-change="load" @size-change="search" />
    </div>
    <div v-else class="pager">
      <span class="muted">共 {{ total }} 条用例，按页面分组展示</span>
    </div>

    <!-- 用例编辑 -->
    <el-dialog v-model="dlg.visible" :title="dlg.id ? `编辑用例：${form.code}` : '新增用例'" width="720px" top="5vh" destroy-on-close>
      <div class="section-title" style="margin-top:0">基本信息</div>
      <el-form :model="form" label-width="80px" size="small">
        <div class="form-grid">
          <el-form-item label="用例编号" required><el-input v-model="form.code" placeholder="如 CASE-001" /></el-form-item>
          <el-form-item label="用例名称" required><el-input v-model="form.name" placeholder="简洁描述验证目标" /></el-form-item>
          <el-form-item label="所属模块"><el-input v-model="form.module" placeholder="如 登录 / 订单" /></el-form-item>
          <el-form-item label="优先级">
            <el-select v-model="form.priority" style="width: 100%"><el-option v-for="p in ['P0','P1','P2','P3']" :key="p" :label="p" :value="p" /></el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="form.status" style="width: 100%"><el-option label="启用" value="enabled" /><el-option label="停用" value="disabled" /></el-select>
          </el-form-item>
          <el-form-item label="标签"><el-input v-model="form.tags" placeholder="以逗号分隔" /></el-form-item>
        </div>
        <el-form-item label="前置条件"><el-input v-model="form.preconditions" type="textarea" :rows="1" placeholder="执行本用例前需满足的条件，如：已注册测试账号" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="1" /></el-form-item>
      </el-form>

      <div class="steps-head">
        <span class="section-title" style="margin:0">用例步骤</span>
        <span class="muted">步骤按顺序执行，某步失败后用例终止并截图，继续执行下一条用例</span>
        <span class="spacer"></span>
        <el-button size="small" type="primary" plain @click="addStep"><el-icon style="margin-right:4px"><Plus /></el-icon>添加步骤</el-button>
      </div>
      <div class="steps-wrap">
        <div v-for="(st, idx) in form.steps" :key="idx" class="case-step">
          <span class="step-badge">{{ idx + 1 }}</span>
          <div class="step-fields">
            <el-select v-model="st.operation" size="small" style="width: 130px" @change="onOpChange(st)">
              <el-option-group v-for="g in opGroups" :key="g.label" :label="g.label">
                <el-option v-for="o in g.options" :key="o.value" :label="o.label" :value="o.value" />
              </el-option-group>
            </el-select>
            <el-select v-if="showPage(st)" v-model="st.page" size="small" placeholder="页面对象" style="width: 160px" @change="st.element = null; st.action = null">
              <el-option v-for="p in pages" :key="p.id" :label="p.name" :value="p.id" />
            </el-select>
            <el-select v-if="showElement(st)" v-model="st.element" size="small" placeholder="页面元素" filterable style="width: 150px">
              <el-option v-for="e in elementOptions(st)" :key="e.id" :label="e.name" :value="e.id" />
            </el-select>
            <el-select v-if="st.operation === 'execute_action'" v-model="st.action" size="small" placeholder="页面动作" filterable style="width: 150px">
              <el-option v-for="a in actionOptions(st)" :key="a.id" :label="a.name" :value="a.id" />
            </el-select>
            <el-input v-if="st.operation === 'input' || st.operation === 'select'" v-model="st.value" size="small" placeholder="输入/选择的值" style="width: 150px" />
            <el-input v-if="st.operation === 'inject_cookies'" v-model="st.cookies" size="small" placeholder="Cookie：名=值，多个用分号分隔，如 token=abc; uid=1" style="width: 320px" />
            <el-select v-if="st.operation === 'press_key'" v-model="st.key" size="small" style="width: 130px">
              <el-option v-for="k in keyOptions" :key="k" :label="k" :value="k" />
            </el-select>
            <el-input-number v-if="st.operation === 'wait'" v-model="st.seconds" size="small" :min="0.1" :max="60" :step="0.5" style="width: 110px" />
            <template v-if="st.operation === 'assert'">
              <el-select v-model="st.assertType" size="small" style="width: 135px">
                <el-option v-for="a in assertTypes" :key="a.value" :label="a.label" :value="a.value" />
              </el-select>
              <el-input v-if="assertNeedsValue(st.assertType)" v-model="st.assertValue" size="small" placeholder="预期值" style="width: 150px" />
            </template>
            <el-input v-model="st.description" size="small" class="step-desc" placeholder="步骤描述（可选）" />
          </div>
          <div class="step-tools">
            <el-tooltip content="上移" placement="top"><el-button size="small" text :disabled="idx === 0" @click="moveStep(idx, -1)"><el-icon><ArrowUp /></el-icon></el-button></el-tooltip>
            <el-tooltip content="下移" placement="top"><el-button size="small" text :disabled="idx === form.steps.length - 1" @click="moveStep(idx, 1)"><el-icon><ArrowDown /></el-icon></el-button></el-tooltip>
            <el-tooltip content="复制本步" placement="top"><el-button size="small" text @click="copyStep(idx)"><el-icon><CopyDocument /></el-icon></el-button></el-tooltip>
            <el-tooltip content="删除" placement="top"><el-button size="small" text type="danger" @click="form.steps.splice(idx, 1)"><el-icon><Delete /></el-icon></el-button></el-tooltip>
          </div>
        </div>
        <div v-if="!form.steps.length" class="empty-tip">暂无步骤，点击右上角「添加步骤」开始编排</div>
      </div>
      <template #footer>
        <span class="muted" style="float:left;line-height:32px">共 {{ form.steps.length }} 步</span>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="saveCase">保存用例</el-button>
      </template>
    </el-dialog>

    <!-- 调试运行 -->
    <el-dialog v-model="dbg.visible" title="调试运行用例" width="440px">
      <p style="margin-top:0">选择测试环境后提交调试任务，由执行节点在后台真实执行，提交后自动跳转到本项目「任务」页签查看每一步结果与截图。</p>
      <el-select v-model="dbg.envId" placeholder="选择测试环境" style="width: 100%">
        <el-option v-for="e in envs" :key="e.id" :label="`${e.name}（${e.base_url}）`" :value="e.id" />
      </el-select>
      <template #footer>
        <el-button @click="dbg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dbg.loading" @click="runDebug">提交调试任务</el-button>
      </template>
    </el-dialog>

    <!-- 导入 -->
    <el-dialog v-model="imp.visible" title="导入用例" width="520px">
      <p class="muted" style="margin-top:0">支持平台导出的 JSON 或 XLSX 文件（“用例”+“步骤”两个工作表）。用例编号重复或引用的页面/元素/动作不存在时整份文件不予导入。</p>
      <el-upload ref="uploadRef" drag :limit="1" :auto-upload="false" accept=".json,.xlsx" :on-change="(f) => (imp.file = f.raw)" :on-remove="() => (imp.file = null)">
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">将文件拖到此处，或<em>点击选择文件</em></div>
      </el-upload>
      <template #footer>
        <el-button @click="imp.visible = false">关闭</el-button>
        <el-button type="primary" :loading="imp.loading" @click="submitImport">开始导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { reactive, ref, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const props = defineProps({ project: { type: Object, required: true } })
const router = useRouter()

const opOptions = [
  { value: 'open_page', label: '打开页面' }, { value: 'inject_cookies', label: '注入Cookie' }, { value: 'click', label: '点击' }, { value: 'input', label: '输入' },
  { value: 'clear', label: '清空' }, { value: 'select', label: '下拉选择' }, { value: 'hover', label: '鼠标悬停' },
  { value: 'press_key', label: '按键' }, { value: 'wait', label: '等待' }, { value: 'refresh', label: '刷新页面' },
  { value: 'back', label: '后退' }, { value: 'execute_action', label: '调用页面动作' }, { value: 'assert', label: '断言' },
]
const opGroups = [
  { label: '页面与登录态', options: ['open_page', 'inject_cookies', 'execute_action'].map((v) => opOptions.find((o) => o.value === v)) },
  { label: '元素操作', options: ['click', 'input', 'clear', 'select', 'hover', 'press_key'].map((v) => opOptions.find((o) => o.value === v)) },
  { label: '流程控制', options: ['wait', 'refresh', 'back'].map((v) => opOptions.find((o) => o.value === v)) },
  { label: '校验', options: ['assert'].map((v) => opOptions.find((o) => o.value === v)) },
]
const assertTypes = [
  { value: 'element_visible', label: '元素可见' }, { value: 'element_exists', label: '元素存在' },
  { value: 'text_equals', label: '文本等于' }, { value: 'text_contains', label: '文本包含' },
  { value: 'value_equals', label: '输入值等于' }, { value: 'url_contains', label: 'URL 包含' }, { value: 'title_contains', label: '标题包含' },
]
const keyOptions = ['ENTER', 'TAB', 'ESCAPE', 'SPACE', 'BACK_SPACE', 'ARROW_DOWN', 'ARROW_UP']
const elementOps = ['click', 'input', 'clear', 'select', 'hover', 'press_key']
const pureElementAssert = ['element_visible', 'element_exists', 'text_equals', 'text_contains', 'value_equals']

const loading = ref(false)
const list = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const treeMode = ref(true)
const filters = reactive({ keyword: '', priority: '', status: '' })
const pages = ref([])
const pomMap = reactive({})
const envs = ref([])
const dlg = reactive({ visible: false, id: null, saving: false })
const form = reactive({ code: '', name: '', module: '', priority: 'P1', status: 'enabled', tags: '', preconditions: '', description: '', steps: [] })
const dbg = reactive({ visible: false, caseId: null, envId: null, loading: false })
const imp = reactive({ visible: false, file: null, loading: false })
const uploadRef = ref(null)
const selRows = ref([])

function onSelChange(rows) { selRows.value = rows.filter(r => !r.isPage) }

// 树形模式：按用例归属页面（步骤中第一个页面对象，通常为「打开页面」步）分组
const displayList = computed(() => {
  if (!treeMode.value) return list.value
  const groups = {}
  const order = []
  for (const r of list.value) {
    const key = r.page_name || '未指定页面'
    if (!groups[key]) {
      groups[key] = { rowKey: `page-${r.page_id || 'none'}-${key}`, isPage: true, pageName: key, count: 0, children: [] }
      order.push(groups[key])
    }
    groups[key].count++
    groups[key].children.push({ ...r, rowKey: `case-${r.id}` })
  }
  return order
})

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function priorityType(p) { return { P0: 'danger', P1: 'warning', P2: '', P3: 'info' }[p] || '' }

function showPage(st) {
  if (st.operation === 'open_page' || st.operation === 'execute_action') return true
  if (elementOps.includes(st.operation)) return true
  if (st.operation === 'assert') return pureElementAssert.includes(st.assertType)
  return false
}
function showElement(st) {
  if (elementOps.includes(st.operation)) return true
  if (st.operation === 'assert') return pureElementAssert.includes(st.assertType)
  return false
}
function assertNeedsValue(t) { return ['text_equals', 'text_contains', 'value_equals', 'url_contains', 'title_contains'].includes(t) }
function elementOptions(st) { return st.page && pomMap[st.page] ? pomMap[st.page].elements : [] }
function actionOptions(st) { return st.page && pomMap[st.page] ? pomMap[st.page].actions : [] }

function newStep(op = 'click') {
  return { operation: op, page: null, element: null, action: null, value: '', key: 'ENTER', seconds: 1, cookies: '',
    assertType: 'text_contains', assertValue: '', description: '' }
}
function addStep() { form.steps.push(newStep('click')) }
function moveStep(idx, delta) {
  const j = idx + delta
  if (j < 0 || j >= form.steps.length) return
  const [item] = form.steps.splice(idx, 1)
  form.steps.splice(j, 0, item)
}
function copyStep(idx) { form.steps.splice(idx + 1, 0, JSON.parse(JSON.stringify(form.steps[idx]))) }
function onOpChange(st) {
  if (st.operation === 'assert' && !st.assertType) st.assertType = 'text_contains'
  if (st.operation === 'open_page') { st.element = null; st.action = null }
  if (st.operation === 'execute_action') st.element = null
}

async function loadPom() {
  const data = await api.get('/pages/', { project: props.project.id, page_size: 200 })
  pages.value = data.results
  await Promise.all(pages.value.map(async (p) => {
    const [els, acts] = await Promise.all([
      api.get(`/pages/${p.id}/elements/`), api.get(`/pages/${p.id}/page-actions/`),
    ])
    pomMap[p.id] = { elements: els, actions: acts }
  }))
}
async function loadEnvs() {
  envs.value = await api.get(`/projects/${props.project.id}/environments/`, null, { silent: true })
}
async function load() {
  loading.value = true
  try {
    const params = { project: props.project.id, ...filters }
    if (treeMode.value) {
      params.page = 1
      params.page_size = 1000  // 树形模式拉全量后前端按页面分组
    } else {
      params.page = page.value
      params.page_size = pageSize.value
    }
    const data = await api.get('/cases/', params)
    list.value = data.results
    total.value = data.count
  } finally { loading.value = false }
}
function search() { page.value = 1; load() }

function stepToForm(s) {
  const row = newStep(s.operation)
  row.page = s.page || null
  row.element = s.element || null
  row.action = s.action || null
  row.description = s.description || ''
  if (s.params && 'value' in s.params) row.value = s.params.value
  if (s.params && s.params.key) row.key = s.params.key
  if (s.params && s.params.seconds) row.seconds = s.params.seconds
  if (s.params && Array.isArray(s.params.cookies)) row.cookies = s.params.cookies.map((c) => `${c.name}=${c.value}`).join('; ')
  if (s.assertion && Object.keys(s.assertion).length) {
    row.assertType = s.assertion.type || 'text_contains'
    row.assertValue = s.assertion.value || ''
  }
  return row
}
function stepToPayload(st) {
  const item = { operation: st.operation, description: st.description || '', params: {}, assertion: {} }
  if (showPage(st) || st.operation === 'refresh' || st.operation === 'back' || st.operation === 'wait') {
    item.page = st.page || null
  } else { item.page = null }
  item.element = showElement(st) ? (st.element || null) : null
  item.action = st.operation === 'execute_action' ? (st.action || null) : null
  if (st.operation === 'input' || st.operation === 'select') item.params = { value: st.value }
  if (st.operation === 'inject_cookies') item.params = { cookies: (st.cookies || '').trim() }
  if (st.operation === 'press_key') item.params = { key: st.key }
  if (st.operation === 'wait') item.params = { seconds: Number(st.seconds) || 1 }
  if (st.operation === 'assert') {
    item.assertion = { type: st.assertType }
    if (assertNeedsValue(st.assertType)) item.assertion.value = st.assertValue
  }
  return item
}

function openCreate() {
  dlg.id = null
  Object.assign(form, { code: '', name: '', module: '', priority: 'P1', status: 'enabled', tags: '', preconditions: '', description: '', steps: [] })
  form.steps = [newStep('open_page')]
  dlg.visible = true
}
async function openEdit(row) {
  try {
    const data = await api.get(`/cases/${row.id}/`)
    dlg.id = data.id
    Object.assign(form, { code: data.code, name: data.name, module: data.module, priority: data.priority,
      status: data.status, tags: data.tags, preconditions: data.preconditions, description: data.description })
    form.steps = (data.steps || []).map(stepToForm)
    if (!form.steps.length) form.steps = [newStep('click')]
    dlg.visible = true
  } catch (e) { /* ignore */ }
}
async function saveCase() {
  if (!form.code.trim() || !form.name.trim()) { ElMessage.warning('用例编号和名称不能为空'); return }
  const payload = {
    project: props.project.id, code: form.code, name: form.name, module: form.module, priority: form.priority,
    status: form.status, tags: form.tags, preconditions: form.preconditions, description: form.description,
    steps: form.steps.map(stepToPayload),
  }
  dlg.saving = true
  try {
    if (dlg.id) await api.put(`/cases/${dlg.id}/`, payload)
    else await api.post('/cases/', payload)
    ElMessage.success('保存成功')
    dlg.visible = false
    load()
  } catch (e) { /* ignore */ } finally { dlg.saving = false }
}
async function removeCase(row) {
  try { await ElMessageBox.confirm(`确定删除用例「${row.code} ${row.name}」吗？`, '删除用例', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/cases/${row.id}/`)
    ElMessage.success('已删除')
    load()
  } catch (e) { /* ignore */ }
}

async function openDebug(row) {
  dbg.caseId = row.id
  if (!envs.value.length) await loadEnvs()
  const def = envs.value.find((e) => e.is_default) || envs.value[0]
  dbg.envId = def ? def.id : null
  dbg.visible = true
}
async function runDebug() {
  if (!dbg.envId) { ElMessage.warning('请选择测试环境'); return }
  dbg.loading = true
  try {
    const data = await api.post(`/cases/${dbg.caseId}/debug/`, { env_id: dbg.envId })
    ElMessage.success(`已提交调试任务 #${data.task_id}，即将跳转到项目任务列表`)
    dbg.visible = false
    router.push({ path: `/projects/${props.project.id}`, query: { tab: 'tasks', focus: data.task_id } })
  } catch (e) { /* ignore */ } finally { dbg.loading = false }
}

async function exportCases(fmt) {
  const params = { project: props.project.id, fmt }
  if (selRows.value.length) params.ids = selRows.value.map(r => r.id).join(',')  // 勾选时仅导出选中
  await api.download('/cases/export/', params, `用例导出_${props.project.code}.${fmt}`)
}

async function removeSelected() {
  if (!selRows.value.length) { ElMessage.warning('请先勾选要删除的用例'); return }
  try { await ElMessageBox.confirm(`确定删除选中的 ${selRows.value.length} 条用例吗？删除后不可恢复。`, '批量删除用例', { type: 'warning' }) } catch (e) { return }
  let ok = 0
  for (const r of selRows.value) {
    try { await api.del(`/cases/${r.id}/`); ok++ } catch (e) { /* 单条失败继续下一条 */ }
  }
  ElMessage.success(`已删除 ${ok} 条用例`)
  load()
}
function openImport() { imp.visible = true; imp.file = null }
async function submitImport() {
  if (!imp.file) { ElMessage.warning('请先选择文件'); return }
  imp.loading = true
  try {
    const fd = new FormData()
    fd.append('project', props.project.id)
    fd.append('file', imp.file)
    const data = await api.upload('/cases/import/', fd)
    ElMessage.success(`导入成功 ${data.success_count} 条用例`)
    imp.visible = false
    load()
  } catch (e) { /* ignore */ } finally { imp.loading = false }
}

onMounted(async () => { await loadPom(); load(); loadEnvs() })
watch(() => props.project.id, async () => { pomMap && Object.keys(pomMap).forEach((k) => delete pomMap[k]); await loadPom(); search(); loadEnvs() })
</script>

<style scoped>
.form-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 0 16px; }
.steps-head { display: flex; align-items: center; gap: 10px; margin: 16px 0 10px; }
.steps-head .spacer { flex: 1; }
.steps-wrap { max-height: 46vh; overflow: auto; padding-right: 4px; display: flex; flex-direction: column; gap: 8px; }
.case-step {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px;
  background: #fbfcff; border: 1px solid var(--line-soft, #eef2f7); border-radius: 10px;
  transition: border-color .15s, box-shadow .15s;
}
.case-step:hover { border-color: var(--brand-200, #bfd4ff); box-shadow: 0 2px 10px -6px rgba(37, 99, 235, .25); }
.step-badge {
  flex: none; width: 26px; height: 26px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 12px; font-weight: 600; color: #fff;
  background: linear-gradient(135deg, #3b82f6, #1d4ed8);
  box-shadow: 0 2px 6px -2px rgba(37, 99, 235, .5);
}
.step-fields { flex: 1; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; min-width: 0; }
.step-desc { flex: 1; min-width: 140px; max-width: 260px; }
.step-tools { flex: none; display: flex; align-items: center; }
.step-tools .el-button + .el-button { margin-left: 0; }
</style>
