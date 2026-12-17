<template>
  <div>
    <div class="toolbar">
      <el-button type="primary" v-if="canWrite" @click="openCreate">新增套件</el-button>
    </div>
    <el-table border :data="pagedList" v-loading="loading" size="small">
      <el-table-column prop="name" label="套件名称" min-width="160" />
      <el-table-column prop="description" label="说明" min-width="220" show-overflow-tooltip />
      <el-table-column prop="case_count" label="用例数" width="80" />
      <el-table-column prop="created_by_name" label="创建人" width="100" />
      <el-table-column label="更新时间" width="150"><template #default="{ row }">{{ fmt(row.updated_at) }}</template></el-table-column>
      <el-table-column label="操作" width="210" fixed="right">
        <template #default="{ row }">
          <span class="link" @click="viewCases(row)">查看用例</span>
          <span class="link" style="margin-left:8px" v-if="canWrite" @click="openEdit(row)">编辑</span>
          <span class="link danger" style="margin-left:8px" v-if="canWrite" @click="remove(row)">删除</span>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">暂无套件</div></template>
    </el-table>
    <div class="pager">
      <el-pagination background layout="total, prev, pager, next" :total="list.length" v-model:current-page="pageNo" :page-size="10" />
    </div>

    <el-dialog v-model="dlg.visible" :title="dlg.id ? '编辑套件' : '新增套件'" width="720px" destroy-on-close>
      <el-form label-width="86px">
        <el-form-item label="套件名称" required><el-input v-model="form.name" style="width: 320px" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" style="width: 480px" /></el-form-item>
        <el-form-item label="选择用例">
          <el-transfer v-model="form.case_ids" :data="caseOptions" filterable filter-placeholder="搜索用例"
                       :titles="['可选用例', '已选用例']" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="casesDlg.visible" :title="`套件用例：${casesDlg.name}`" width="640px">
      <el-table border :data="casesDlg.items" size="small">
        <el-table-column prop="seq" label="顺序" width="60" />
        <el-table-column prop="code" label="用例编号" width="120" />
        <el-table-column prop="name" label="用例名称" min-width="200" />
        <el-table-column prop="priority" label="优先级" width="80" />
        <el-table-column label="步骤数" width="70"><template #default="{ row }">{{ row.step_count }}</template></el-table-column>
        <template #empty><div class="empty-tip">套件中暂无用例</div></template>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted, watch, computed } from 'vue'
import { isProjWriter } from '../../store'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const props = defineProps({ project: { type: Object, required: true } })
const canWrite = computed(() => isProjWriter(props.project))
const loading = ref(false)
const list = ref([])
const pageNo = ref(1)
const pagedList = computed(() => { const m = Math.max(1, Math.ceil(list.value.length / 10)); const p = Math.min(pageNo.value, m); return list.value.slice((p - 1) * 10, p * 10) })
const cases = ref([])
const dlg = reactive({ visible: false, id: null, saving: false })
const form = reactive({ name: '', description: '', case_ids: [] })
const casesDlg = reactive({ visible: false, name: '', items: [] })
const caseOptions = computed(() => cases.value.map((c) => ({ key: c.id, label: `${c.code} ${c.name}` })))

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }

async function load() {
  loading.value = true
  try {
    const data = await api.get('/suites/', { project: props.project.id, page_size: 200 })
    list.value = data.results
  } finally { loading.value = false }
}
async function loadCases() {
  const data = await api.get('/cases/', { project: props.project.id, page_size: 200 })
  cases.value = data.results
}
function openCreate() {
  dlg.id = null
  Object.assign(form, { name: '', description: '', case_ids: [] })
  dlg.visible = true
}
async function openEdit(row) {
  const detail = await api.get(`/suites/${row.id}/`)
  dlg.id = detail.id
  Object.assign(form, { name: detail.name, description: detail.description, case_ids: [...(detail.case_ids || [])] })
  dlg.visible = true
}
async function save() {
  if (!form.name.trim()) { ElMessage.warning('请输入套件名称'); return }
  dlg.saving = true
  try {
    const payload = { project: props.project.id, name: form.name, description: form.description, case_ids: form.case_ids }
    if (dlg.id) await api.put(`/suites/${dlg.id}/`, payload)
    else await api.post('/suites/', payload)
    ElMessage.success('保存成功')
    dlg.visible = false
    load()
  } catch (e) { /* ignore */ } finally { dlg.saving = false }
}
async function viewCases(row) {
  casesDlg.name = row.name
  casesDlg.items = await api.get(`/suites/${row.id}/cases/`)
  casesDlg.visible = true
}
async function remove(row) {
  try { await ElMessageBox.confirm(`确定删除套件「${row.name}」吗？`, '删除套件', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/suites/${row.id}/`)
    ElMessage.success('已删除')
    load()
  } catch (e) { /* ignore */ }
}
onMounted(() => { load(); loadCases() })
watch(() => props.project.id, () => { load(); loadCases() })
</script>
