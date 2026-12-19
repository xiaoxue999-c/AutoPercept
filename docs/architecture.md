# AutoPercept 架构决策记录

## ADR-001: 为什么选择 LangGraph 而非 LangChain AgentExecutor？

**背景**：需要构建一个多步骤、多工具的 Agent，支持条件分支和循环。

**考虑过的方案**：
- LangChain AgentExecutor：黑盒执行，难以控制中间步骤
- 自定义循环：灵活但需要自己管理状态和错误处理
- LangGraph StateGraph：显式状态图，节点可测试，边可条件化

**决策**：使用 LangGraph。

**理由**：
1. 状态图可视化，面试中易于解释决策流程
2. 节点是独立函数，可单独单元测试
3. 支持条件边和循环，匹配 supervisor 模式
4. 支持 human-in-the-loop（未来扩展）

## ADR-002: 为什么选择 Qwen3.5-Omni 全模态单模型？

**背景**：需要处理语音、图片、文档三种模态的输入。

**考虑过的方案**：
- 多模型拼接：Whisper（ASR）+ GPT-4V（图片）+ 文本模型
- 单模型：Qwen3.5-Omni

**决策**：使用 Qwen3.5-Omni。

**理由**：
1. 一个 API 调用覆盖所有模态，架构更简洁
2. 无需管理多个 API Key 和速率限制
3. 音频理解是原生的，不是"转写后理解"，保留语气和情感信息
4. 国产模型，符合项目定位

## ADR-003: 为什么用 Tavily 而非直接爬取搜索引擎？

**背景**：Agent 需要联网搜索能力。

**考虑过的方案**：
- 直接爬取 Google/Bing：反爬、HTML 噪声、法律风险
- 搜索引擎官方 API：昂贵、限制多
- Tavily：专为 AI Agent 设计，返回 LLM 友好内容

**决策**：使用 Tavily。

**理由**：
1. 返回结果已做摘要，无需额外解析 HTML
2. search_depth="advanced" 提供深度检索
3. 对 Agent 场景有专门优化