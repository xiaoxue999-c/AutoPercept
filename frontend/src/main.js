import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import { createPinia } from 'pinia'
import App from './App.vue'
import Login from './views/Login.vue'
import Chat from './views/Chat.vue'
import api from './utils/api'
import './styles/global.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: Login },
    { path: '/', name: 'chat', component: Chat, meta: { requiresAuth: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

/**
 * 启动时先用 /api/auth/me 验证 token 是否真有效。
 * 无效就清 localStorage，避免"假登录态"把用户误送到 / 后再 401 来回跳。
 */
async function validateStoredToken() {
  const token = localStorage.getItem('autopercept_token')
  if (!token) return false
  try {
    await api.get('/api/auth/me')
    return true
  } catch {
    localStorage.removeItem('autopercept_token')
    localStorage.removeItem('autopercept_user')
    return false
  }
}

// 首次路由前先验证
let tokenValid = null

router.beforeEach(async (to, from, next) => {
  // 只在第一次导航时验证一次，之后直接读 localStorage
  if (tokenValid === null) {
    tokenValid = await validateStoredToken()
  }

  const token = localStorage.getItem('autopercept_token')
  const loggedIn = !!token && tokenValid

  if (to.meta.requiresAuth && !loggedIn) {
    next('/login')
  } else if (to.path === '/login' && loggedIn) {
    next('/')
  } else {
    next()
  }
})

// 登录成功后让守卫直接放行
window.addEventListener('auth:login-ok', () => { tokenValid = true })
window.addEventListener('auth:logout', () => {
  tokenValid = false
  localStorage.removeItem('autopercept_token')
  localStorage.removeItem('autopercept_user')
})

const app = createApp(App)
app.use(router)
app.use(createPinia())
app.mount('#app')
