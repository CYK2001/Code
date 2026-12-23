<template>
  <div class="page">
    <div class="page-head">
      <h2>用户管理</h2>
      <div>
        <el-button v-perm="'system:user:import'" @click="openImport">批量导入</el-button>
        <el-button type="primary" v-perm="'system:user:create'" @click="openCreate"><el-icon><Plus /></el-icon>新增用户</el-button>
      </div>
    </div>
    <div class="page-card">
      <div class="toolbar">
        <el-input v-model="filters.keyword" placeholder="用户名 / 姓名 / 邮箱 / 部门" clearable style="width: 230px" @keyup.enter="search" />
        <el-select v-model="filters.status" placeholder="账号状态" clearable style="width: 130px">
          <el-option label="启用" value="active" /><el-option label="禁用" value="disabled" />
        </el-select>
        <el-select v-model="filters.role" placeholder="角色" clearable style="width: 150px">
          <el-option v-for="r in roles" :key="r.code" :label="r.name" :value="r.code" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetFilters">重置</el-button>
      </div>
      <el-table border :data="list" v-loading="loading" size="small" style="width: 100%">
        <el-table-column prop="id" label="ID" width="54" />
        <el-table-column prop="username" label="用户名" width="130" show-overflow-tooltip />
        <el-table-column prop="name" label="姓名" min-width="100">
          <template #default="{ row }">{{ row.name || '-' }}</template>
        </el-table-column>
        <el-table-column prop="email" label="邮箱" min-width="150" show-overflow-tooltip />
        <el-table-column prop="department" label="部门" width="92" show-overflow-tooltip />
        <el-table-column prop="phone" label="联系方式" width="112" />
        <el-table-column label="角色" min-width="130">
          <template #default="{ row }">
            <el-tag v-for="r in row.roles" :key="r.code" size="small" style="margin-right:4px">{{ r.name }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="74">
          <template #default="{ row }">
            <el-tag :type="row.status === 'active' ? 'success' : 'danger'" size="small">{{ row.status === 'active' ? '启用' : '禁用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最后登录" width="140">
          <template #default="{ row }">{{ fmt(row.last_login_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <span class="link" v-perm="'system:user:edit'" @click="openEdit(row)">编辑</span>
            <span class="link" style="margin-left:8px" v-perm="'system:user:reset'" @click="resetPwd(row)">重置密码</span>
            <span class="link" style="margin-left:8px" v-perm="'system:user:edit'" @click="toggleStatus(row)">{{ row.status === 'active' ? '禁用' : '启用' }}</span>
            <span v-if="row.username !== 'admin'" class="link danger" style="margin-left:8px" v-perm="'system:user:delete'" @click="removeUser(row)">删除</span>
            <span v-else class="muted" style="margin-left:8px;font-size:12px">系统账户</span>
          </template>
        </el-table-column>
        <template #empty><div class="empty-tip">暂无用户</div></template>
      </el-table>
      <div class="pager">
        <el-pagination background layout="total, sizes, prev, pager, next" :total="total" v-model:current-page="page"
                       v-model:page-size="pageSize" :page-sizes="[10, 20, 50]" @current-change="load" @size-change="search" />
      </div>
    </div>

    <!-- 新增/编辑 -->
    <el-dialog v-model="dialog.visible" :title="dialog.id ? '编辑用户' : '新增用户'" width="500px" destroy-on-close>
      <el-form :model="form" label-width="86px">
        <el-form-item label="用户名" required>
          <el-input v-model="form.username" :disabled="!!dialog.id" placeholder="3-32 位字母、数字、下划线" />
        </el-form-item>
        <el-form-item v-if="!dialog.id" label="初始密码" required>
          <el-input v-model="form.password" type="password" show-password placeholder="至少 8 位，留空将使用默认密码 88888888" />
        </el-form-item>
        <el-form-item label="姓名" required><el-input v-model="form.name" placeholder="必填" /></el-form-item>
        <el-form-item label="邮箱" required><el-input v-model="form.email" placeholder="必填，用于接收任务通知" /></el-form-item>
        <el-form-item label="部门"><el-input v-model="form.department" /></el-form-item>
        <el-form-item label="联系方式"><el-input v-model="form.phone" /></el-form-item>
        <el-form-item label="角色" required>
          <el-select v-model="form.role_code" style="width:100%">
            <el-option v-for="r in roles" :key="r.code" :label="r.name" :value="r.code" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="dialog.saving" @click="saveUser">确定</el-button>
      </template>
    </el-dialog>

    <!-- 批量导入 -->
    <el-dialog v-model="imp.visible" title="批量导入用户" width="560px">
      <p class="muted" style="margin-top:0"><span class="link" @click="downloadTemplate">下载模板</span></p>
      <el-upload ref="uploadRef" drag :limit="1" :auto-upload="false" accept=".csv,.xlsx"
                 :on-change="(f) => (imp.file = f.raw)" :on-remove="() => (imp.file = null)">
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">将文件拖到此处，或<em>点击选择文件</em></div>
      </el-upload>
      <div style="margin:12px 0">
        <span>非法行处理：</span>
        <el-radio-group v-model="imp.mode">
          <el-radio value="skip">仅导入合法行</el-radio>
          <el-radio value="rollback">存在非法行时整批回滚</el-radio>
        </el-radio-group>
      </div>
      <div v-if="imp.result" style="margin-top:8px">
        <el-alert :type="imp.result.failed.length ? 'warning' : 'success'" :closable="false"
                  :title="`共 ${imp.result.total} 行，成功 ${imp.result.success_count} 条，失败 ${imp.result.failed.length} 条${imp.result.rolled_back ? '（已整批回滚）' : ''}`" />
        <el-table border v-if="imp.result.failed.length" :data="imp.result.failed" size="small" style="margin-top:8px" max-height="180">
          <el-table-column prop="row" label="行号" width="60" />
          <el-table-column prop="username" label="用户名" width="110" />
          <el-table-column prop="reason" label="失败原因" />
        </el-table>
      </div>
      <template #footer>
        <el-button @click="imp.visible = false">关闭</el-button>
        <el-button type="primary" :loading="imp.loading" @click="submitImport">开始导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const loading = ref(false)
const list = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const roles = ref([])
const filters = reactive({ keyword: '', status: '', role: '' })
const dialog = reactive({ visible: false, id: null, saving: false })
const form = reactive({ username: '', password: '', name: '', email: '', department: '', phone: '', role_code: 'tester' })
const imp = reactive({ visible: false, file: null, mode: 'skip', loading: false, result: null })
const uploadRef = ref(null)

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '-' }

async function load() {
  loading.value = true
  try {
    const data = await api.get('/users/', { page: page.value, page_size: pageSize.value, ...filters })
    list.value = data.results
    total.value = data.count
  } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function resetFilters() { Object.assign(filters, { keyword: '', status: '', role: '' }); search() }

function openCreate() {
  dialog.id = null
  Object.assign(form, { username: '', password: '', name: '', email: '', department: '', phone: '', role_code: 'tester' })
  dialog.visible = true
}
function openEdit(row) {
  dialog.id = row.id
  Object.assign(form, { username: row.username, password: '', name: row.name, email: row.email,
    department: row.department, phone: row.phone, role_code: row.role_codes[0] || 'tester' })
  dialog.visible = true
}
async function saveUser() {
  if (!form.name.trim()) { ElMessage.warning('姓名不能为空'); return }
  if (!form.email.trim()) { ElMessage.warning('邮箱不能为空'); return }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) { ElMessage.warning('邮箱格式不正确'); return }
  dialog.saving = true
  try {
    if (dialog.id) {
      await api.put(`/users/${dialog.id}/`, { name: form.name, email: form.email, department: form.department, phone: form.phone, role_codes: [form.role_code] })
      ElMessage.success('修改成功')
    } else {
      await api.post('/users/', { username: form.username, password: form.password, name: form.name, email: form.email, department: form.department, phone: form.phone, role_codes: [form.role_code] })
      ElMessage.success('新增成功')
    }
    dialog.visible = false
    load()
  } catch (e) { /* 错误已提示 */ } finally { dialog.saving = false }
}
async function resetPwd(row) {
  try {
    await ElMessageBox.confirm(`确定重置用户「${row.username}」的密码吗？密码将重置为默认密码 88888888，重置后该用户须重新登录。`, '重置密码', { type: 'warning' })
  } catch (e) { return }
  await api.post(`/users/${row.id}/reset-password/`, {})
  ElMessage.success('密码已重置为 88888888')
}
async function toggleStatus(row) {
  const target = row.status === 'active' ? 'disabled' : 'active'
  try {
    await ElMessageBox.confirm(`确定${target === 'disabled' ? '禁用' : '启用'}用户「${row.username}」吗？${target === 'disabled' ? '禁用后其会话立即失效。' : ''}`, '提示', { type: 'warning' })
  } catch (e) { return }
  await api.post(`/users/${row.id}/status/`, { status: target })
  ElMessage.success('操作成功')
  load()
}
async function removeUser(row) {
  try {
    await ElMessageBox.confirm(`确定删除用户「${row.username}」吗？删除后不可登录，历史数据保留。`, '删除用户', { type: 'warning' })
  } catch (e) { return }
  await api.del(`/users/${row.id}/`)
  ElMessage.success('已删除')
  load()
}

function openImport() { imp.visible = true; imp.file = null; imp.result = null; imp.mode = 'skip' }
async function submitImport() {
  if (!imp.file) { ElMessage.warning('请先选择文件'); return }
  imp.loading = true
  try {
    const fd = new FormData()
    fd.append('file', imp.file)
    fd.append('mode', imp.mode)
    imp.result = await api.upload('/users/import/', fd)
    load()
  } catch (e) { /* 已提示 */ } finally { imp.loading = false }
}
function downloadTemplate() {
  api.download('/users/template/', null, '用户导入模板.csv')
}
onMounted(async () => {
  load()
  try { roles.value = await api.get('/roles/', null, { silent: true }) } catch (e) { roles.value = [] }
})
</script>

<style scoped>
</style>
