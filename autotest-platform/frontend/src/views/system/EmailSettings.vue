<template>
  <div class="page">
    <el-card shadow="never">
      <template #header>
        <div style="display:flex;align-items:center;justify-content:space-between">
          <span style="font-weight:600">邮件发送设置（SMTP）</span>
          <el-button size="small" @click="load">刷新</el-button>
        </div>
      </template>
      <el-alert type="info" :closable="false" style="margin-bottom:14px"
                title="配置平台发件邮箱，用于任务完成 / 异常的邮件通知。此处配置优先于 backend/.env 中的 EMAIL_* 配置；SMTP 密码一般为邮箱服务的「授权码」而非登录密码。" />
      <el-form label-width="120px" style="max-width:560px" v-loading="loading">
        <el-form-item label="SMTP 服务器">
          <el-input v-model="form.host" placeholder="如 smtp.qq.com / smtp.163.com" clearable />
        </el-form-item>
        <el-form-item label="端口">
          <el-input v-model="form.port" placeholder="SSL 常用 465，非加密 25" clearable style="width:200px" />
        </el-form-item>
        <el-form-item label="使用 SSL">
          <el-switch v-model="form.use_ssl" />
        </el-form-item>
        <el-form-item label="发件账号">
          <el-input v-model="form.user" placeholder="如 test@qq.com" clearable />
        </el-form-item>
        <el-form-item label="密码 / 授权码">
          <el-input v-model="form.password" type="password" show-password clearable
                    :placeholder="form.password_set ? '已设置，留空表示不修改' : '邮箱 SMTP 授权码'" />
        </el-form-item>
        <el-form-item label="发件人名称">
          <el-input v-model="form.from_name" placeholder="如：自动化测试平台（收件箱里显示的名字）" clearable />
        </el-form-item>
        <el-form-item label="默认发件人">
          <el-input v-model="form.from_email" placeholder="留空则使用发件账号" clearable />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="save">保存设置</el-button>
        </el-form-item>
      </el-form>

      <el-divider style="max-width:560px" />
      <div class="section-title" style="margin-top:0">发送测试邮件</div>
      <div style="display:flex;gap:8px;max-width:560px">
        <el-input v-model="testTo" placeholder="接收测试邮件的邮箱" clearable />
        <el-button :loading="testing" @click="sendTest">发送测试</el-button>
      </div>
      <div class="muted" style="margin-top:6px;font-size:12px">
        <template v-if="form.host">当前服务器：{{ form.host }}:{{ form.port }}（{{ form.use_ssl ? 'SSL' : '非SSL' }}）</template>
        <template v-else-if="form.fallback_env">当前未在页面配置，使用 backend/.env 中的 EMAIL_* 配置</template>
        <template v-else>尚未配置发件邮箱，邮件通知将无法发出</template>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../../api'

const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const testTo = ref('')
const form = reactive({ host: '', port: '', use_ssl: true, user: '', password: '', password_set: false, from_name: '', from_email: '', fallback_env: false })

async function load() {
  loading.value = true
  try {
    const d = await api.get('/system/email-settings')
    Object.assign(form, { ...d, password: '' })
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
async function save() {
  if (!form.host.trim()) { ElMessage.warning('请填写 SMTP 服务器地址'); return }
  saving.value = true
  try {
    const payload = { host: form.host.trim(), port: form.port.trim(), use_ssl: form.use_ssl,
                      user: form.user.trim(), from_name: form.from_name.trim(), from_email: form.from_email.trim() }
    if (form.password.trim()) payload.password = form.password.trim()
    await api.put('/system/email-settings', payload)
    ElMessage.success('邮件设置已保存')
    form.password = ''
    load()
  } catch (e) { /* ignore */ } finally { saving.value = false }
}
async function sendTest() {
  if (!testTo.value.trim()) { ElMessage.warning('请填写测试收件邮箱'); return }
  testing.value = true
  try {
    const d = await api.post('/system/email-settings', { to: testTo.value.trim() })
    ElMessage.success(d.message || '测试邮件已发送')
  } catch (e) { /* ignore */ } finally { testing.value = false }
}
onMounted(load)
</script>
