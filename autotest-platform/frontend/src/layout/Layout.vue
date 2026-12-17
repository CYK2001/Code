<template>
  <el-container class="layout">
    <el-aside width="224px" class="aside">
      <div class="logo" @click="$router.push('/dashboard')">
        <span class="logo-badge">AT</span>
        <span class="logo-text">
          <b>自动化测试平台</b>
          <em>AUTO TEST PLATFORM</em>
        </span>
      </div>
      <el-menu :default-active="activeMenu" router class="menu">
        <template v-for="m in store.menus" :key="m.code">
          <el-sub-menu v-if="m.children && m.children.length" :index="m.code">
            <template #title>
              <el-icon><component :is="m.icon || 'Folder'" /></el-icon>
              <span>{{ m.name }}</span>
            </template>
            <el-menu-item v-for="c in m.children" :key="c.code" :index="c.route">
              <span>{{ c.name }}</span>
            </el-menu-item>
          </el-sub-menu>
          <el-menu-item v-else :index="m.route || '/' + m.code">
            <el-icon><component :is="m.icon || 'Menu'" /></el-icon>
            <template #title>{{ m.name }}</template>
          </el-menu-item>
        </template>
      </el-menu>
      <div class="aside-foot">AutoTest Platform · v1.2</div>
    </el-aside>
    <el-container class="right">
      <el-header class="header">
        <el-breadcrumb separator="/">
          <el-breadcrumb-item :to="{ path: '/dashboard' }">首页</el-breadcrumb-item>
          <el-breadcrumb-item v-if="groupName && groupName !== pageTitle">{{ groupName }}</el-breadcrumb-item>
          <el-breadcrumb-item>{{ pageTitle }}</el-breadcrumb-item>
        </el-breadcrumb>
        <div class="header-right">
          <el-dropdown trigger="click" @command="onCommand">
            <span class="user-chip">
              <span class="avatar">{{ (store.user?.name || store.user?.username || '?').slice(0, 1) }}</span>
              <span class="user-meta">
                <b>{{ store.user?.name || store.user?.username }}</b>
                <em v-if="roleNames">{{ roleNames }}</em>
              </span>
              <el-icon class="arrow"><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { store, logout } from '../store'

const route = useRoute()
const router = useRouter()

const activeMenu = computed(() => {
  const p = route.path
  if (p.startsWith('/projects/')) return '/projects'
  return p
})

const groupName = computed(() => {
  const p = route.path
  if (p.startsWith('/system')) return '系统管理'
  if (p.startsWith('/projects')) return '项目管理'
  if (p.startsWith('/profile')) return '个人中心'
  return ''
})
const pageTitle = computed(() => route.meta.title || '工作台')
const roleNames = computed(() => (store.user?.roles || []).map((r) => r.name).join(' / '))

async function onCommand(cmd) {
  if (cmd === 'profile') { router.push('/profile'); return }
  if (cmd === 'logout') {
    try {
      await ElMessageBox.confirm('确定退出登录吗？', '提示', { type: 'warning' })
    } catch (e) { return }
    await logout()
    router.replace('/login')
  }
}
</script>

<style scoped>
.layout { height: 100%; }
.aside {
  display: flex; flex-direction: column; overflow: hidden;
  background:
    radial-gradient(120% 50% at 0% 0%, rgba(37, 99, 235, .38) 0%, rgba(37, 99, 235, 0) 60%),
    linear-gradient(180deg, #0b1729 0%, #0f1f36 55%, #0c1a2e 100%);
  box-shadow: 2px 0 12px rgba(15, 23, 42, .12);
  z-index: 2;
}
.logo {
  height: 64px; flex: none; display: flex; align-items: center; gap: 10px;
  padding: 0 18px; cursor: pointer; border-bottom: 1px solid rgba(255, 255, 255, .07);
}
.logo-badge {
  width: 34px; height: 34px; border-radius: 9px; flex: none;
  background: linear-gradient(135deg, #60a5fa 0%, #2563eb 55%, #1d4ed8 100%);
  color: #fff; font-weight: 700; font-size: 14px; letter-spacing: .5px;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 4px 12px rgba(37, 99, 235, .45);
}
.logo-text { display: flex; flex-direction: column; line-height: 1.25; overflow: hidden; }
.logo-text b { color: #fff; font-weight: 600; font-size: 14.5px; letter-spacing: .5px; white-space: nowrap; }
.logo-text em { color: rgba(190, 208, 232, .55); font-style: normal; font-size: 9px; letter-spacing: 1.2px; white-space: nowrap; }
.menu {
  flex: 1; border-right: none; overflow-y: auto; overflow-x: hidden; padding: 10px 0;
  --el-menu-bg-color: transparent;
  --el-menu-hover-bg-color: rgba(255, 255, 255, .06);
  --el-menu-text-color: #a8b6cc;
  --el-menu-active-color: #ffffff;
  --el-menu-item-height: 42px;
  --el-menu-sub-item-height: 38px;
}
.menu :deep(.el-menu-item), .menu :deep(.el-sub-menu__title) {
  margin: 2px 10px; border-radius: 8px; height: 42px; line-height: 42px;
  transition: background .18s ease, color .18s ease;
}
.menu :deep(.el-menu-item:hover), .menu :deep(.el-sub-menu__title:hover) { background: rgba(255, 255, 255, .07); color: #e6edf8; }
.menu :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, #2563eb 0%, #3b82f6 100%) !important;
  color: #fff; font-weight: 600; box-shadow: 0 6px 14px -6px rgba(37, 99, 235, .65);
}
.menu :deep(.el-sub-menu .el-menu-item) {
  height: 38px; line-height: 38px; min-width: 0; font-size: 13.5px; color: #93a4bd;
}
.menu :deep(.el-sub-menu .el-menu-item.is-active) { color: #fff; }
.menu :deep(.el-sub-menu__icon-arrow) { color: rgba(255, 255, 255, .4); }
.aside-foot {
  flex: none; padding: 14px 18px 16px; color: rgba(168, 182, 204, .45); font-size: 11px;
  border-top: 1px solid rgba(255, 255, 255, .06); line-height: 1.5;
}
.right { min-width: 0; background: var(--bg); }
.header {
  height: 60px; flex: none; display: flex; align-items: center; justify-content: space-between;
  padding: 0 24px; background: rgba(255, 255, 255, .86); backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line); position: relative; z-index: 1;
}
.header :deep(.el-breadcrumb__inner) { color: var(--ink-500); font-weight: 500; font-size: 13px; }
.header :deep(.el-breadcrumb__item:last-child .el-breadcrumb__inner) { color: var(--ink-900); font-weight: 600; }
.header :deep(.el-breadcrumb__inner.is-link:hover) { color: var(--brand-500); }
.header-right { display: flex; align-items: center; gap: 12px; }
.user-chip {
  display: inline-flex; align-items: center; gap: 9px; cursor: pointer; padding: 4px 8px 4px 4px;
  border-radius: 22px; transition: background .15s;
}
.user-chip:hover { background: #f1f5fb; }
.avatar {
  width: 34px; height: 34px; border-radius: 50%; flex: none;
  background: linear-gradient(135deg, #60a5fa, #2563eb); color: #fff;
  display: inline-flex; align-items: center; justify-content: center; font-size: 14px; font-weight: 600;
  box-shadow: 0 3px 8px rgba(37, 99, 235, .3);
}
.user-meta { display: flex; flex-direction: column; line-height: 1.25; }
.user-meta b { font-size: 13px; font-weight: 600; color: var(--ink-800); }
.user-meta em { font-style: normal; font-size: 11px; color: var(--ink-400); max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.arrow { color: var(--ink-400); font-size: 12px; }
.main { padding: 0; overflow: auto; background: var(--bg); }
</style>
