<template>
  <div>
    <div class="toolbar">
      <el-input v-model="filters.keyword" placeholder="页面名称 / 类名 / 路由" clearable style="width: 220px" @keyup.enter="load" />
      <el-select v-model="filters.status" placeholder="状态" clearable style="width: 110px" @change="load">
        <el-option label="启用" value="enabled" /><el-option label="停用" value="disabled" />
      </el-select>
      <el-button type="primary" @click="load">查询</el-button>
      <span class="spacer"></span>
      <el-button type="primary" v-if="canWrite" @click="openPageCreate">新增页面对象</el-button>
    </div>

    <el-table border :data="pagedPages" v-loading="loading" size="small">
      <el-table-column prop="module" label="所属模块" width="110" />
      <el-table-column label="页面名称" min-width="150">
        <template #default="{ row }"><span class="link" @click="openDrawer(row)">{{ row.name }}</span></template>
      </el-table-column>
      <el-table-column prop="class_name" label="类名" min-width="130" />
      <el-table-column prop="route" label="页面路由" min-width="150" show-overflow-tooltip />
      <el-table-column prop="element_count" label="元素" width="60" />
      <el-table-column prop="action_count" label="动作" width="60" />
      <el-table-column label="版本" width="60"><template #default="{ row }">v{{ row.version }}</template></el-table-column>
      <el-table-column label="状态" width="76">
        <template #default="{ row }"><el-tag size="small" :type="row.status === 'enabled' ? 'success' : 'info'">{{ row.status === 'enabled' ? '启用' : '停用' }}</el-tag></template>
      </el-table-column>
      <el-table-column label="更新时间" width="140"><template #default="{ row }">{{ fmt(row.updated_at) }}</template></el-table-column>
      <el-table-column label="操作" width="220" fixed="right">
        <template #default="{ row }">
          <span class="link" @click="openDrawer(row)">元素/动作</span>
          <span class="link" style="margin-left:8px" v-if="canWrite" @click="openPageEdit(row)">编辑</span>
          <span class="link danger" style="margin-left:8px" v-if="canWrite" @click="removePage(row)">删除</span>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">暂无页面对象</div></template>
    </el-table>
    <div class="pager">
      <el-pagination background layout="total, prev, pager, next" :total="pages.length" v-model:current-page="pageNo" :page-size="10" />
    </div>

    <!-- 页面对象新增/编辑 -->
    <el-dialog v-model="pageDlg.visible" :title="pageDlg.id ? '编辑页面对象' : '新增页面对象'" width="520px" destroy-on-close>
      <el-form :model="pageForm" label-width="96px">
        <el-form-item label="所属模块"><el-input v-model="pageForm.module" /></el-form-item>
        <el-form-item label="页面名称" required><el-input v-model="pageForm.name" /></el-form-item>
        <el-form-item label="类名标识" required><el-input v-model="pageForm.class_name" placeholder="项目内唯一" /></el-form-item>
        <el-form-item label="页面路由" required><el-input v-model="pageForm.route" placeholder="相对被测系统地址的路径" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="pageForm.description" /></el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="pageForm.status"><el-radio value="enabled">启用</el-radio><el-radio value="disabled">停用</el-radio></el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pageDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="pageDlg.saving" @click="savePage">保存</el-button>
      </template>
    </el-dialog>

    <!-- 页面对象详情抽屉 -->
    <el-drawer v-model="drawer.visible" :title="drawer.page ? `${drawer.page.name}（${drawer.page.class_name}）` : ''" size="80%" destroy-on-close>
      <div v-if="drawer.page">
        <div class="toolbar">
          <span class="muted">路由：{{ drawer.page.route }}　当前版本：v{{ drawer.page.version }}</span>
          <span class="spacer"></span>
          <el-button size="small" v-if="canWrite" :loading="probeDlg.loading" @click="probeAll">在线探测全部元素</el-button>
          <el-button size="small" @click="showCode">导出 POM 代码</el-button>
        </div>
        <el-tabs v-model="drawer.tab">
          <el-tab-pane label="页面元素" name="elements">
            <div class="toolbar">
              <el-button size="small" type="primary" v-if="canWrite" @click="openElCreate">新增元素</el-button>
            </div>
            <el-table border :data="elements" size="small">
              <el-table-column prop="seq" label="序" width="50" />
              <el-table-column prop="name" label="元素名称" min-width="110" />
              <el-table-column prop="locator_type" label="定位方式" width="110" />
              <el-table-column prop="locator_value" label="定位表达式" min-width="180" show-overflow-tooltip />
              <el-table-column prop="wait_condition" label="等待策略" width="100" />
              <el-table-column prop="wait_timeout" label="超时(s)" width="70" />
              <el-table-column prop="description" label="描述" min-width="120" show-overflow-tooltip />
              <el-table-column label="操作" width="120">
                <template #default="{ row }">
                  <span class="link" v-if="canWrite" @click="openElEdit(row)">编辑</span>
                  <span class="link danger" style="margin-left:8px" v-if="canWrite" @click="removeElement(row)">删除</span>
                </template>
              </el-table-column>
              <template #empty><div class="empty-tip">暂无元素</div></template>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="页面动作" name="actions">
            <div class="toolbar">
              <el-button size="small" type="primary" v-if="canWrite" @click="openActCreate">新增动作</el-button>
            </div>
            <el-table border :data="actions" size="small">
              <el-table-column prop="name" label="动作名称" min-width="130" />
              <el-table-column prop="description" label="描述" min-width="180" show-overflow-tooltip />
              <el-table-column label="步骤数" width="70"><template #default="{ row }">{{ row.steps.length }}</template></el-table-column>
              <el-table-column label="操作" width="120">
                <template #default="{ row }">
                  <span class="link" v-if="canWrite" @click="openActEdit(row)">编辑</span>
                  <span class="link danger" style="margin-left:8px" v-if="canWrite" @click="removeAction(row)">删除</span>
                </template>
              </el-table-column>
              <template #empty><div class="empty-tip">暂无页面动作</div></template>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="版本快照" name="versions">
            <div class="toolbar">
              <el-select v-model="cmp.a" placeholder="基准版本" size="small" style="width: 120px">
                <el-option v-for="v in versions" :key="v.version" :label="`v${v.version}`" :value="v.version" />
              </el-select>
              <span class="muted">对比</span>
              <el-select v-model="cmp.b" placeholder="对比版本" size="small" style="width: 120px">
                <el-option v-for="v in versions" :key="v.version" :label="`v${v.version}`" :value="v.version" />
              </el-select>
              <el-button size="small" @click="compareVersions">对比版本</el-button>
            </div>
            <el-table border :data="versions" size="small">
              <el-table-column label="版本" width="70"><template #default="{ row }">v{{ row.version }}</template></el-table-column>
              <el-table-column prop="summary" label="变更摘要" min-width="200" />
              <el-table-column prop="created_by_name" label="操作人" width="100" />
              <el-table-column label="时间" width="150"><template #default="{ row }">{{ fmt(row.created_at) }}</template></el-table-column>
              <el-table-column label="操作" width="180">
                <template #default="{ row }">
                  <span class="link" @click="viewVersion(row)">查看快照</span>
                  <span class="link" style="margin-left:8px" v-if="canWrite" @click="rollback(row)">回滚到此版本</span>
                </template>
              </el-table-column>
              <template #empty><div class="empty-tip">暂无版本</div></template>
            </el-table>
            <div v-if="cmp.result" class="page-card" style="margin-top:12px;background:#fafbfd">
              <div class="section-title" style="margin-top:0">版本对比：v{{ cmp.result.base }} → v{{ cmp.result.target }}</div>
              <div v-if="cmp.result.diff.page_changed.length">
                <b>页面属性变化：</b>
                <span v-for="p in cmp.result.diff.page_changed" :key="p.field" style="margin-right:10px">{{ p.field }}：{{ p.from }} → {{ p.to }}</span>
              </div>
              <div><b>元素新增：</b>{{ cmp.result.diff.elements.added.join('、') || '无' }}</div>
              <div><b>元素删除：</b>{{ cmp.result.diff.elements.removed.join('、') || '无' }}</div>
              <div><b>元素修改：</b>
                <span v-for="e in cmp.result.diff.elements.changed" :key="e.name" style="margin-right:10px">{{ e.name }}（{{ e.fields.join(', ') }}）</span>
                <span v-if="!cmp.result.diff.elements.changed.length">无</span>
              </div>
              <div><b>动作新增：</b>{{ cmp.result.diff.actions.added.join('、') || '无' }}</div>
              <div><b>动作删除：</b>{{ cmp.result.diff.actions.removed.join('、') || '无' }}</div>
              <div><b>动作修改：</b>{{ cmp.result.diff.actions.changed.join('、') || '无' }}</div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-drawer>

    <!-- 元素编辑 -->
    <el-dialog v-model="elementDlg.visible" :title="elementDlg.id ? '编辑元素' : '新增元素'" width="520px" destroy-on-close>
      <el-form :model="elementForm" label-width="100px">
        <el-form-item label="元素名称" required><el-input v-model="elementForm.name" placeholder="同页面唯一" /></el-form-item>
        <el-form-item label="定位方式" required>
          <el-select v-model="elementForm.locator_type" style="width: 200px">
            <el-option v-for="t in locatorTypes" :key="t.value" :label="t.label" :value="t.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="定位表达式" required><el-input v-model="elementForm.locator_value" /></el-form-item>
        <el-form-item label="等待策略">
          <el-select v-model="elementForm.wait_condition" style="width: 200px">
            <el-option label="等待可见" value="visible" /><el-option label="等待存在" value="presence" /><el-option label="等待可点击" value="clickable" />
          </el-select>
        </el-form-item>
        <el-form-item label="等待超时(秒)"><el-input-number v-model="elementForm.wait_timeout" :min="1" :max="120" /></el-form-item>
        <el-form-item label="排序"><el-input-number v-model="elementForm.seq" :min="0" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="elementForm.description" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="elementDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="elementDlg.saving" @click="saveElement">保存</el-button>
      </template>
    </el-dialog>

    <!-- 动作编辑 -->
    <el-dialog v-model="actDlg.visible" :title="actDlg.id ? '编辑页面动作' : '新增页面动作'" width="820px" destroy-on-close>
      <el-form :model="actForm" label-width="90px">
        <el-form-item label="动作名称" required><el-input v-model="actForm.name" style="width: 280px" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="actForm.description" style="width: 480px" /></el-form-item>
        <el-form-item label="步骤">
          <div style="width:100%">
            <div v-for="(st, idx) in actForm.steps" :key="idx" class="step-row">
              <span class="step-idx">{{ idx + 1 }}</span>
              <el-select v-model="st.element" placeholder="元素" style="width: 150px" size="small">
                <el-option v-for="e in elements" :key="e.id" :label="e.name" :value="e.id" />
              </el-select>
              <el-select v-model="st.operation" placeholder="操作" style="width: 110px" size="small">
                <el-option v-for="o in actionOps" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
              <el-input v-if="st.operation === 'input' || st.operation === 'select'" v-model="st.value" placeholder="输入/选择的值" size="small" style="width: 140px" />
              <el-select v-if="st.operation === 'press_key'" v-model="st.key" size="small" style="width: 130px">
                <el-option v-for="k in keyOptions" :key="k" :label="k" :value="k" />
              </el-select>
              <el-input v-model="st.description" placeholder="步骤描述" size="small" style="width: 150px" />
              <el-button size="small" type="danger" text @click="actForm.steps.splice(idx, 1)">删除</el-button>
            </div>
            <el-button size="small" @click="actForm.steps.push(newStep())">+ 添加步骤</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="actDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="actDlg.saving" @click="saveAction">保存</el-button>
      </template>
    </el-dialog>

    <!-- 版本快照查看 -->
    <el-dialog v-model="verDlg.visible" :title="`版本 v${verDlg.version} 快照`" width="720px">
      <pre class="code-block">{{ verDlg.snapshot }}</pre>
    </el-dialog>

    <!-- 代码导出 -->
    <el-dialog v-model="codeDlg.visible" :title="`POM 代码导出：${codeDlg.filename}`" width="760px">
      <pre class="code-block">{{ codeDlg.code }}</pre>
      <template #footer>
        <el-button @click="codeDlg.visible = false">关闭</el-button>
        <el-button @click="copyCode">复制代码</el-button>
        <el-button type="primary" @click="downloadCode">下载 .py 文件</el-button>
      </template>
    </el-dialog>

    <!-- 探测结果 -->
    <el-dialog v-model="probeDlg.visible" title="元素在线探测" width="760px" destroy-on-close>
      <el-form label-width="90px" @submit.prevent>
        <el-form-item label="登录Cookie">
          <el-input v-model="probeDlg.cookies" placeholder="name=value; name2=value2" clearable />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="probeDlg.loading" @click="runProbe">开始探测</el-button>
          <span v-if="probeDlg.env" class="muted" style="margin-left:12px">探测环境：{{ probeDlg.env }}（路由 {{ drawer.page?.route }}）</span>
        </el-form-item>
      </el-form>
      <el-table border :data="probeDlg.results" size="small" v-loading="probeDlg.loading">
        <el-table-column prop="name" label="元素" width="120" />
        <el-table-column label="定位" min-width="190">
          <template #default="{ row }"><span class="mono">{{ row.locator_type }}={{ row.locator_value }}</span></template>
        </el-table-column>
        <el-table-column label="结果" width="80">
          <template #default="{ row }"><el-tag :type="row.found ? 'success' : 'danger'" size="small">{{ row.found ? '定位成功' : '失败' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="说明" min-width="200">
          <template #default="{ row }">{{ row.found ? `标签 <${row.tag}>，文本“${row.text || ''}”，${row.displayed ? '可见' : '不可见'}` : row.message }}</template>
        </el-table-column>
        <template #empty><div class="empty-tip">暂无探测结果</div></template>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted, watch } from 'vue'
import { isProjWriter } from '../../store'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const props = defineProps({ project: { type: Object, required: true } })
const canWrite = computed(() => isProjWriter(props.project))

const locatorTypes = [
  { value: 'id', label: 'ID' }, { value: 'css', label: 'CSS Selector' }, { value: 'xpath', label: 'XPath' },
  { value: 'name', label: 'Name' }, { value: 'class_name', label: 'Class Name' }, { value: 'tag_name', label: 'Tag Name' },
  { value: 'link_text', label: 'Link Text' }, { value: 'partial_link_text', label: 'Partial Link Text' },
]
const actionOps = [
  { value: 'click', label: '点击' }, { value: 'input', label: '输入' }, { value: 'clear', label: '清空' },
  { value: 'select', label: '下拉选择' }, { value: 'hover', label: '鼠标悬停' }, { value: 'press_key', label: '按键' },
]
const keyOptions = ['ENTER', 'TAB', 'ESCAPE', 'SPACE', 'BACK_SPACE', 'ARROW_DOWN', 'ARROW_UP', 'ARROW_LEFT', 'ARROW_RIGHT']

const loading = ref(false)
const pages = ref([])
const pageNo = ref(1)
const pagedPages = computed(() => { const m = Math.max(1, Math.ceil(pages.value.length / 10)); const p = Math.min(pageNo.value, m); return pages.value.slice((p - 1) * 10, p * 10) })
const filters = reactive({ keyword: '', status: '' })
const pageDlg = reactive({ visible: false, id: null, saving: false })
const pageForm = reactive({ module: '', name: '', class_name: '', route: '', description: '', status: 'enabled' })
const drawer = reactive({ visible: false, page: null, tab: 'elements' })
const elements = ref([])
const actions = ref([])
const versions = ref([])
const elementDlg = reactive({ visible: false, id: null, saving: false })
const elementForm = reactive({ name: '', locator_type: 'id', locator_value: '', wait_condition: 'visible', wait_timeout: 10, seq: 0, description: '' })
const actDlg = reactive({ visible: false, id: null, saving: false })
const actForm = reactive({ name: '', description: '', steps: [] })
const cmp = reactive({ a: null, b: null, result: null })
const verDlg = reactive({ visible: false, version: null, snapshot: '' })
const codeDlg = reactive({ visible: false, filename: '', code: '' })
const probeDlg = reactive({ visible: false, loading: false, env: '', cookies: '', results: [] })

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function errText(e) { return e && e.message ? e.message : '' }

async function load() {
  loading.value = true
  try {
    const data = await api.get('/pages/', { project: props.project.id, page_size: 100, ...filters })
    pages.value = data.results
  } finally { loading.value = false }
}

function openPageCreate() {
  pageDlg.id = null
  Object.assign(pageForm, { module: '', name: '', class_name: '', route: '', description: '', status: 'enabled' })
  pageDlg.visible = true
}
function openPageEdit(row) {
  pageDlg.id = row.id
  Object.assign(pageForm, { module: row.module, name: row.name, class_name: row.class_name, route: row.route, description: row.description, status: row.status })
  pageDlg.visible = true
}
async function savePage() {
  pageDlg.saving = true
  try {
    if (pageDlg.id) {
      await api.put(`/pages/${pageDlg.id}/`, { ...pageForm })
      ElMessage.success('保存成功')
    } else {
      await api.post('/pages/', { project: props.project.id, ...pageForm })
      ElMessage.success('创建成功')
    }
    pageDlg.visible = false
    load()
  } catch (e) { /* ignore */ } finally { pageDlg.saving = false }
}
async function removePage(row) {
  try { await ElMessageBox.confirm(`确定删除页面对象「${row.name}」吗？其元素、动作与版本将一并删除，引用它的用例步骤会失效。`, '删除页面对象', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/pages/${row.id}/`)
    ElMessage.success('已删除')
    load()
  } catch (e) { /* ignore */ }
}

async function openDrawer(row) {
  drawer.page = row
  drawer.tab = 'elements'
  drawer.visible = true
  cmp.a = null; cmp.b = null; cmp.result = null
  await refreshDrawer()
}
async function refreshDrawer() {
  if (!drawer.page) return
  const id = drawer.page.id
  const [els, acts, vers, page] = await Promise.all([
    api.get(`/pages/${id}/elements/`), api.get(`/pages/${id}/page-actions/`),
    api.get(`/pages/${id}/versions/`), api.get(`/pages/${id}/`),
  ])
  elements.value = els
  actions.value = acts
  versions.value = vers
  drawer.page = page
  const idx = pages.value.findIndex((p) => p.id === page.id)
  if (idx >= 0) pages.value[idx] = page
}

// ---- 元素 ----
function openElCreate() {
  elementDlg.id = null
  Object.assign(elementForm, { name: '', locator_type: 'id', locator_value: '', wait_condition: 'visible', wait_timeout: 10, seq: elements.value.length + 1, description: '' })
  elementDlg.visible = true
}
function openElEdit(row) {
  elementDlg.id = row.id
  Object.assign(elementForm, { name: row.name, locator_type: row.locator_type, locator_value: row.locator_value, wait_condition: row.wait_condition, wait_timeout: row.wait_timeout, seq: row.seq, description: row.description })
  elementDlg.visible = true
}
async function saveElement() {
  elementDlg.saving = true
  try {
    const pid = drawer.page.id
    if (elementDlg.id) await api.put(`/pages/${pid}/elements/${elementDlg.id}/`, { ...elementForm })
    else await api.post(`/pages/${pid}/elements/`, { ...elementForm })
    ElMessage.success('保存成功')
    elementDlg.visible = false
    await refreshDrawer()
  } catch (e) { /* ignore */ } finally { elementDlg.saving = false }
}
async function removeElement(row) {
  try { await ElMessageBox.confirm(`确定删除元素「${row.name}」吗？`, '删除元素', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/pages/${drawer.page.id}/elements/${row.id}/`)
    ElMessage.success('已删除')
    await refreshDrawer()
  } catch (e) { /* ignore */ }
}

// ---- 动作 ----
function newStep() { return { element: null, operation: 'click', value: '', key: 'ENTER', description: '' } }
function openActCreate() {
  actDlg.id = null
  Object.assign(actForm, { name: '', description: '', steps: [newStep()] })
  actDlg.visible = true
}
function openActEdit(row) {
  actDlg.id = row.id
  actForm.name = row.name
  actForm.description = row.description
  actForm.steps = row.steps.map((s) => ({
    element: s.element, operation: s.operation,
    value: (s.params && s.params.value) || '', key: (s.params && s.params.key) || 'ENTER', description: s.description,
  }))
  if (!actForm.steps.length) actForm.steps.push(newStep())
  actDlg.visible = true
}
async function saveAction() {
  if (!actForm.name.trim()) { ElMessage.warning('请输入动作名称'); return }
  const steps = actForm.steps.map((s) => {
    const params = {}
    if (s.operation === 'input' || s.operation === 'select') params.value = s.value
    if (s.operation === 'press_key') params.key = s.key
    return { element: s.element, operation: s.operation, params, description: s.description }
  })
  actDlg.saving = true
  try {
    const pid = drawer.page.id
    const payload = { name: actForm.name, description: actForm.description, steps }
    if (actDlg.id) await api.put(`/pages/${pid}/page-actions/${actDlg.id}/`, payload)
    else await api.post(`/pages/${pid}/page-actions/`, payload)
    ElMessage.success('保存成功')
    actDlg.visible = false
    await refreshDrawer()
  } catch (e) { /* ignore */ } finally { actDlg.saving = false }
}
async function removeAction(row) {
  try { await ElMessageBox.confirm(`确定删除页面动作「${row.name}」吗？`, '删除动作', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/pages/${drawer.page.id}/page-actions/${row.id}/`)
    ElMessage.success('已删除')
    await refreshDrawer()
  } catch (e) { /* ignore */ }
}

// ---- 版本 ----
async function viewVersion(row) {
  try {
    const data = await api.get(`/pages/${drawer.page.id}/versions/${row.version}/`)
    verDlg.version = row.version
    verDlg.snapshot = JSON.stringify(data.snapshot, null, 2)
    verDlg.visible = true
  } catch (e) { /* ignore */ }
}
async function rollback(row) {
  try { await ElMessageBox.confirm(`确定回滚到版本 v${row.version} 吗？将生成一个新版本，当前元素与动作会被替换为 v${row.version} 的内容。`, '回滚版本', { type: 'warning' }) } catch (e) { return }
  try {
    await api.post(`/pages/${drawer.page.id}/rollback/`, { version: row.version })
    ElMessage.success(`已回滚并生成新版本`)
    await refreshDrawer()
    load()
  } catch (e) { /* ignore */ }
}
async function compareVersions() {
  if (!cmp.a || !cmp.b) { ElMessage.warning('请选择两个版本'); return }
  if (cmp.a === cmp.b) { ElMessage.warning('请选择两个不同的版本'); return }
  try {
    cmp.result = await api.get(`/pages/${drawer.page.id}/versions-compare/`, { a: cmp.a, b: cmp.b })
  } catch (e) { /* ignore */ }
}

// ---- 探测 / 代码 ----
function probeAll() {
  probeDlg.visible = true
  probeDlg.cookies = ''
  probeDlg.env = ''
  probeDlg.results = []
}
async function runProbe() {
  probeDlg.loading = true
  probeDlg.results = []
  try {
    const data = await api.post(`/pages/${drawer.page.id}/probe/`, { cookies: probeDlg.cookies })
    probeDlg.env = data.env
    probeDlg.results = data.results
  } catch (e) { /* ignore */ } finally { probeDlg.loading = false }
}
async function showCode() {
  try {
    const data = await api.get(`/pages/${drawer.page.id}/export-code/`)
    codeDlg.filename = data.filename
    codeDlg.code = data.code
    codeDlg.visible = true
  } catch (e) { /* ignore */ }
}
async function copyCode() {
  try {
    await navigator.clipboard.writeText(codeDlg.code)
    ElMessage.success('代码已复制到剪贴板')
  } catch (e) { ElMessage.warning('复制失败，请手动选择复制') }
}
function downloadCode() {
  const blob = new Blob([codeDlg.code], { type: 'text/x-python;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = codeDlg.filename
  a.click()
  URL.revokeObjectURL(a.href)
}

onMounted(load)
watch(() => props.project.id, load)
</script>

<style scoped>
.step-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 6px; }
.step-idx { width: 20px; color: #8a94a6; font-size: 12px; }
</style>
