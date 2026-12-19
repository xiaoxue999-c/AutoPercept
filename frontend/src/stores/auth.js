import { defineStore } from 'pinia'
import api from '../utils/api'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('autopercept_token') || '',
    user: JSON.parse(localStorage.getItem('autopercept_user') || 'null'),
  }),
  getters: {
    isLoggedIn: s => !!s.token,
  },
  actions: {
    async login(username, password) {
      const fd = new FormData()
      fd.append('username', username)
      fd.append('password', password)
      const { data } = await api.post('/api/auth/login', fd)
      this.token = data.access_token
      this.user = data.user
      localStorage.setItem('autopercept_token', data.access_token)
      localStorage.setItem('autopercept_user', JSON.stringify(data.user))
      return data.user
    },
    async register(username, password) {
      const fd = new FormData()
      fd.append('username', username)
      fd.append('password', password)
      const { data } = await api.post('/api/auth/register', fd)
      this.token = data.access_token
      this.user = data.user
      localStorage.setItem('autopercept_token', data.access_token)
      localStorage.setItem('autopercept_user', JSON.stringify(data.user))
      return data.user
    },
    logout() {
      this.token = ''
      this.user = null
      localStorage.removeItem('autopercept_token')
      localStorage.removeItem('autopercept_user')
    },
  },
})
