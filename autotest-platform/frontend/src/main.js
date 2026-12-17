import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'

import App from './App.vue'
import router from './router'
import { hasPerm } from './store'
import './style.css'

const app = createApp(App)

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

// 按钮级权限指令：v-perm="'system:user:create'"，无权限时移除元素
app.directive('perm', {
  mounted(el, binding) {
    if (binding.value && !hasPerm(binding.value)) {
      el.parentNode && el.parentNode.removeChild(el)
    }
  },
})

app.use(ElementPlus, { locale: zhCn })
app.use(router)
app.mount('#app')
