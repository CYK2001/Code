<template>
  <div>
    <div class="toolbar" v-if="isManager">
      <el-select v-model="selectedUsername" filterable remote clearable :remote-method="searchUsers" :loading="searching"
                 placeholder="输入姓名" style="width: 260px" popper-append-to-body>
        <el-option v-for="u in userOptions" :key="u.username" :label="u.name || u.username" :value="u.username"
                   :disabled="!!u.joined">
          <div style="display:flex;justify-content:space-between;gap:12px;line-height:1.4">
            <span><b :style="u.joined ? 'color:#999' : ''">{{ u.name || u.username }}</b><span v-if="u.name" class="muted">（{{ u.username }}）</span></span>
            <span class="muted" style="font-size:12px">{{ u.joined ? '已加入' : u.department }}</span>
          </div>
        </el-option>
      </el-select>
      <el-select v-model="projectRole" style="width: 140px">
        <el-option label="项目管理员" value="manager" /><el-option label="测试工程师" value="tester" /><el-option label="只读访客" value="guest" />
      </el-select>
      <el-button type="primary" :loading="adding" @click="addMember">添加成员</el-button>
    </div>
    <el-table border :data="pagedList" v-loading="loading" size="small">
      <el-table-column label="姓名" min-width="110">
        <template #default="{ row }">{{ displayName(row) }}</template>
      </el-table-column>
      <el-table-column prop="department" label="部门" min-width="120" />
      <el-table-column prop="email" label="邮箱" min-width="180" show-overflow-tooltip />
      <el-table-column label="项目角色" width="180">
        <template #default="{ row }">
          <el-select v-if="canEdit" v-model="row.project_role" size="small" style="width: 140px"
                     @change="(v) => changeRole(row, v)">
            <el-option label="项目管理员" value="manager" />
            <el-option label="测试工程师" value="tester" :disabled="row.project_role === 'manager'" />
            <el-option label="只读访客" value="guest" :disabled="row.project_role === 'manager'" />
          </el-select>
          <el-tag v-else size="small">{{ roleLabel(row.project_role) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="加入时间" width="150"><template #default="{ row }">{{ fmt(row.joined_at) }}</template></el-table-column>
      <el-table-column label="操作" width="90" v-if="canEdit">
        <template #default="{ row }">
          <span class="link danger" v-if="row.project_role !== 'manager'" @click="remove(row)">移除</span>
          <span v-else class="muted" style="font-size:12px">—</span>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">暂无成员</div></template>
    </el-table>
    <div class="pager">
      <el-pagination background layout="total, prev, pager, next" :total="list.length" v-model:current-page="pageNo" :page-size="10" />
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'
import { isProjManager } from '../../store'

const props = defineProps({ project: { type: Object, required: true } })
const emit = defineEmits(['refresh'])
const list = ref([])
const pageNo = ref(1)
const pagedList = computed(() => { const m = Math.max(1, Math.ceil(list.value.length / 10)); const p = Math.min(pageNo.value, m); return list.value.slice((p - 1) * 10, p * 10) })
const loading = ref(false)
const adding = ref(false)
const selectedUsername = ref('')
const userOptions = ref([])
const searching = ref(false)
const projectRole = ref('tester')
const canEdit = computed(() => isProjManager(props.project))
// 只有项目管理员（系统管理员 / 项目负责人 / 本项目 manager 角色）才显示添加成员入口
const isManager = computed(() => isProjManager(props.project))

async function searchUsers(kw) {
  const k = (kw || '').trim()
  if (!k) { userOptions.value = []; return }
  searching.value = true
  try {
    const data = await api.get(`/projects/${props.project.id}/member-suggest/`, { q: k })
    // 展示以姓名为主（姓名为空回退用户名），选中值为真实用户名
    userOptions.value = data.map((u) => ({ ...u, label: u.name || u.username }))
  } catch (e) { userOptions.value = [] } finally { searching.value = false }
}

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 16) : '' }
function displayName(row) { return row.name || row.username }
function roleLabel(r) { return { manager: '项目管理员', tester: '测试工程师', guest: '只读访客' }[r] || r }

async function load() {
  loading.value = true
  try {
    list.value = await api.get(`/projects/${props.project.id}/members/`)
    // 记录原始角色：下拉 v-model 会先改 row.project_role 再触发 change，确认转交需以原始角色判断
    list.value.forEach((m) => { m._origin = m.project_role })
  } finally { loading.value = false }
}
async function addMember() {
  // 必须从下拉中选中真实用户（selectedUsername 有值）才会添加，否则静默不处理
  const uname = selectedUsername.value
  if (!uname || adding.value) return
  if (projectRole.value === 'manager') {
    try {
      await ElMessageBox.confirm(
        `将「${uname}」设置为项目管理员即代表转交管理员身份，您将变为只读访客。确认转交吗？`,
        '转交项目管理员', { type: 'warning', confirmButtonText: '确认转交' })
    } catch (e) { return }
  }
  adding.value = true
  try {
    await api.post(`/projects/${props.project.id}/members/`, { username: uname, project_role: projectRole.value })
    ElMessage.success(projectRole.value === 'manager' ? '管理员已转交' : '成员已添加')
    selectedUsername.value = ''
    userOptions.value = []
    projectRole.value = 'tester'
    load(); emit('refresh')
  } catch (e) { /* ignore */ } finally { adding.value = false }
}
async function changeRole(row, role) {
  // 任何角色调整都先弹确认框；以 _origin（加载时的原始角色）判断，避免 v-model 提前改值导致漏提示
  if (role === row._origin) { load(); return }
  const isTransfer = role === 'manager' && row._origin !== 'manager'
  const msg = isTransfer
    ? `将「${displayName(row)}」设置为项目管理员即代表转交管理员身份，您将变为只读访客。确认转交吗？`
    : `确认将「${displayName(row)}」的项目角色由「${roleLabel(row._origin)}」调整为「${roleLabel(role)}」吗？`
  try {
    await ElMessageBox.confirm(msg, isTransfer ? '转交项目管理员' : '调整项目角色',
      { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' })
  } catch (e) { load(); return }
  try {
    await api.put(`/projects/${props.project.id}/members/${row.id}/`, { project_role: role })
    ElMessage.success(isTransfer ? '管理员已转交' : '角色已调整')
    load(); emit('refresh')
  } catch (e) { load() }
}
async function remove(row) {
  try { await ElMessageBox.confirm(`确定将「${displayName(row)}」移出项目吗？`, '移除成员', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/projects/${props.project.id}/members/${row.id}/`)
    ElMessage.success('已移除')
    load(); emit('refresh')
  } catch (e) { /* ignore */ }
}
onMounted(load)
watch(() => props.project.id, load)
</script>
