<template>
  <div>
    <div class="toolbar">
      <el-button type="primary" v-perm="'project:env'" @click="openCreate">新增环境</el-button>
      <span class="muted">环境包含被测系统地址、浏览器、无头模式、默认超时与登录凭据（密码加密存储、不回显）。</span>
    </div>
    <el-table border :data="pagedList" v-loading="loading" size="small">
      <el-table-column prop="name" label="环境名称" min-width="130" />
      <el-table-column prop="base_url" label="被测系统地址" min-width="220" show-overflow-tooltip />
      <el-table-column prop="browser" label="浏览器" width="90" />
      <el-table-column label="无头模式" width="86">
        <template #default="{ row }"><el-tag size="small" :type="row.headless ? 'success' : 'info'">{{ row.headless ? '是' : '否' }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="timeout" label="超时(秒)" width="84" />
      <el-table-column prop="username" label="登录账号" min-width="100" />
      <el-table-column label="登录密码" width="90">
        <template #default="{ row }">{{ row.has_password ? '已设置' : '未设置' }}</template>
      </el-table-column>
      <el-table-column label="默认" width="70">
        <template #default="{ row }"><el-tag v-if="row.is_default" type="warning" size="small">默认</el-tag></template>
      </el-table-column>
      <el-table-column label="操作" width="120" fixed="right">
        <template #default="{ row }">
          <span class="link" v-perm="'project:env'" @click="openEdit(row)">编辑</span>
          <span class="link danger" style="margin-left:8px" v-perm="'project:env'" @click="remove(row)">删除</span>
        </template>
      </el-table-column>
      <template #empty><div class="empty-tip">暂无测试环境，请先新增环境（被测系统地址如 http://127.0.0.1:8000/demo）</div></template>
    </el-table>
    <div class="pager">
      <el-pagination background layout="total, prev, pager, next" :total="list.length" v-model:current-page="pageNo" :page-size="10" />
    </div>

    <el-dialog v-model="dlg.visible" :title="dlg.id ? '编辑测试环境' : '新增测试环境'" width="520px" destroy-on-close>
      <el-form :model="form" label-width="110px">
        <el-form-item label="环境名称" required><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="被测系统地址" required><el-input v-model="form.base_url" placeholder="http://127.0.0.1:8000/demo" /></el-form-item>
        <el-form-item label="浏览器">
          <el-select v-model="form.browser" style="width: 160px">
            <el-option label="Edge" value="edge" /><el-option label="Chrome" value="chrome" /><el-option label="Firefox" value="firefox" />
          </el-select>
        </el-form-item>
        <el-form-item label="无头模式"><el-switch v-model="form.headless" /></el-form-item>
        <el-form-item label="默认超时(秒)"><el-input-number v-model="form.timeout" :min="1" :max="120" /></el-form-item>
        <el-form-item label="登录账号"><el-input v-model="form.username" placeholder="可选，用于探测/执行时登录" /></el-form-item>
        <el-form-item label="登录密码">
          <el-input v-model="form.password" type="password" show-password :placeholder="dlg.id ? '不修改请留空' : '可选'" />
        </el-form-item>
        <el-form-item label="设为默认"><el-switch v-model="form.is_default" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="save">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../api'

const props = defineProps({ project: { type: Object, required: true } })
const emit = defineEmits(['refresh'])
const list = ref([])
const pageNo = ref(1)
const pagedList = computed(() => { const m = Math.max(1, Math.ceil(list.value.length / 10)); const p = Math.min(pageNo.value, m); return list.value.slice((p - 1) * 10, p * 10) })
const loading = ref(false)
const dlg = reactive({ visible: false, id: null, saving: false })
const form = reactive({ name: '', base_url: '', browser: 'edge', headless: true, timeout: 10, username: '', password: '', is_default: false, description: '' })

async function load() {
  loading.value = true
  try { list.value = await api.get(`/projects/${props.project.id}/environments/`) } finally { loading.value = false }
}
function openCreate() {
  dlg.id = null
  Object.assign(form, { name: '', base_url: '', browser: 'edge', headless: true, timeout: 10, username: '', password: '', is_default: list.value.length === 0, description: '' })
  dlg.visible = true
}
function openEdit(row) {
  dlg.id = row.id
  Object.assign(form, { name: row.name, base_url: row.base_url, browser: row.browser, headless: row.headless, timeout: row.timeout, username: row.username, password: '', is_default: row.is_default, description: row.description })
  dlg.visible = true
}
async function save() {
  dlg.saving = true
  try {
    if (dlg.id) {
      await api.put(`/projects/${props.project.id}/environments/${dlg.id}/`, { ...form })
      ElMessage.success('保存成功')
    } else {
      await api.post(`/projects/${props.project.id}/environments/`, { ...form })
      ElMessage.success('新增成功')
    }
    dlg.visible = false
    load(); emit('refresh')
  } catch (e) { /* ignore */ } finally { dlg.saving = false }
}
async function remove(row) {
  try { await ElMessageBox.confirm(`确定删除环境「${row.name}」吗？`, '删除环境', { type: 'warning' }) } catch (e) { return }
  try {
    await api.del(`/projects/${props.project.id}/environments/${row.id}/`)
    ElMessage.success('已删除')
    load(); emit('refresh')
  } catch (e) { /* ignore */ }
}
onMounted(load)
watch(() => props.project.id, load)
</script>
