import axios from 'axios'

const api = axios.create({
  baseURL: '',
  timeout: 90000,
})

// 用事件总线通知 401，避免 api.js 依赖 router（防止循环引用）
api.interceptors.request.use(config => {
  const token = localStorage.getItem('autopercept_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  res => res,
  err => {
    if (err.response?.status === 401) {
      localStorage.removeItem('autopercept_token')
      localStorage.removeItem('autopercept_user')
      // 派发自定义事件，由 main.js 里的 router 监听跳转
      window.dispatchEvent(new CustomEvent('auth:logout'))
    }
    return Promise.reject(err)
  },
)

export default api
