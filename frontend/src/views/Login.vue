<template>
  <div class="auth-wrapper">
    <div class="auth-card">
      <div class="auth-brand">
        <div class="auth-brand-logo">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="3" stroke="var(--primary)" stroke-width="2"/>
            <path d="M12 2v4M12 18v4M2 12h4M18 12h4M4.9 4.9l2.8 2.8M16.3 16.3l2.8 2.8M4.9 19.1l2.8-2.8M16.3 7.7l2.8-2.8" stroke="var(--primary)" stroke-width="2" stroke-linecap="round"/>
          </svg>
        </div>
        <h1>{{ isRegister ? '创建账号' : '欢迎回来' }}</h1>
        <p>{{ isRegister ? '注册后立即开始使用' : '登录 AutoPercept，开始智能分析之旅' }}</p>
      </div>

      <div v-if="error" class="auth-error">{{ error }}</div>

      <form @submit.prevent="submit" class="auth-form">
        <div class="form-group">
          <label>用户名</label>
          <input v-model="form.username" type="text" required autocomplete="username" :placeholder="isRegister ? '自定义用户名' : 'admin'" />
        </div>
        <div class="form-group">
          <label>密码</label>
          <input v-model="form.password" type="password" required autocomplete="current-password" :placeholder="isRegister ? '至少 6 位' : 'admin123'" />
        </div>
        <button type="submit" class="auth-btn" :disabled="loading">
          {{ loading ? '处理中...' : (isRegister ? '注 册' : '登 录') }}
        </button>
      </form>

      <div class="auth-switch">
        <span>{{ isRegister ? '已有账号？' : '还没有账号？' }}</span>
        <a href="#" @click.prevent="isRegister = !isRegister">
          {{ isRegister ? '立即登录' : '立即注册' }}
        </a>
      </div>

    </div>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()

const isRegister = ref(false)
const loading = ref(false)
const error = ref('')
const form = reactive({ username: 'admin', password: 'admin123' })

async function submit() {
  loading.value = true
  error.value = ''
  try {
    if (isRegister.value) {
      await auth.register(form.username.trim(), form.password)
    } else {
      await auth.login(form.username.trim(), form.password)
    }
    window.dispatchEvent(new CustomEvent('auth:login-ok'))
    router.push('/')
  } catch (e) {
    error.value = e.response?.data?.detail || '操作失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-wrapper {
  height: 100vh;
  display: flex; align-items: center; justify-content: center;
  padding: 20px;
}
.auth-card {
  width: 420px; max-width: 100%;
  background: var(--bg-panel);
  backdrop-filter: blur(24px) saturate(180%);
  border: 1px solid var(--border-glass);
  border-radius: var(--radius-lg);
  padding: 40px;
  box-shadow: var(--shadow-glow);
  animation: fadeInUp 0.5s ease;
}
.auth-brand { text-align: center; margin-bottom: 28px; }
.auth-brand-logo {
  width: 48px; height: 48px; margin: 0 auto 12px;
  display: flex; align-items: center; justify-content: center;
  background: var(--bg-hover);
  border: 1px solid var(--border-glow);
  border-radius: var(--radius-md);
}
.auth-brand h1 {
  font-size: 22px; font-weight: 700;
  background: var(--gradient-text);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}
.auth-brand p { color: var(--text-muted); font-size: 12px; margin-top: 4px; }

.form-group { margin-bottom: 14px; }
.form-group label {
  display: block; font-size: 12px; font-weight: 500;
  color: var(--text-secondary); margin-bottom: 6px;
}
.form-group input {
  width: 100%; padding: 10px 12px;
  background: var(--bg-input);
  border: 1px solid var(--border-glass);
  border-radius: var(--radius-md);
  color: var(--text-primary); font-size: 14px;
  transition: var(--transition);
}
.form-group input:focus {
  outline: none;
  border-color: var(--border-glow);
  background: var(--bg-elevated);
  box-shadow: 0 0 0 3px var(--bg-active);
}

.auth-btn {
  width: 100%; padding: 12px;
  background: var(--gradient);
  border: none; border-radius: var(--radius-md);
  color: var(--text-on-primary); font-size: 14px; font-weight: 600;
  box-shadow: 0 4px 16px var(--border-glow);
  margin-top: 4px;
}
.auth-btn:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 6px 24px var(--border-glow); }
.auth-btn:disabled { opacity: 0.5; cursor: not-allowed; }

.auth-switch {
  text-align: center; margin-top: 18px;
  font-size: 13px; color: var(--text-muted);
}
.auth-switch a {
  color: var(--primary-light); text-decoration: none;
  font-weight: 500; border-bottom: 1px dashed var(--primary-light);
}
.auth-switch a:hover { color: var(--primary); }

.auth-error {
  padding: 10px; background: var(--danger-bg);
  border: 1px solid rgba(248, 113, 113, 0.3);
  border-radius: var(--radius-md);
  color: var(--danger); font-size: 13px;
  margin-bottom: 14px;
}
.auth-tip {
  margin-top: 18px; padding-top: 14px;
  border-top: 1px solid var(--border-subtle);
  font-size: 11px; color: var(--text-muted); text-align: center;
}
</style>
