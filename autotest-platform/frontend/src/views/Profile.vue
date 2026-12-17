<template>
  <div class="page">
    <div class="page-head"><h2>个人中心</h2></div>
    <div class="profile-grid">
      <div class="page-card">
        <div class="section-title" style="margin-top:0">基本资料</div>
        <el-form :model="info" label-width="90px" style="max-width: 460px">
          <el-form-item label="用户名"><el-input :model-value="store.user?.username" disabled /></el-form-item>
          <el-form-item label="角色"><el-tag v-for="r in store.user?.roles || []" :key="r.code" size="small" style="margin-right:4px">{{ r.name }}</el-tag></el-form-item>
          <el-form-item label="姓名" required><el-input v-model="info.name" /></el-form-item>
          <el-form-item label="邮箱" required><el-input v-model="info.email" placeholder="必填，用于接收任务通知" /></el-form-item>
          <el-form-item label="部门"><el-input v-model="info.department" /></el-form-item>
          <el-form-item label="联系方式"><el-input v-model="info.phone" /></el-form-item>
          <el-form-item><el-button type="primary" :loading="savingInfo" @click="saveInfo">保存资料</el-button></el-form-item>
        </el-form>
      </div>
      <div class="page-card">
        <div class="section-title" style="margin-top:0">修改密码</div>
        <el-form :model="pwd" label-width="90px" style="max-width: 420px">
          <el-form-item label="原密码"><el-input v-model="pwd.old_password" type="password" show-password /></el-form-item>
          <el-form-item label="新密码"><el-input v-model="pwd.new_password" type="password" show-password placeholder="至少 8 位，包含字母和数字" /></el-form-item>
          <el-form-item label="确认新密码"><el-input v-model="pwd.confirm" type="password" show-password /></el-form-item>
          <el-form-item><el-button type="primary" :loading="savingPwd" @click="changePwd">修改密码</el-button></el-form-item>
        </el-form>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { store, loadMe } from '../store'

const info = reactive({ name: '', email: '', department: '', phone: '' })
const pwd = reactive({ old_password: '', new_password: '', confirm: '' })
const savingInfo = ref(false)
const savingPwd = ref(false)

onMounted(() => {
  const u = store.user || {}
  Object.assign(info, { name: u.name || '', email: u.email || '', department: u.department || '', phone: u.phone || '' })
})

async function saveInfo() {
  if (!info.name.trim()) { ElMessage.warning('姓名不能为空'); return }
  if (!info.email.trim()) { ElMessage.warning('邮箱不能为空'); return }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(info.email.trim())) { ElMessage.warning('邮箱格式不正确'); return }
  savingInfo.value = true
  try {
    await api.put('/auth/profile', { ...info })
    await loadMe()
    ElMessage.success('资料已保存')
  } catch (e) { /* ignore */ } finally { savingInfo.value = false }
}

async function changePwd() {
  if (!pwd.old_password || !pwd.new_password) { ElMessage.warning('请填写原密码和新密码'); return }
  if (pwd.new_password !== pwd.confirm) { ElMessage.warning('两次输入的新密码不一致'); return }
  savingPwd.value = true
  try {
    await api.post('/auth/change-password', { old_password: pwd.old_password, new_password: pwd.new_password })
    ElMessage.success('密码修改成功')
    Object.assign(pwd, { old_password: '', new_password: '', confirm: '' })
  } catch (e) { /* ignore */ } finally { savingPwd.value = false }
}
</script>

<style scoped>
.profile-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
</style>
