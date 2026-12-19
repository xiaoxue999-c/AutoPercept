# AutoPercept · 多模态智能分析助手

<div align="center">

**上传语音、图片、文档，让 Agent 自动规划任务、联网检索、操作浏览器，生成带来源引用的结构化分析报告。**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.4+-FF6B6B)](https://langchain-ai.github.io/langgraph/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-purple)](https://www.trychroma.com/)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

</div>

---

## 📖 项目简介

AutoPercept 是一个基于 **LangGraph 状态图**编排的多模态智能分析 Agent。用户上传任意组合的语音、图片、PDF 或 Word 文档并提问，Agent 会自动：

- 🎙️ **理解多模态输入** — 语音转写、图片内容分析、文档结构提取
- 🧠 **自主规划任务** — 用 DeepSeek Function Calling 决定调用哪些工具
- 🔍 **联网检索信息** — Tavily 搜索最新数据，带来源引用（未配 Key 自动降级 Keyless 模式）
- 🌐 **操作真实网站** — Playwright 打开浏览器、填表单、点击、提取内容
- 📄 **检索上传文档** — 四层混合 RAG（向量 + BM25 + RRF + LLM Rerank）
- 💬 **生成结构化回答** — SSE 流式输出，逐字打印，附来源引用

### 三模型协同架构

| 模型 | 职责 | 选择理由 |
|---|---|---|
| **豆包 Seed 2.0** | 多模态感知（图片/音频/文档） | 原生支持全模态，无需 ASR 中转 |
| **DeepSeek V4 Pro** | 任务规划 + 最终回答 | Function Calling 稳定，长链路规划强 |
| **豆包 Embedding** | 向量化 | 中文效果好 |

### 分层记忆系统

```
短期记忆（会话内）        长期记忆（跨会话）
· LangGraph Checkpointer  · LLM 提取用户画像
· 按 thread_id 隔离      · 向量相似度去重
· 自动累积对话历史        · LLM 冲突判断（merge/update/both）
                         · 时效性管理（task 30天过期 / fact 180天）
                         · identity / preference 永不过期
```

### 四层混合 RAG

```
用户查询
    │
    ▼
向量检索（ChromaDB 稠密 Top20）
    │
    ▼
BM25 稀疏排序（纯 Python 手写，仅在 Top20 候选上跑）
    │
    ▼
RRF 融合（倒数排名融合，k=60）
    │
    ▼
LLM Rerank（DeepSeek 精排）
    │
    ▼
最终 Top 5
```

### 多用户认证系统

集成完整的 **JWT + bcrypt** 多用户体系：

- 首次启动自动创建默认用户（`admin` / `admin123`），可通过 `.env` 自定义
- FastAPI `OAuth2PasswordBearer` + `Depends(get_current_user)` 全局鉴权
- 每个业务操作做**双重权限校验**：API 层强制登录 + 数据层 `user_id` 隔离（session 必须属于当前用户）
- sessions / memories / ChromaDB chunk 都按 `user_id` 隔离，删会话时级联清理对应的向量数据
- 前端 `apiFetch()` 自动带 token，收到 401 自动跳 `/login`，支持登录/注册切换

### 可观测性

集成 **Langfuse v3** 双层 context manager 手动埋点：

- 外层 `session_trace`：每次请求一条 Trace（绑定 session_id，自动按会话聚合）
- 内层 `llm_generation`：每次原生 SDK 调用一条 Generation（记录完整 prompt / response / token usage）
- 未配置 Langfuse Key 时静默降级，不影响业务逻辑

---

## 🚀 快速启动

### 1. 环境要求

- **Python 3.11 或 3.12**（不推荐 3.14）
- **PostgreSQL 16+**（可选，但推荐，SQLite 已被替换）
- **ffmpeg**（音频处理）
- macOS / Windows / Linux

### 2. 克隆项目

```bash
git clone https://gitee.com/halohalohalo123/duomotaizhinengfenxiagent.git
cd duomotaizhinengfenxiagent
```

### 3. 创建虚拟环境 + 安装依赖

```bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate
# Windows
.venv\Scripts\activate

pip install -r requirements.txt
playwright install chromium
```

### 4. 启动 PostgreSQL（如未运行）

```bash
# macOS Homebrew
brew services start postgresql

# 首次使用：创建用户和库
psql -c "CREATE USER autopercept PASSWORD 'autopercept';"
psql -c "CREATE DATABASE autopercept OWNER autopercept;"
```

> 如果不配置 PostgreSQL，项目会退回到 SQLite（单用户开发场景也能用）。

### 5. 配置 `.env`

```bash
cp .env.example .env
```

编辑 `.env`，**至少填这 3 个 API Key**：

```bash
# ===== 必需 =====
# 火山方舟（豆包）—— 开通 Seed 2.0 多模态推理接入点
ARK_API_KEY=your-ark-api-key

# DeepSeek —— 用于规划和综合
DEEPSEEK_API_KEY=sk-your-deepseek-key

# Tavily 搜索 —— 不填也能跑（自动降级 Keyless 模式）
# 正式使用建议申请 Key：https://tavily.com
TAVILY_API_KEY=tvly-your-tavily-key

# ===== 可选 =====
# Langfuse 可观测性 —— 不填静默跳过
LANGFUSE_PUBLIC_KEY=pk-lf-xxx
LANGFUSE_SECRET_KEY=sk-lf-xxx

# ===== 用户认证 =====
# JWT 签名密钥，生产环境务必改成随机字符串
# 生成命令：python -c "import secrets; print(secrets.token_urlsafe(32))"
JWT_SECRET=dev-secret-change-in-production

# 首次启动自动创建的默认用户
DEFAULT_USER=admin
DEFAULT_PASSWORD=admin123
```

**申请地址**：
| 服务 | 地址 |
|---|---|
| 火山方舟（豆包） | console.volcengine.com/ark |
| DeepSeek | platform.deepseek.com |
| Tavily | tavily.com |
| Langfuse | cloud.langfuse.com |

### 6. 启动后端服务

```bash
python run.py
```

看到这条输出就启动成功了：

```
Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:7860
```

### 7. 启动 Vue 前端（开发模式）

```bash
cd frontend
npm install    # 首次运行
npm run dev    # 热更新开发服务器
```

浏览器访问 **http://127.0.0.1:5173**

默认进入登录页，首次启动自动创建的默认账号：

| 用户名 | 密码 |
|---|---|
| `admin` | `admin123` |

> **生产部署**：`cd frontend && npm run build` 生成 `dist/` 目录，用 Nginx 托管或让 FastAPI 挂载静态文件。


---

## 🏗️ 架构

### Supervisor 模式状态图

```
    START
      │
      ▼
   planner ◄─────────────────────────────┐
      │                                   │
      ├── 未解析文件 → multimodal_parser ──┤
      ├── 需要联网   → search_node ────────┤
      ├── 需要打开网站 → browser_node ─────┤
      ├── 需要文档检索 → document_node ────┤
      └── 信息足够   → synthesizer → END
```

- **planner**：主管大脑，DeepSeek Function Calling 决定下一步
- **multimodal_parser**：豆包多模态解析（图片/音频/文档）
- **search_node**：Tavily 联网搜索
- **browser_node**：Playwright 浏览器自动化（sync_playwright + threading.Lock + asyncio.to_thread）
- **document_node**：ChromaDB + BM25 + RRF 混合检索
- **synthesizer**：综合输出，SSE 流式推送

最多循环 6 步（`max_planning_steps=6`），防止死循环。

### 技术栈

| 层次 | 技术 | 用途 |
|---|---|---|
| **前端** | Vue 3 + Vite + Vue Router + Pinia + Axios | 登录 + 主聊天页 + SSE 流式 + 暗夜黑主题 |
| Agent 编排 | LangGraph 0.4+ | Supervisor 状态图 |
| Web 后端 | FastAPI + Uvicorn | REST + SSE |
| 用户认证 | FastAPI OAuth2 + JWT (python-jose) + bcrypt (passlib) | 多用户隔离，token 自动续期 |
| 感知模型 | 豆包 Seed（火山方舟） | 图片/音频/文档理解 |
| 规划模型 | DeepSeek V4 Pro | Function Calling + 综合输出 |
| 向量库 | ChromaDB | 持久化文档检索 |
| 持久化 | PostgreSQL 16+ | users/sessions/memories/checkpointer |
| 浏览器 | Playwright | 自动化操作 |
| 搜索 | Tavily | Agent 优化搜索 |
| 可观测性 | Langfuse v3 | Trace + Generation 追踪 |

---

## 📁 项目结构

```
autopercept/
├── run.py                        # 后端启动脚本
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .env.example                  # 环境变量模板

├── frontend/                     # 🆕 Vue 3 前端（独立项目）
│   ├── package.json              # Vue3 + Vite + Vue Router + Pinia + Axios + Marked
│   ├── vite.config.js            # 代理 /api → 后端 7860
│   ├── index.html
│   └── src/
│       ├── main.js               # 路由 + Pinia + Auth Guard
│       ├── App.vue               # router-view 容器
│       ├── utils/api.js          # axios 实例 + JWT 拦截器 + 401 自动跳登录
│       ├── stores/auth.js        # Pinia auth store（login/register/logout）
│       ├── styles/global.css     # 暗夜黑主题 CSS 变量
│       └── views/
│           ├── Login.vue         # 登录 / 注册页（默认入口）
│           └── Chat.vue          # 主聊天页（侧边栏 + SSE + 记忆抽屉）

├── app/                          # 后端应用入口层
│   ├── server.py                 # FastAPI 主服务（auth + sessions + chat SSE）
│   ├── main.py                   # Gradio 备用界面
│
├── core/                         # 核心业务层
│   ├── config.py                 # 环境变量管理（Pydantic Settings）
│   ├── state.py                  # AgentState 定义
│   ├── graph.py                  # LangGraph 状态图
│   ├── nodes/                    # 图节点（6 个）
│   │   ├── planner.py
│   │   ├── multimodal_parser.py
│   │   ├── search_node.py
│   │   ├── browser_node.py
│   │   ├── document_node.py
│   │   └── synthesizer.py
│   └── tools/                    # Agent 可调用工具
│       ├── browser_session.py
│       ├── rag_tool.py
│       ├── rag_enhanced.py       # 手写 BM25 + RRF
│       └── search_tool.py
│
├── models/                       # 模型客户端
│   ├── deepseek_client.py
│   ├── doubao_client.py
│   └── embedding_client.py
│
├── storage/                      # 持久化层
│   ├── db.py                     # asyncpg 连接池
│   ├── session_store.py
│   ├── memory_store.py
│   └── memory_quality.py         # 记忆质量控制（查重 + LLM 冲突检测）
│
├── utils/
│   └── langfuse_trace.py         # Langfuse 双层 context manager
│
└── prompts/                      # 提示词模板
    ├── planner.md
    ├── synthesizer.md
    └── ...
```

---

## 📡 API 速查

所有业务 API 需要在请求头带 `Authorization: Bearer <token>`（除 `/api/auth/*` 和 `/login`）。

| 方法 | 路径 | 说明 |
|---|---|---|
| **认证** | | |
| POST | `/api/auth/register` | 注册新用户（`username` + `password`） |
| POST | `/api/auth/login` | **OAuth2 登录**（`application/x-www-form-urlencoded`） |
| GET | `/api/auth/me` | 获取当前登录用户信息 |
| **会话** | | |
| GET | `/api/sessions` | 列出当前用户的所有会话 |
| POST | `/api/sessions` | 新建会话 |
| GET | `/api/sessions/{id}/messages` | 获取会话消息（校验归属） |
| DELETE | `/api/sessions/{id}` | 删除会话（级联清理 ChromaDB chunk + 提取长期记忆） |
| **聊天** | | |
| POST | `/api/chat` | 非流式聊天 |
| POST | `/api/chat/stream` | **SSE 流式聊天（主入口）** |
| **记忆** | | |
| GET | `/api/memories` | 列出当前用户的长期记忆 |
| DELETE | `/api/memories` | 清空当前用户所有记忆 |
| DELETE | `/api/memories/{id}` | 删除单条记忆（校验归属） |
| **浏览器** | | |
| POST | `/api/browser/close` | 关闭当前会话的浏览器 |

---

## 🐛 常见问题

| 问题 | 解决 |
|---|---|
| 打开主页自动跳 `/login` | 正常，未登录状态。用 `admin` / `admin123` 登录或 `/api/auth/register` 注册 |
| `401 Unauthorized` | token 过期或无效，重新登录即可（前端会自动跳转） |
| JWT_SECRET 警告 | 生产环境必须改成随机字符串，否则别人可以伪造 token |
| `database is locked` | PostgreSQL 没启动或 DSN 错了，检查 pg_isready |
| 浏览器一直"思考中" | 确认跑过 `playwright install chromium` |
| Tavily 报 keyless 限流 | 正式环境请申请 `TAVILY_API_KEY` 填进 `.env` |
| Embedding 报 ModelNotOpen | 去火山方舟控制台开通 Embedding 模型 |
| 前端显示旧版本 | `Ctrl+Shift+R` 强制刷新浏览器缓存 |

---

## 🚢 Docker 部署

```bash
docker-compose up --build
```

---

<div align="center">

**如果这个项目对你有帮助，欢迎 Star ⭐**

</div>
# AutoPercept
