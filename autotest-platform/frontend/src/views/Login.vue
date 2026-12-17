<template>
  <div class="login-wrap">
    <div class="login-shell">
      <div class="side">
        <div class="side-brand">
          <span class="logo">AT</span>
          <span class="brand-text">自动化测试平台<em>AUTO TEST PLATFORM</em></span>
        </div>
        <div class="side-main">
          <h2>让每一次回归测试<br />都自动、可信、可追溯</h2>
          <p>面向 Web 应用的页面对象化测试平台，从用例编排到执行报告一站式闭环。</p>
          <ul class="features">
            <li><el-icon><CircleCheck /></el-icon>POM 页面对象与版本管理</li>
            <li><el-icon><CircleCheck /></el-icon>用例、套件、计划灵活编排</li>
            <li><el-icon><CircleCheck /></el-icon>Selenium 执行引擎稳定驱动</li>
            <li><el-icon><CircleCheck /></el-icon>报告导出、分享与对比分析</li>
          </ul>
        </div>
        <div class="side-foot">自动化测试平台 · 操作全程留痕审计</div>
      </div>

      <div class="form-panel">
        <div class="form-head">
          <h1>欢迎登录</h1>
          <p>请使用平台账号登录，进入测试工作台</p>
        </div>
        <el-form :model="form" label-position="top" @keyup.enter="submit">
          <el-form-item label="用户名">
            <el-input v-model="form.username" placeholder="请输入用户名" size="large" autocomplete="username">
              <template #prefix><el-icon><User /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="form.password" type="password" placeholder="请输入密码" size="large" show-password autocomplete="current-password">
              <template #prefix><el-icon><Lock /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item v-if="captcha.enabled" label="验证码">
            <div class="captcha-row">
              <el-input v-model="form.captcha_code" placeholder="请输入右侧验证码" size="large" maxlength="4">
                <template #prefix><el-icon><Key /></el-icon></template>
              </el-input>
              <img v-if="captcha.image" :src="captcha.image" class="captcha-img" title="点击刷新验证码" @click="loadCaptcha" />
              <el-button v-else size="large" @click="loadCaptcha">获取验证码</el-button>
            </div>
          </el-form-item>
          <el-button type="primary" size="large" class="submit-btn" :loading="loading" @click="submit">登 录</el-button>
        </el-form>
        <div class="hint">登录即表示遵守平台使用规范，操作全程留痕审计。</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { setSession } from '../store'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const form = reactive({ username: '', password: '', captcha_id: '', captcha_code: '' })
const captcha = reactive({ enabled: true, image: '' })

async function loadCaptcha() {
  try {
    const data = await api.get('/auth/captcha', null, { silent: true })
    captcha.enabled = data.enabled !== false
    captcha.image = data.image
    form.captcha_id = data.captcha_id
    form.captcha_code = ''
  } catch (e) { /* 忽略验证码加载失败 */ }
}

async function submit() {
  if (!form.username || !form.password) { ElMessage.warning('请输入用户名和密码'); return }
  if (captcha.enabled && !form.captcha_code) { ElMessage.warning('请输入验证码'); return }
  loading.value = true
  try {
    const data = await api.post('/auth/login', { ...form })
    setSession(data)
    ElMessage.success('登录成功')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/dashboard'
    router.replace(redirect || '/dashboard')
  } catch (e) {
    if (captcha.enabled) loadCaptcha()
  } finally {
    loading.value = false
  }
}

onMounted(loadCaptcha)
</script>

<style scoped>
.login-wrap {
  position: relative; height: 100%; display: flex; align-items: center; justify-content: center; padding: 24px;
  background:
    radial-gradient(900px 480px at 12% 8%, rgba(37, 99, 235, .35) 0%, transparent 60%),
    radial-gradient(760px 420px at 92% 92%, rgba(14, 165, 233, .22) 0%, transparent 60%),
    linear-gradient(140deg, #081221 0%, #0d1c33 48%, #10284a 100%);
  overflow: hidden;
}
.login-wrap::before {
  content: ''; position: absolute; inset: 0; pointer-events: none; opacity: .5;
  background-image:
    linear-gradient(rgba(148, 179, 224, .06) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 179, 224, .06) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(ellipse at center, #000 20%, transparent 78%);
}
.login-shell {
  position: relative; display: flex; width: 920px; max-width: 100%; min-height: 540px;
  background: #fff; border-radius: 20px; overflow: hidden;
  box-shadow: 0 40px 90px -24px rgba(2, 10, 24, .65), 0 0 0 1px rgba(255, 255, 255, .06);
}
.side {
  position: relative; width: 45%; flex: none; padding: 36px 36px 28px;
  display: flex; flex-direction: column; color: #e6eefc;
  background:
    radial-gradient(360px 260px at 110% -10%, rgba(56, 189, 248, .4) 0%, transparent 65%),
    radial-gradient(320px 260px at -10% 110%, rgba(59, 130, 246, .35) 0%, transparent 60%),
    linear-gradient(160deg, #0f2546 0%, #143a76 55%, #1d4ed8 130%);
  overflow: hidden;
}
.side::after {
  content: ''; position: absolute; right: -70px; bottom: -90px; width: 260px; height: 260px;
  border-radius: 50%; border: 1px solid rgba(255, 255, 255, .14);
  box-shadow: 0 0 0 34px rgba(255, 255, 255, .045), 0 0 0 70px rgba(255, 255, 255, .025);
}
.side-brand { display: flex; align-items: center; gap: 12px; position: relative; z-index: 1; }
.logo {
  width: 40px; height: 40px; border-radius: 11px; display: inline-flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, #7dd3fc 0%, #3b82f6 50%, #2563eb 100%);
  color: #fff; font-weight: 700; font-size: 16px; letter-spacing: .5px;
  box-shadow: 0 8px 20px -4px rgba(37, 99, 235, .7);
}
.brand-text { display: flex; flex-direction: column; font-size: 15px; font-weight: 600; letter-spacing: .5px; line-height: 1.3; }
.brand-text em { font-style: normal; font-weight: 400; font-size: 9.5px; letter-spacing: 1.4px; color: rgba(200, 220, 248, .6); }
.side-main { flex: 1; display: flex; flex-direction: column; justify-content: center; position: relative; z-index: 1; padding: 26px 0; }
.side-main h2 { margin: 0 0 12px; font-size: 25px; line-height: 1.5; font-weight: 600; letter-spacing: .5px; color: #fff; }
.side-main p { margin: 0 0 22px; font-size: 13px; line-height: 1.8; color: rgba(206, 222, 246, .78); }
.features { list-style: none; margin: 0; padding: 0; display: grid; gap: 11px; }
.features li { display: flex; align-items: center; gap: 9px; font-size: 13px; color: rgba(226, 236, 250, .92); }
.features li .el-icon { color: #7dd3fc; font-size: 16px; }
.side-foot { position: relative; z-index: 1; font-size: 11.5px; color: rgba(180, 200, 230, .5); letter-spacing: .3px; }

.form-panel { flex: 1; padding: 48px 48px 32px; display: flex; flex-direction: column; justify-content: center; }
.form-head { margin-bottom: 24px; }
.form-head h1 { margin: 0; font-size: 24px; font-weight: 700; color: var(--ink-900); letter-spacing: .5px; }
.form-head p { margin: 8px 0 0; font-size: 13px; color: var(--ink-400); }
.form-panel :deep(.el-form-item) { margin-bottom: 18px; }
.form-panel :deep(.el-form-item__label) { color: var(--ink-600); font-weight: 500; font-size: 13px; padding-bottom: 5px; }
.form-panel :deep(.el-input__wrapper) { padding: 1px 12px; border-radius: 10px; }
.form-panel :deep(.el-input__prefix) { color: var(--ink-400); }
.captcha-row { display: flex; gap: 10px; width: 100%; align-items: center; }
.captcha-img { height: 42px; border-radius: 8px; border: 1px solid var(--line); cursor: pointer; flex: none; }
.submit-btn {
  width: 100%; height: 44px; margin-top: 6px; border-radius: 10px; font-size: 15px; letter-spacing: 4px;
  background: linear-gradient(135deg, #3b82f6 0%, #2563eb 55%, #1d4ed8 100%); border: none;
  box-shadow: 0 10px 20px -8px rgba(37, 99, 235, .65);
}
.submit-btn:hover { background: linear-gradient(135deg, #4b8ef7 0%, #2563eb 55%, #1d4ed8 100%); }
.hint { margin-top: 18px; color: var(--ink-400); font-size: 12px; text-align: center; }

@media (max-width: 860px) {
  .side { display: none; }
  .login-shell { width: 420px; min-height: auto; }
  .form-panel { padding: 36px 28px 26px; }
}
</style>
