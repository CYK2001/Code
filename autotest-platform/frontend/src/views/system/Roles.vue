<template>
  <div class="page">
    <div class="page-head">
      <h2>角色与权限</h2>
      <el-button type="primary" v-perm="'system:role:edit'" @click="openCreate">新增角色</el-button>
    </div>
    <div class="page-card">
      <el-table border :data="pagedList" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="56" />
        <el-table-column prop="code" label="角色编码" min-width="110" />
        <el-table-column prop="name" label="角色名称" min-width="120" />
        <el-table-column prop="description" label="说明" min-width="180" show-overflow-tooltip />
        <el-table-column label="数据范围" width="100">
          <template #default="{ row }">
            <el-tag :type="row.data_scope === 'ALL' ? 'warning' : 'info'" size="small">{{ row.data_scope === 'ALL' ? '全部数据' : '仅参与项目' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="72">
          <template #default="{ row }"><el-tag :type="row.is_builtin ? '' : 'success'" size="small">{{ row.is_builtin ? '内置' : '自定义' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="permission_count" label="权限点数" width="84" />
        <el-table-column prop="user_count" label="用户数" width="68" />
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <span class="link" v-perm="'system:role:grant'" @click="openGrant(row)">授权</span>
            <span class="link" style="margin-left:8px" v-perm="'system:role:edit'" @click="openEdit(row)">编辑</span>
            <span class="link" style="margin-left:8px" v-perm="'system:role:edit'" @click="openCopy(row)">复制</span>
            <span class="link danger" style="margin-left:8px" v-perm="'system:role:edit'" @click="removeRole(row)">删除</span>
          </template>
        </el-table-column>
      </el-table>
    <div class="pager">
      <el-pagination background layout="total, prev, pager, next" :total="list.length" v-model:current-page="pageNo" :page-size="10" />
    </div>
    </div>

    <!-- 授权 -->
    <el-dialog v-model="grant.visible" :title="`角色授权：${grant.roleName}`" width="560px">
      <div class="toolbar" style="margin-bottom:6px">
        <span class="muted">勾选菜单将同时勾选其全部操作权限；取消勾选菜单会同时取消其下操作权限。共 {{ permTotal }} 个权限点。</span>
      </div>
      <div style="border:1px solid #e4e7ed;border-radius:6px;padding:8px;max-height:56vh;overflow:auto">
        <el-tree ref="treeRef" :data="permTree" show-checkbox node-key="code" default-expand-all
                 :props="{ label: 'name', children: 'children' }" :check-strictly="false">
          <template #default="{ data }">
            <span>
              {{ data.name }}
              <span class="muted" style="margin-left:4px">{{ data.code }}</span>
              <el-tag v-if="data.type === 'action'" size="small" type="info" style="margin-left:4px;height:18px;line-height:18px">操作</el-tag>
            </span>
          </template>
        </el-tree>
      </div>
      <template #footer>
        <el-button @click="grant.visible = false">取消</el-button>
        <el-button type="primary" :loading="grant.saving" @click="saveGrant">保存授权</el-button>
      </template>
    </el-dialog>

    <!-- 新增/编辑 -->
    <el-dialog v-model="dlg.visible" :title="dlg.id ? '编辑角色' : '新增角色'" width="480px" destroy-on-close>
      <el-form :model="form" label-width="90px">
        <el-form-item label="角色编码" required><el-input v-model="form.code" :disabled="!!dlg.id" placeholder="如 qa_lead" /></el-form-item>
        <el-form-item label="角色名称" required><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="数据范围">
          <el-radio-group v-model="form.data_scope">
            <el-radio value="PROJECT">仅参与项目</el-radio>
            <el-radio value="ALL">全部数据</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="saveRole">确定</el-button>
      </template>
    </el-dialog>

    <!-- 复制 -->
    <el-dialog v-model="copy.visible" :title="`复制角色：${copy.source}`" width="440px">
      <el-form label-width="86px">
        <el-form-item label="新编码" required><el-input v-model="copy.code" /></el-form-item>
        <el-form-item label="新名称" required><el-input v-model="copy.name" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="copy.visible = false">取消</el-button>
        <el-button type="primary" :loading="copy.saving" @click="saveCopy">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const loading = ref(false)
const list = ref([])
const pageNo = ref(1)
const pagedList = computed(() => { const m = Math.max(1, Math.ceil(list.value.length / 10)); const p = Math.min(pageNo.value, m); return list.value.slice((p - 1) * 10, p * 10) })
const permTree = ref([])
const permTotal = ref(0)
const treeRef = ref(null)

const grant = reactive({ visible: false, roleId: null, roleName: '', saving: false })
const dlg = reactive({ visible: false, id: null, saving: false })
const form = reactive({ code: '', name: '', description: '', data_scope: 'PROJECT' })
const copy = reactive({ visible: false, sourceId: null, source: '', code: '', name: '', saving: false })

function countPerms(nodes) {
  let n = 0
  for (const x of nodes || []) n += 1 + countPerms(x.children)
  return n
}

async function load() {
  loading.value = true
  try { list.value = await api.get('/roles/') } finally { loading.value = false }
}

function openCreate() {
  dlg.id = null
  Object.assign(form, { code: '', name: '', description: '', data_scope: 'PROJECT' })
  dlg.visible = true
}
function openEdit(row) {
  dlg.id = row.id
  Object.assign(form, { code: row.code, name: row.name, description: row.description, data_scope: row.data_scope })
  dlg.visible = true
}
async function saveRole() {
  dlg.saving = true
  try {
    if (dlg.id) {
      await api.put(`/roles/${dlg.id}/`, { name: form.name, description: form.description, data_scope: form.data_scope })
      ElMessage.success('保存成功')
    } else {
      await api.post('/roles/', { ...form, permission_codes: [] })
      ElMessage.success('新增成功')
    }
    dlg.visible = false
    load()
  } catch (e) { /* ignore */ } finally { dlg.saving = false }
}

function openCopy(row) {
  copy.sourceId = row.id; copy.source = row.name; copy.code = row.code + '_copy'; copy.name = row.name + '副本'
  copy.visible = true
}
async function saveCopy() {
  copy.saving = true
  try {
    await api.post(`/roles/${copy.sourceId}/copy/`, { code: copy.code, name: copy.name })
    ElMessage.success('复制成功')
    copy.visible = false
    load()
  } catch (e) { /* ignore */ } finally { copy.saving = false }
}

async function removeRole(row) {
  try { await ElMessageBox.confirm(`确定删除角色「${row.name}」吗？`, '提示', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/roles/${row.id}/`)
    ElMessage.success('已删除')
    load()
  } catch (e) { /* ignore */ }
}

async function openGrant(row) {
  grant.roleId = row.id
  grant.roleName = row.name
  grant.visible = true
  if (!permTree.value.length) {
    permTree.value = await api.get('/permissions/tree')
    permTotal.value = countPerms(permTree.value)
  }
  await nextTick()
  treeRef.value.setCheckedKeys(row.permission_codes || [])
}
async function saveGrant() {
  const checked = treeRef.value.getCheckedKeys()
  const half = treeRef.value.getHalfCheckedKeys()
  const codes = Array.from(new Set([...checked, ...half]))
  grant.saving = true
  try {
    await api.put(`/roles/${grant.roleId}/permissions/`, { codes })
    ElMessage.success('授权已保存，受影响用户将在下一次请求时按新权限校验')
    grant.visible = false
    load()
  } catch (e) { /* ignore */ } finally { grant.saving = false }
}

onMounted(load)
</script>
