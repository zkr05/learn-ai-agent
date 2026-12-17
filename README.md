# 学习复盘 Agent

[![CI](https://github.com/zkr05/learn-ai-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/zkr05/learn-ai-agent/actions/workflows/ci.yml)
[![每周复盘](https://github.com/zkr05/learn-ai-agent/actions/workflows/weekly-review.yml/badge.svg)](https://github.com/zkr05/learn-ai-agent/actions/workflows/weekly-review.yml)

**从零散笔记里找出学过什么、卡在哪里、最后怎么解决。** 在网页粘贴正文或导入 Markdown、TXT 文件，就能生成带原文行号的复盘。只写了“明天准备试试”的方法，不应算作已完成的修正。

[本地启动与接口说明](study-review-agent/README.md) · [下载示例笔记](study-review-agent/examples/sql-notes.md) · [浏览历史周报](https://zkr05.github.io/learn-ai-agent/) · [学习路线](LEARNING-ROUTE.md)

## 一份笔记怎样变成复盘

下面是用本地 Ollama 和 `qwen2.5:7b` 生成的真实结果。第 3 行写了没人选的课也被算作 1 人，第 4 行记录了修正。展开「报错原文」能对照这两行，第 6 行的想法留在下一步建议里。

![左边是导入的 SQL 笔记，右边展开了错误来源和修正记录](study-review-agent/docs/result.png)

<details>
<summary>查看生成前的分段预览</summary>

![按空行分成三段，起始行分别是第 1、3、6 行](study-review-agent/docs/preview.png)

</details>

## 两种使用方式

| | 笔记复盘 | 仓库周报 |
| --- | --- | --- |
| 输入 | 任意学习笔记，无需 Git 历史 | Git 提交、阶段统计、练习观察和上期进度 |
| 触发 | Vue 页面或 `POST /notes/review` | GitHub Actions 每周一北京时间 10 点定时触发，也可调用 `POST /report` |
| 输出 | 页面展示结果，接口同时返回 Markdown 和结构化数据 | Markdown 周报，可通过 HTTP、MCP 或静态站点查看 |
| 模型 | 默认本地 Ollama，手动选择兼容 OpenAI 的云端服务 | 定时任务使用单独配置的云端 API |

公开站点只展示已发布的周报。**个人笔记在本机页面处理**，选择云端生成时，笔记正文会发往页面提示的模型服务。笔记复盘不会自动提交到 GitHub。

## 快速运行

在装好 Docker 的电脑上进入仓库根目录执行以下命令。本地模型需要宿主机运行 Ollama，可先用 `ollama pull qwen2.5:7b` 准备模型。

```sh
docker compose up -d --build
```

打开[学习复盘](http://127.0.0.1:8000/)，用内置示例或导入[这份笔记](study-review-agent/examples/sql-notes.md)，点击「生成复盘」。暂时没有模型也能查看分段预览。端口冲突、云端设置、数据备份和开发环境见[运行指南](study-review-agent/README.md)。

## 技术架构

| 模块 | 设计与实现 |
| --- | --- |
| [Vue 3 + TypeScript](study-review-agent/frontend/src/) | 浏览器读取文件并预览分段。生成期间可继续编辑，旧请求的结果不会覆盖新笔记。 |
| [FastAPI](study-review-agent/api_server.py) | 提供 Vue 页面、复盘接口和周报任务。周报生成先返回 HTTP 202 和任务编号，客户端轮询状态。 |
| [结构化输出](study-review-agent/note_classification.py) · [原文核对](study-review-agent/note_report.py) | Pydantic 检查 JSON 结构。程序用段落编号、逐字引文和换行符定位来源，无法定位的错误会被省略。若能确认问题但找不到修正原文，页面会保留问题并说明缺少依据。 |
| [模型连接](study-review-agent/note_models.py) · [配置存储](study-review-agent/profile_store.py) | 临时连接和保存配置分开。Fernet 加密配置后写入 SQLite，主密钥单独保存。旧版本请求返回 HTTP 409，避免误用其他窗口修改后的配置。 |
| [周报生成](study-review-agent/review_agent.py) · [任务持久化](study-review-agent/task_store.py) | 采集当周证据、检查报告结构并记录耗时和用量。任务状态保存在 SQLite，可在重启后按原编号查询。 |
| [报告存储](study-review-agent/reports_store.py) · [FastMCP](study-review-agent/mcp_reports_server.py) | 文件和 SQLite 使用相同读写接口。MCP 提供 `list_reports`、`read_report`、`search_reports` 三个只读工具。 |
| [Docker](Dockerfile) · [GitHub Actions](.github/workflows/ci.yml) | Node 构建前端，Python 镜像运行服务。提交时检查前端构建、笔记复盘、任务恢复、加密配置、报告存储、MCP 和站点构建。 |

**能力边界**　原文核对能判断引文是否存在、位置是否明确。模型仍可能误解语义，建议展开原文核对。应用面向本机单人使用，没有多用户鉴权。

## 学习记录

这个仓库也保留了我从 Python 基础到 Agent 应用开发的练习。课程参考 [awesome-agentic-ai-zh](https://github.com/WenyuChiou/awesome-agentic-ai-zh)，完整索引见[学习路线](LEARNING-ROUTE.md)。项目早期的[周报需求](study-review-agent/SPEC.md)、[HTTP 服务实验记录](study-review-agent/HTTP-PLAN.md)和 [MCP 排障笔记](notes/mcp-server-debugging.md)也保留在仓库里。

## 技能清单

### Stage 0 — Python 基础 ✅
变量/函数/类、async/await、错误处理、文件+JSON、requests API、YAML 配置。产出：GitHub API 调用、带 token 的 API 认证。

### Stage 1 — LLM 基础 ✅
- Python 调用 LLM API（Ollama 本机 + OpenAI 兼容协议，全程 $0）
- 亲手验证 token / context window / temperature；跨模型对比（8B vs 0.5B）
- 成本与延迟估算：本机 vs 云端 trade-off
- 排坑：推理模型 max_tokens / reasoning 字段（思考会吃掉 token，content 为空）
- exponential backoff retry 包装器

### Stage 2 — Prompt 设计 ✅
- System prompt / Few-shot（0-shot vs 3-shot 对比）/ CoT / Iterative Refinement
- 核心经验：prompt 颗粒度匹配模型能力；"只回 JSON"要给 schema + 明确禁止项

### Stage 3 — Tool Use & 第一个 Agent ✅
- **从零手写 ReAct 循环**（不用框架）：function calling → loop → 收尾
- 踩过并总结 3 个经典坑：assistant 消息必须接回（否则死循环）/ tool 消息带 tool_call_id / max_iter 安全网
- 错误是数据：工具返回 `{"error":..., "retry_hint":...}` 让模型自己恢复，而不是 raise
- 出口考核：不依赖参考代码独立写出完整 agent（`stage3-exam.py`）

### Stage 4 — Agent 框架 ✅
- workflow vs agent 的判断标准；multi-agent 4 信号（都不满足就别硬上，3-10x token）
- 5 个 pattern：Routing / Sequential / Parallel / Supervisor-Worker / Debate
- LangGraph / CrewAI / Smolagents / Pydantic AI 对比
- 工具输入归一化（同一坑踩 3 次后总结：中英文别名 + .lower()）

### Stage 5 — CLI Agent 生态 ✅
- 用 FastMCP 写 MCP server（stdio 协议、@mcp.tool、错误重试提示），出口考核设计了 study-review skill
- 分清 MCP（能力）/ Skill（行为）/ Plugin（打包）/ Subagent（独立 worker）
- AGENTS.md 五原则：可读 / 短 / 单一源 / 可验证 / 透明

### Stage 6 — Memory & RAG ✅
- 完整 RAG 流水线：chunk → embed（bge-m3）→ store → retrieve（余弦相似度）→ generate
- embedding 大小写敏感坑（ReAct≠React）→ 查询规范化
- Memory 三 Pattern：全塞 / 摘要+近 N 轮 / 向量检索；生产混用 2+3
- 出口考核：从零写出 RAG + 设计跨 session 复盘 agent 的 Memory 方案

### Stage 7 — 生产化 ✅
- Harness 8 元件逐个落地：loop / tool registry / context manager / safety / retry / telemetry / eval / cost
- **multi-agent 辩论**：Critic 独立验收——自己检查会自我称赞
- **Eval harness**：EVAL_CASES → 跑通过率，故意留会挂的用例证明 eval 能发现错误
- **Observability**：latency / token / trace / errors（@contextmanager 自动计时）
- **Streaming** 与 **成本优化**（prompt caching 省 90% 输入成本）

<details>
<summary>早期版本的工程实践与实验记录</summary>


1. **不依赖框架手写 ReAct 循环**，并能说清 assistant 接回、tool_call_id 配对、max_iter 三个坑为什么存在
2. **eval 先行**：每个 agent 都有量化验收（通过率 + 故意挂的用例），不信"看起来能跑"
3. **独立验收意识**：用 multi-agent 辩论做 Critic，避免自我称赞
4. **9 条踩坑记录**沉淀成工程直觉（见 [LEARNING-ROUTE.md §4](LEARNING-ROUTE.md)）：推理模型吃 token、工具输入归一化、embedding 大小写敏感、模型改数字要校验……
   - 另有 [`notes/mcp-server-debugging.md`](notes/mcp-server-debugging.md)：把踩过的坑**按「错误的性质」分类**（shell 转义 / 解析器格式要求 / 依赖会变的数据 / 平台隐式规则 / 测试盲区），并记录了**用变异测试衡量测试强度**的方法 —— 以及它第一次跑就暴露出自己测试盲区的过程
5. **成本敏感**：全路线用本机 Ollama $0 跑通，需要云端时先算 token 账
6. **学习过程全部 git 留痕**，每个练习带自我验证（assert）和观察记录
7. **会做重构**：毕业设计跑通后把通用 harness 抽成独立模块 `agent_kit.py`（8 个可复用零件）。关键动作是**参数化**——日志路径、报告标题、工具表都改成参数注入，否则通用模块会把业务信息硬编码进去；全程坚持「行为不变」原则，本地 / eval / 云端 / CI 四项验证全绿才提交（业务层代码减少 28%）
8. **把能力接成 MCP server**：周报通过标准 MCP 协议暴露给任意客户端（已实测挂载 WorkBuddy）；并用 stdio 端到端测试抓出「in-process 测试全绿但真 server 起不来」的**测试盲区** —— 测试要测「用户怎么用它」，不是「零件对不对」
9. **会交付，不只是会写**：把周报接成 MCP server（跨客户端可用）、构建成静态站点自动部署（独立 workflow、最小权限、并发控制、`.nojekyll` 这类平台细节），形成「采集 → 生成 → 进版本库 → 自动发布」的完整闭环
10. **会做服务化和分层重构**：抽出 `run_once()` 与共享模块 `reports_store.py`（4 处重复硬编码收敛为 1 处），并显式分出接口层 / 共享数据层 / 业务层 / 核心层 —— 接口层不含任何业务规则，所以后来加 HTTP 入口时业务层一行未改。抽 `run_once()` 时用「`--eval` 通过率 + 本地后端 + MCP 端到端 + CI」四项验证确认行为不变才提交
11. **会容器化，而且只为真跑过的结果背书**：Dockerfile 分层（依赖在前、代码在后）吃到构建缓存；`.dockerignore` 把构建上下文从 206 MB 压到 53 kB；compose 管端口、环境变量和报告目录的持久化挂载。上面两个 bug 都是「静态检查全绿但真跑就炸」，改完重跑才提交 —— 这也反过来说明：**「应该能跑」不是结论，是猜测**

</details>

## 仓库结构

```text
learn-ai-agent/
├── README.md                    # 本文件（作品集）
├── agent_kit.py                 # 可复用 harness：后端解析/计时/LLM记账/成本/遥测/工具注册/结构校验
├── LEARNING-ROUTE.md            # Stage 0-7 复习地图 + 代码模板 + 踩坑记录
├── Dockerfile                   # 容器镜像配方：分层缓存 / 装 git / exec 形式 CMD
├── docker-compose.yml           # 运行编排：端口映射 / 环境变量 / 周报和任务存储挂载
├── .dockerignore                # 排除密钥、数据库、构建产物和本地依赖
├── notes/                       # 工程笔记（MCP 跨宿主排障记录等）
├── study-review-agent/          # Vue 笔记复盘、FastAPI、自动周报、MCP 和周报站点
├── stage1-llm-basics/           # API 调用 / token / retry
├── stage2-prompt-eng/           # system / few-shot / CoT / refine
├── stage3-tool-use/             # 从零手写 ReAct agent
├── stage4-frameworks/           # 框架对比 / multi-agent pattern
├── stage5-claude-code/          # MCP server / AGENTS.md / Skill
├── stage6-memory-rag/           # RAG 流水线 / Memory 方案
├── stage7-production/           # eval / observability / streaming / cost
└── awesome-agentic-ai-zh/       # 课程参考仓库（上游克隆）
```

## 环境

- Python 3.11+ · openai SDK · FastMCP
- 本机模型：Ollama（qwen2.5:7b + bge-m3 embedding）
- 云端：任意 OpenAI 兼容 API（复盘 agent 可配置切换）
- 容器：Docker Desktop 4.94 / Engine 29.8.2（WSL2 后端），`docker compose up -d` 即可起服务
