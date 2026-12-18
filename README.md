# 学习复盘 Agent

[![CI](https://github.com/zkr05/learn-ai-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/zkr05/learn-ai-agent/actions/workflows/ci.yml)
[![每周复盘](https://github.com/zkr05/learn-ai-agent/actions/workflows/weekly-review.yml/badge.svg)](https://github.com/zkr05/learn-ai-agent/actions/workflows/weekly-review.yml)

**从零散笔记里找出学过什么、卡在哪里、最后怎么解决。** 在网页粘贴正文或导入 Markdown、TXT 文件，就能生成带原文行号的复盘。只写了“明天准备试试”的方法，不应算作已完成的修正。

[项目源码](study-review-agent/) · [运行与接口指南](study-review-agent/README.md) · [示例笔记](study-review-agent/examples/sql-notes.md) · [历史周报](https://zkr05.github.io/learn-ai-agent/)

## 一份笔记怎样变成复盘

下面是用本地 Ollama 和 `qwen2.5:7b` 生成的真实结果。第 3 行写了没人选的课也被算作 1 人，第 4 行记录了修正。展开「报错原文」能对照这两行，第 6 行的想法留在下一步建议里。

![左边是导入的 SQL 笔记，右边展开了错误来源和修正记录](study-review-agent/docs/result.png)

<details>
<summary>查看生成前的分段预览</summary>

![按空行分成三段，起始行分别是第 1、3、6 行](study-review-agent/docs/preview.png)

</details>

**如果只是打算修改呢？** 我把[示例笔记](study-review-agent/examples/sql-notes.md)第 4 行改成“准备改成 `COUNT(s.sno)` 再查，还没试”，用同一模型重新生成。两次结果都保留了第 3 行的问题，只有第一次列出了修正记录。

[离线测试](study-review-agent/test_notes_review.py)还模拟了模型从“准备试一下表别名，还没改”中只摘出“试一下表别名”的情况。[后端](study-review-agent/note_report.py)核对整句后，会保留报错，省略这条尚未尝试的修正。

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

## 开发记录

[周报需求](study-review-agent/SPEC.md) · [HTTP 服务设计](study-review-agent/HTTP-PLAN.md) · [MCP 排障笔记](notes/mcp-server-debugging.md) · [学习记录与课程参考](notes/learning-history.md)
