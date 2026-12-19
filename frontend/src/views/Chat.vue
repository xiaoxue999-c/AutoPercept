<template>
  <div class="app-shell">
    <!-- ============ 侧边栏 ============ -->
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-logo">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="3" stroke="var(--primary)" stroke-width="2"/>
            <path d="M12 2v4M12 18v4M2 12h4M18 12h4" stroke="var(--primary)" stroke-width="2" stroke-linecap="round"/>
          </svg>
        </div>
        <div class="brand-text">
          <h1>AutoPercept</h1>
          <span>多模态智能分析</span>
        </div>
      </div>

      <button class="btn-new-chat" @click="createSession">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 5v14M5 12h14" stroke-linecap="round"/></svg>
        新对话
      </button>

      <div class="session-section">
        <div class="section-label">会话列表</div>
        <div class="session-list">
          <div
            v-for="s in sessions"
            :key="s.id"
            class="session-item"
            :class="{ active: s.id === sessionId }"
            @click="selectSession(s.id)"
          >
            <span class="session-title">{{ s.title }}</span>
            <button class="session-delete" @click.stop="deleteSession(s.id)" title="删除">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M8 6V4a2 2 0 012-2h4a2 2 0 012 2v2m3 0v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6h14z"/></svg>
            </button>
          </div>
          <div v-if="!sessions.length" class="session-empty">暂无会话，点「新对话」开始</div>
        </div>
      </div>

      <div class="sidebar-footer">
        <button class="btn-icon-text" @click="showMemoryDrawer = true">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>
          长期记忆
          <span class="user-chip">{{ auth.user?.username }}</span>
        </button>
        <button class="btn-icon-text" @click="handleLogout">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/></svg>
          退出登录
        </button>
      </div>
    </aside>

    <!-- ============ 主区域 ============ -->
    <main class="main">
      <header class="chat-header">
        <div class="chat-title">
          <span class="dot-pulse"></span>
          <h2>{{ currentSession?.title || '新对话' }}</h2>
        </div>
        <div class="chat-actions">
          <span class="model-badge">豆包 · DeepSeek</span>
        </div>
      </header>

      <!-- 空状态 -->
      <div v-if="!sessionId" class="empty-state">
        <div class="empty-icon">
          <div class="orbit-ring"></div>
          <div class="orbit-dot"></div>
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="3" stroke="var(--primary)" stroke-width="2"/>
            <path d="M12 2v4M12 18v4M2 12h4M18 12h4" stroke="var(--primary)" stroke-width="2" stroke-linecap="round"/>
          </svg>
        </div>
        <h3>AutoPercept</h3>
        <p>上传语音、图片、PDF 文档，让 AI 自动规划任务、联网检索、生成分析报告</p>
        <div class="suggestion-chips">
          <span class="chip" @click="quickStart('帮我分析这张图片的内容')">分析图片</span>
          <span class="chip" @click="quickStart('总结一下这份 PDF 的核心观点')">总结 PDF</span>
          <span class="chip" @click="quickStart('帮我联网搜索最新 AI Agent 技术趋势')">联网搜索</span>
        </div>
      </div>

      <!-- 消息列表 -->
      <div v-else class="chat-body" ref="chatBodyRef">
        <div v-if="!messages.length" class="empty-state compact">
          <p>在下方输入你的问题，或者上传文件开始</p>
        </div>
        <div
          v-for="(msg, idx) in messages"
          :key="idx"
          class="message"
          :class="msg.role"
        >
          <div class="avatar">{{ msg.role === 'user' ? '我' : 'AI' }}</div>
          <div class="bubble" v-html="renderMarkdown(msg.content)"></div>
          <div
            v-if="msg.files?.length"
            class="attachments"
          >
            <span v-for="f in msg.files" :key="f" class="attachment-tag">📎 {{ f }}</span>
          </div>
        </div>

        <!-- 打字指示器 -->
        <div v-if="sending" class="message assistant">
          <div class="avatar">AI</div>
          <div class="bubble typing">
            <div class="typing-dots">
              <span></span><span></span><span></span>
            </div>
          </div>
        </div>
      </div>

      <!-- 输入区 -->
      <div class="chat-input-wrapper">
        <div v-if="pendingFiles.length" class="file-preview">
          <span v-for="f in pendingFiles" :key="f.name" class="file-chip">
            📎 {{ f.name }}
            <button @click="removeFile(f.name)">✕</button>
          </span>
        </div>
        <div class="chat-input">
          <label class="attach-btn" title="上传文件">
            <input type="file" multiple hidden @change="onFileChange" />
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21.44 11.05l-9.19 9.19a6 6 0 01-8.49-8.49l9.19-9.19a4 4 0 015.66 5.66l-9.2 9.19a2 2 0 01-2.83-2.83l8.49-8.48"/></svg>
          </label>
          <textarea
            v-model="question"
            id="textInput"
            placeholder="输入问题，Enter 发送，Shift+Enter 换行"
            :disabled="sending"
            @keydown.enter.exact.prevent="sendMessage"
          ></textarea>
          <button class="send-btn" :disabled="sending || (!question.trim() && !pendingFiles.length)" @click="sendMessage">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg>
          </button>
        </div>
        <div class="input-hint">豆包 Seed 2.0 多模态 · DeepSeek V4 Pro 规划</div>
      </div>
    </main>

    <!-- ============ 记忆抽屉 ============ -->
    <Teleport to="body">
      <div v-if="showMemoryDrawer" class="drawer-overlay" @click="showMemoryDrawer = false"></div>
      <div class="memory-drawer" :class="{ open: showMemoryDrawer }">
        <div class="drawer-header">
          <h3>🧠 长期记忆</h3>
          <button class="btn-close" @click="showMemoryDrawer = false">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6L6 18M6 6l12 12"/></svg>
          </button>
        </div>
        <div class="drawer-desc">AI 自动提取的跨会话记忆（身份/偏好/事实/任务）</div>
        <div class="memory-list">
          <div v-if="!memories.length" class="empty-memory">暂无记忆，多聊几句 AI 会自动沉淀</div>
          <div
            v-for="m in memories"
            :key="m.id"
            class="memory-item"
          >
            <span class="memory-category" :class="'cat-' + m.category">{{ catLabel(m.category) }}</span>
            <div>{{ m.content }}</div>
            <button class="delete-memory" @click="removeMemory(m.id)" title="删除">✕</button>
          </div>
        </div>
        <div class="drawer-footer">
          <button v-if="memories.length" class="btn-danger" @click="clearAllMemories">清空全部记忆</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, nextTick, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import api from '../utils/api'

const router = useRouter()
const auth = useAuthStore()

const sessions = ref([])
const sessionId = ref('')
const messages = ref([])
const question = ref('')
const pendingFiles = ref([])
const sending = ref(false)
const chatBodyRef = ref(null)

const showMemoryDrawer = ref(false)
const memories = ref([])

// ============ 会话管理 ============
async function loadSessions() {
  try {
    const { data } = await api.get('/api/sessions')
    sessions.value = data.sessions
  } catch (e) {
    console.error('loadSessions', e)
  }
}

async function createSession(title = '新对话') {
  const { data } = await api.post('/api/sessions', null, { params: { title } })
  sessionId.value = data.session_id
  messages.value = []
  await loadSessions()
}

async function selectSession(id) {
  if (id === sessionId.value) return
  sessionId.value = id
  messages.value = []
  const { data } = await api.get(`/api/sessions/${id}/messages`)
  messages.value = data.messages || []
  await loadSessions()
}

async function deleteSession(id) {
  if (!confirm('确定删除这个会话？关联的文档数据也会被清理。')) return
  await api.delete(`/api/sessions/${id}`)
  if (id === sessionId.value) sessionId.value = ''
  await loadSessions()
}

async function quickStart(q) {
  if (!sessionId.value) await createSession()
  question.value = q
}

// ============ 聊天（SSE 流式）============
function onFileChange(e) {
  pendingFiles.value = [...pendingFiles.value, ...e.target.files]
  e.target.value = ''
}
function removeFile(name) {
  pendingFiles.value = pendingFiles.value.filter(f => f.name !== name)
}

async function sendMessage() {
  const q = question.value.trim()
  if (!q && !pendingFiles.value.length) return
  if (!sessionId.value) await createSession(q.slice(0, 20) || '新对话')

  // 本地先加一条 user message（带文件名）
  messages.value.push({
    role: 'user', content: q,
    files: pendingFiles.value.map(f => f.name),
  })
  question.value = ''
  const files = [...pendingFiles.value]
  pendingFiles.value = []
  sending.value = true
  await nextTick(scrollToBottom)

  try {
    // 构造 FormData
    const fd = new FormData()
    fd.append('session_id', sessionId.value)
    fd.append('question', q)
    files.forEach(f => fd.append('files', f))

    // SSE fetch
    const resp = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { Authorization: `Bearer ${auth.token}` },
      body: fd,
    })
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`)

    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let assistantMsg = { role: 'assistant', content: '', sources: [] }
    messages.value.push(assistantMsg)

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const payload = JSON.parse(line.slice(6))
        if (payload.type === 'chunk') {
          assistantMsg.content += payload.content
          await nextTick(scrollToBottom)
        } else if (payload.type === 'done') {
          assistantMsg.sources = payload.sources || []
        } else if (payload.type === 'error') {
          assistantMsg.content += `\n\n⚠️ ${payload.message}`
        }
      }
    }
  } catch (e) {
    messages.value.push({ role: 'assistant', content: `⚠️ 请求失败：${e.message}` })
  } finally {
    sending.value = false
    await loadSessions()
  }
}

function scrollToBottom() {
  if (chatBodyRef.value) chatBodyRef.value.scrollTop = chatBodyRef.value.scrollHeight
}

// ============ Markdown 渲染（极简版）============
import { marked } from 'marked'
marked.setOptions({ breaks: true })
function renderMarkdown(text) {
  if (!text) return ''
  try { return marked.parse(text) } catch { return text }
}

// ============ 记忆 ============
async function loadMemories() {
  try {
    const { data } = await api.get('/api/memories')
    memories.value = data.memories
  } catch {}
}
async function removeMemory(id) {
  await api.delete(`/api/memories/${id}`)
  memories.value = memories.value.filter(m => m.id !== id)
}
async function clearAllMemories() {
  if (!confirm('确定清空所有长期记忆？')) return
  await api.delete('/api/memories')
  memories.value = []
}
function catLabel(c) {
  return { identity: '身份', preference: '偏好', fact: '事实', task: '任务' }[c] || c
}

// ============ 退出 ============
function handleLogout() {
  auth.logout()
  router.push('/login')
}

// ============ 生命周期 ============
watch(showMemoryDrawer, v => { if (v) loadMemories() })

onMounted(async () => {
  try {
    await api.get('/api/auth/me')  // 快速校验 token
  } catch {
    handleLogout()
    return
  }
  await loadSessions()
})
</script>

<style scoped>
/* ============ 整体布局 ============ */
.app-shell {
  height: 100vh;
  display: flex;
  padding: 16px;
  gap: 16px;
}

/* ============ 侧边栏 ============ */
.sidebar {
  width: 280px; flex-shrink: 0;
  background: var(--bg-panel);
  backdrop-filter: blur(24px) saturate(180%);
  border: 1px solid var(--border-glass);
  border-radius: var(--radius-lg);
  padding: 20px;
  display: flex; flex-direction: column;
  box-shadow: var(--shadow-soft);
}
.brand { display: flex; align-items: center; gap: 12px; margin-bottom: 20px; }
.brand-logo {
  width: 40px; height: 40px;
  display: flex; align-items: center; justify-content: center;
  background: var(--bg-hover);
  border: 1px solid var(--border-glow);
  border-radius: var(--radius-md);
}
.brand-text h1 {
  font-size: 16px; font-weight: 700; letter-spacing: -0.02em;
  background: var(--gradient-text);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}
.brand-text span { font-size: 11px; color: var(--text-muted); }

.btn-new-chat {
  width: 100%; padding: 12px;
  background: var(--gradient);
  color: var(--text-on-primary);
  border: none; border-radius: var(--radius-md);
  font-size: 13px; font-weight: 600;
  display: flex; align-items: center; justify-content: center; gap: 8px;
  box-shadow: 0 4px 16px var(--border-glow);
}
.btn-new-chat:hover { transform: translateY(-1px); box-shadow: 0 6px 24px var(--border-glow); }

.session-section { margin-top: 20px; flex: 1; display: flex; flex-direction: column; overflow: hidden; }
.section-label {
  font-size: 11px; font-weight: 600;
  color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.08em;
  padding: 0 4px; margin-bottom: 10px;
}
.session-list {
  flex: 1; overflow-y: auto;
  display: flex; flex-direction: column; gap: 2px;
  padding-right: 4px;
}
.session-item {
  padding: 10px 12px;
  border-radius: var(--radius-md);
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
  display: flex; align-items: center; gap: 8px;
  border: 1px solid transparent;
  transition: var(--transition);
  position: relative;
}
.session-item:hover { background: var(--bg-hover); color: var(--text-primary); }
.session-item.active {
  background: var(--bg-active);
  border-color: var(--border-glow);
  color: var(--text-primary);
}
.session-title {
  flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.session-delete {
  opacity: 0;
  width: 20px; height: 20px;
  display: flex; align-items: center; justify-content: center;
  border: none; background: transparent; color: var(--text-muted);
  border-radius: 6px; transition: var(--transition);
}
.session-item:hover .session-delete { opacity: 1; }
.session-delete:hover { background: var(--danger-bg); color: var(--danger); }
.session-empty { padding: 20px 12px; font-size: 12px; color: var(--text-muted); text-align: center; }

.sidebar-footer { padding-top: 12px; border-top: 1px solid var(--border-subtle); }
.btn-icon-text {
  width: 100%; padding: 10px 12px;
  background: var(--bg-hover);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  color: var(--text-secondary);
  font-size: 13px;
  display: flex; align-items: center; gap: 10px;
  transition: var(--transition);
}
.btn-icon-text:hover { border-color: var(--border-glow); color: var(--text-primary); }
.user-chip {
  margin-left: auto; font-size: 11px; color: var(--text-muted);
  background: var(--bg-active); padding: 2px 8px; border-radius: var(--radius-full);
}

/* ============ 主区域 ============ */
.main {
  flex: 1;
  background: var(--bg-panel);
  backdrop-filter: blur(24px) saturate(180%);
  border: 1px solid var(--border-glass);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-soft);
  display: flex; flex-direction: column;
  overflow: hidden;
}

.chat-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 16px 24px;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--bg-input);
}
.chat-title { display: flex; align-items: center; gap: 10px; }
.chat-title h2 {
  font-size: 15px; font-weight: 600;
  max-width: 400px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.dot-pulse {
  width: 8px; height: 8px; border-radius: 50%;
  background: var(--primary);
  box-shadow: 0 0 12px var(--primary);
  animation: pulse 2s ease-in-out infinite;
}
.model-badge {
  font-size: 11px; padding: 4px 10px;
  background: var(--bg-hover);
  border: 1px solid var(--border-glow);
  border-radius: var(--radius-full);
  color: var(--primary-light);
  font-weight: 500;
}

/* ============ 空状态 ============ */
.empty-state {
  flex: 1; display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  text-align: center; padding: 40px 20px;
}
.empty-state.compact p { color: var(--text-muted); font-size: 13px; }
.empty-icon {
  width: 80px; height: 80px; margin-bottom: 20px;
  display: flex; align-items: center; justify-content: center; position: relative;
}
.orbit-ring {
  position: absolute; inset: 0;
  border: 1.5px solid transparent;
  border-top-color: var(--primary);
  border-right-color: var(--accent);
  border-radius: 50%;
  animation: spin 3s linear infinite;
}
.orbit-dot {
  position: absolute; width: 8px; height: 8px;
  background: var(--accent); border-radius: 50%;
  top: 0; left: 50%; margin-left: -4px;
  box-shadow: 0 0 12px var(--accent);
  transform-origin: 4px 40px;
  animation: spin 3s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.empty-state h3 {
  font-size: 20px; font-weight: 600; margin-bottom: 8px;
  background: var(--gradient-text);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}
.empty-state p { font-size: 13px; color: var(--text-secondary); max-width: 400px; margin-bottom: 20px; }
.suggestion-chips { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
.chip {
  padding: 8px 16px;
  background: var(--bg-input);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-full);
  color: var(--text-secondary);
  font-size: 12px; cursor: pointer;
  transition: var(--transition);
}
.chip:hover { border-color: var(--border-glow); color: var(--primary-light); background: var(--bg-active); }

/* ============ 消息 ============ */
.chat-body { flex: 1; overflow-y: auto; padding: 24px; }

.message { display: flex; gap: 12px; margin-bottom: 18px; animation: fadeInUp 0.3s ease; }
.message.user { flex-direction: row-reverse; }
.avatar {
  width: 32px; height: 32px; flex-shrink: 0;
  border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 13px; font-weight: 600;
  background: var(--gradient);
  color: var(--text-on-primary);
}
.message.assistant .avatar {
  position: relative;
}
.message.assistant .avatar::after {
  content: ''; position: absolute; inset: -3px;
  border-radius: 50%;
  border: 1.5px solid var(--border-glow);
  animation: pulse 2.5s ease-in-out infinite;
}

.bubble {
  max-width: 70%; padding: 12px 16px;
  border-radius: 16px;
  font-size: 14px; line-height: 1.65;
  word-wrap: break-word; white-space: pre-wrap;
}
.message.user .bubble {
  background: var(--gradient);
  color: var(--text-on-primary);
  border-bottom-right-radius: 4px;
  box-shadow: 0 4px 16px var(--border-glow);
}
.message.assistant .bubble {
  background: var(--bg-elevated);
  border: 1px solid var(--border-glass);
  border-bottom-left-radius: 4px;
  color: var(--text-primary);
}

.message.assistant .bubble code,
.message.assistant .bubble :deep(code) {
  font-family: 'JetBrains Mono', monospace;
  background: var(--bg-hover);
  color: var(--primary-light);
  padding: 2px 6px; border-radius: 4px;
  font-size: 12px;
}
.message.assistant .bubble pre,
.message.assistant .bubble :deep(pre) {
  background: var(--bg-code); padding: 12px; border-radius: 8px;
  overflow-x: auto; margin: 8px 0;
  font-family: 'JetBrains Mono', monospace; font-size: 12px;
  color: var(--text-inverse, #e0e0f0);
}

.attachments { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.attachment-tag {
  font-size: 11px; padding: 3px 8px;
  background: var(--bg-hover);
  color: var(--primary-light);
  border-radius: 6px;
}

.typing-dots { display: flex; gap: 3px; padding: 4px 0; }
.typing-dots span {
  width: 6px; height: 6px;
  background: var(--primary); border-radius: 50%;
  animation: dotPulse 1.4s ease-in-out infinite;
}
.typing-dots span:nth-child(2) { animation-delay: 0.2s; }
.typing-dots span:nth-child(3) { animation-delay: 0.4s; }

/* ============ 输入区 ============ */
.chat-input-wrapper {
  padding: 16px 24px 20px;
  border-top: 1px solid var(--border-subtle);
  background: var(--bg-input);
}
.file-preview { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.file-chip {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 10px;
  background: var(--bg-hover);
  border: 1px solid var(--border-glow);
  border-radius: var(--radius-full);
  font-size: 12px; color: var(--primary-light); font-weight: 500;
}
.file-chip button {
  background: none; border: none; color: var(--text-muted);
  cursor: pointer; font-size: 12px;
}

.chat-input {
  display: flex; align-items: flex-end; gap: 8px;
  padding: 10px 12px;
  background: var(--bg-input);
  border: 1px solid var(--border-glass);
  border-radius: var(--radius-lg);
  transition: var(--transition);
}
.chat-input:focus-within {
  border-color: var(--border-glow);
  background: var(--bg-elevated);
  box-shadow: 0 0 0 3px var(--bg-active);
}

.attach-btn {
  width: 36px; height: 36px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  color: var(--text-muted); border-radius: 50%;
  transition: var(--transition);
}
.attach-btn:hover { background: var(--bg-hover); color: var(--primary); }

textarea {
  flex: 1; border: none; outline: none; resize: none;
  background: transparent; color: var(--text-primary);
  font-size: 14px; line-height: 1.5; padding: 8px 0;
  min-height: 24px; max-height: 140px;
}
textarea::placeholder { color: var(--text-muted); }

.send-btn {
  width: 36px; height: 36px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--gradient);
  border: none; border-radius: 50%;
  color: var(--text-on-primary);
  box-shadow: 0 2px 12px var(--border-glow);
  transition: var(--transition);
}
.send-btn:hover:not(:disabled) { transform: scale(1.08) rotate(-5deg); box-shadow: 0 4px 20px var(--border-glow); }
.send-btn:disabled { opacity: 0.4; cursor: not-allowed; }

.input-hint { text-align: center; font-size: 11px; color: var(--text-muted); margin-top: 6px; }

/* ============ 记忆抽屉 ============ */
.drawer-overlay {
  position: fixed; inset: 0;
  background: rgba(0, 0, 0, 0.6);
  backdrop-filter: blur(4px);
  z-index: 100;
}
.memory-drawer {
  position: fixed; top: 0; right: 0;
  width: 420px; max-width: 90vw; height: 100vh;
  background: var(--bg-elevated);
  backdrop-filter: blur(30px) saturate(180%);
  border-left: 1px solid var(--border-glass);
  box-shadow: -20px 0 60px rgba(0, 0, 0, 0.6);
  transform: translateX(100%);
  transition: transform 0.35s cubic-bezier(0.4, 0, 0.2, 1);
  z-index: 101;
  display: flex; flex-direction: column;
}
.memory-drawer.open { transform: translateX(0); }

.drawer-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 20px 24px;
  border-bottom: 1px solid var(--border-subtle);
}
.drawer-header h3 { font-size: 16px; font-weight: 600; color: var(--text-primary); }
.btn-close {
  width: 32px; height: 32px;
  display: flex; align-items: center; justify-content: center;
  background: transparent; border: none;
  color: var(--text-secondary); border-radius: 8px;
}
.btn-close:hover { background: var(--bg-hover); color: var(--primary-light); }

.drawer-desc { padding: 14px 24px; font-size: 12px; color: var(--text-muted); }
.memory-list { flex: 1; overflow-y: auto; padding: 0 24px 24px; display: flex; flex-direction: column; gap: 8px; }

.memory-item {
  padding: 12px 14px;
  background: var(--bg-hover);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  font-size: 13px; line-height: 1.55;
  color: var(--text-primary);
  position: relative;
  transition: var(--transition);
}
.memory-item:hover { border-color: var(--border-glow); }

.memory-category {
  display: inline-block; font-size: 10px; font-weight: 600;
  padding: 2px 7px; border-radius: var(--radius-full);
  margin-bottom: 6px; letter-spacing: 0.03em; text-transform: uppercase;
}
.cat-identity   { background: rgba(167, 139, 250, 0.22); color: #c4b5fd; }
.cat-preference { background: rgba(94, 234, 212, 0.22); color: #99f6e4; }
.cat-fact       { background: rgba(74, 222, 128, 0.22); color: #86efac; }
.cat-task       { background: rgba(251, 191, 36, 0.22); color: #fde68a; }

.delete-memory {
  position: absolute; top: 8px; right: 8px;
  width: 20px; height: 20px;
  background: transparent; border: none;
  color: var(--text-muted); cursor: pointer;
  border-radius: 4px; opacity: 0;
  transition: var(--transition);
}
.memory-item:hover .delete-memory { opacity: 1; }
.delete-memory:hover { background: var(--danger-bg); color: var(--danger); }

.empty-memory { text-align: center; padding: 60px 20px; color: var(--text-muted); font-size: 13px; }

.drawer-footer { padding: 14px 24px; border-top: 1px solid var(--border-subtle); }
.btn-danger {
  width: 100%; padding: 10px;
  background: var(--danger-bg);
  border: 1px solid rgba(248, 113, 113, 0.3);
  border-radius: var(--radius-md);
  color: var(--danger); font-size: 13px; font-weight: 500;
}
.btn-danger:hover { background: rgba(248, 113, 113, 0.18); color: #fca5a5; }

/* ============ 响应式 ============ */
@media (max-width: 768px) {
  .app-shell { padding: 8px; gap: 8px; }
  .sidebar { display: none; }
  .bubble { max-width: 85%; }
}
</style>
