# 学习复盘 Agent 使用指南

[回到项目介绍与演示](../README.md) · [SQL 示例](examples/sql-notes.md) · [查看周报文件](reports/)

## 从示例开始

在仓库根目录启动 Docker 服务后，导入 [sql-notes.md](examples/sql-notes.md)。这份笔记只有三段，分别记录学习内容、问题与修正、下一步计划。

- 生成前，预览应显示第 1、3、6 行。只要用空行分隔笔记即可，无需特定标题或模板。
- 生成后，检查错误引用能否定位到第 3 行，修正是否指向第 4 行。第 6 行是未来计划。
- 模型输出有波动。引用必须能在同段找到，若同一句在多行重复而无法定位，程序会舍弃这条引用。建议仍需人工判断。

## 用自己的笔记生成复盘

Vue 页面支持粘贴正文、导入一份 UTF-8 的 `.txt` 或 `.md` 笔记，也可以直接试用内置示例。复盘中的引用带有来源和行号。[原版页面](http://127.0.0.1:8000/legacy) 还支持多文件选择和复制 Markdown。

**选择模型**　新版网页默认使用本地 Ollama。打开「连接设置」并点击「测试连接」可以读取已安装的模型，默认使用 `qwen2.5:7b`。请选择支持对话和结构化输出的模型。

选择「云端 API」后，直接粘贴兼容 OpenAI 的 HTTPS 接口地址。默认使用 DeepSeek，可点「恢复默认」切回。请保留服务商指定的路径（如 `/v1`），粘贴完整地址时会自动去掉末尾的 `/chat/completions` 或 `/models`。确认提示中的目标地址后，再填该服务的 API Key。

「测试连接」会向目标服务发送密钥并读取模型列表，不发送笔记。如果服务不支持列出模型，可手动填写模型名。点击「云端生成」才会把带编号的笔记正文发给所选服务，可能产生费用。模型需要支持 Chat Completions 和 JSON 输出，连接成功不保证能完成复盘。两种模式不会自动互相回退。

**临时连接**　网页通过本机 FastAPI 转发密钥，与 GitHub 周报的密钥相互独立。临时连接不会把密钥写入数据库或浏览器存储。切回本地、更换服务、刷新页面或点击「清除密钥」会清空临时密钥。

**保存配置**　在「连接设置」填好模型、配置名称和云端所需的 API Key，点击「保存配置」。保存本身不会调用云端。网页刷新后默认使用本地临时连接，从下拉列表选择已保存的配置即可复用。修改时留空沿用旧密钥，填新密钥并保存即可替换。更换服务地址需新建连接。删除配置不会吊销服务商的 API Key。

后端用 Fernet 加密整条配置，SQLite 只保存随机编号和密文。测试、生成时网页提交编号和版本号，后端解密并调用模型，接口不会返回已保存的密钥。此功能仅供本机单人使用。能访问本机服务的人也能使用已保存的配置，切勿将服务公开或在共享设备上保存密钥。

| 运行方式 | 配置数据库 | 首次保存时生成的主密钥 |
| --- | --- | --- |
| Docker Compose | `profile-data` 卷内的 `/app/profile-data/profiles.db` | `profile-keys` 卷内的 `/app/profile-keys/profiles.key` |
| 直接运行 Python | `study-review-agent/.local/profiles.db` | 用户主目录下的 `.study-review-agent/profiles.key` |

可用 `STUDY_PROFILE_DB` 和 `STUDY_PROFILE_KEY_FILE` 分别指定路径。两种启动方式默认各用一套配置。请分开保管和备份数据库与主密钥，丢失原主密钥就无法解密。重建容器时保留原 Compose 项目名和两个卷，避免执行 `docker compose down -v`。可在 `study-review-agent` 中运行 `python test_profiles.py` 做离线测试。

默认允许粘贴公网 HTTPS 服务域名，不接受 IP 地址、内网地址或包含凭据、查询参数的链接。部署者可用 `NOTES_CLOUD_URLS` 限制服务范围。设置后仅允许 DeepSeek、OpenAI 的默认接口和指定的接口根地址，多个用英文逗号分开。仅在使用可信 Fake-IP 代理的本机环境中，可设置 `NOTES_FAKE_IP=1` 以允许域名解析至代理使用的 `198.18.0.0/15` 地址段。环境变量修改后需重新创建容器或重启后端。

**Docker 启动**　启动 Docker Desktop。本地模式还需在宿主机启动 Ollama 并准备好模型。从仓库根目录执行以下命令。

```sh
docker compose up -d --build
```

打开[复盘网页](http://127.0.0.1:8000/)，也可访问[健康检查](http://127.0.0.1:8000/health)。默认仅允许本机访问。若 8000 被占用，可先在 PowerShell 执行 `$env:STUDY_PORT = "8001"`，然后启动并访问 [8001 端口](http://127.0.0.1:8001/)。容器内部仍监听 8000。

构建时，Node 安装锁定的依赖并执行 `npm run build`。Docker 把生成的 `dist` 复制到 Python 镜像。运行时，FastAPI 提供首页、`/assets/` 下的静态文件和 `POST /notes/review`。使用本地模型时，容器通过 `host.docker.internal:11434` 访问它。修改前端源码后重新构建即可更新页面。

**本地开发**　在仓库根目录启动 Python 服务。

```sh
python -m pip install -r study-review-agent/requirements.txt
python -m uvicorn api_server:app --app-dir study-review-agent --host 127.0.0.1 --port 8000
```

在另一个终端进入 `study-review-agent/frontend`，依次运行 `npm ci` 和 `npm run dev`。Vite 开发服务器把笔记请求转发到本机 8000 端口。若想用 FastAPI 直接提供 Vue 页面，在前端目录先运行 `npm run build` 并重启 Python 服务。缺少打包后的首页或资源目录时，FastAPI 首页会回退到原版页面。

笔记复盘接口 `POST /notes/review` 可以在没有 Git 历史和旧周报的目录中运行。

## 调用接口

[Swagger 文档](http://127.0.0.1:8000/docs)可以查看请求和响应格式。使用 HTTP 客户端向 `POST /notes/review` 发送下列 JSON 即可调用本地模型，返回值含 `paragraph_count`、`report` 和 `markdown`。

```json
{
  "notes": [
    {"name": "学习.md", "text": "今天学习了 SQL。\n\n在 WHERE 中写聚合函数时报错。\n移到 HAVING 后运行成功。"}
  ],
  "connection": {"mode": "local", "model": "qwen2.5:7b"}
}
```

| 接口 | 用法 |
| --- | --- |
| `GET /notes/models/config` | 读取本地默认模型名。 |
| `POST /notes/models/test` | 读取模型列表。请求体直接传连接对象，无需笔记。 |
| `GET /notes/profiles`、`POST /notes/profiles` | 列出配置或创建配置。创建时传 `name` 和 `connection`，云端密钥用 Bearer 请求头传递。 |
| `PUT /notes/profiles/{id}?revision=1`、`DELETE /notes/profiles/{id}?revision=1` | 更新或删除，版本号使用列表中的实际值。 |
| `POST /report`、`GET /tasks/{id}` | 后台生成 Git 仓库周报，按编号轮询。查询返回 `done` 或 `error` 时停止轮询。 |
| `GET /reports`、`GET /reports/{week}` | 列出历史报告或读取指定周次，例如 `2026-W41`。 |

使用已保存的连接时，连接对象只需传 `profile_id` 和 `revision`，分别取自列表的 `id` 和 `revision`，无需再次发送密钥。返回 409 时重新加载配置并核对后再提交。422 通常表示输入或配置需要修改，生成时的 502 表示模型调用或返回内容出现问题。

## 周报与笔记各自保存了什么

网页刷新会重置笔记和复盘结果。历史周报默认保存在 `reports/`，可用 `STUDY_STORE=sqlite` 切换到 SQLite，旧报告迁移见 [migrate_to_sqlite.py](migrate_to_sqlite.py)。报告存储、后台任务、模型配置相互独立。

任务状态和结果写入独立的 SQLite 文件。仍用 `POST /report` 创建任务，用返回的 ID 轮询 `GET /tasks/{id}`。本地默认使用 `study-review-agent/.local/tasks.db`，可用 `STUDY_TASK_DB_PATH` 覆盖；Compose 将任务库单独挂载到 `task-data` 卷。保留数据库文件或数据卷时，服务重启后仍可查询已完成或失败的任务。SQLite 任务库不改变周报的存储配置。

本地复现：在仓库根目录运行 `docker compose up -d --build`，用 `/docs` 创建一条任务，等它完成后记下 ID。运行 `docker compose restart api`，再查原来的 `GET /tasks/{id}`。重新创建容器时也要保留 `task-data` 卷。

当前后台执行器按单实例、单 worker 运行。重启时把未结束的任务标成失败，需要重新提交。任务没有自动清理、并发上限或接口鉴权，适用于本地演示。

命令行或周报 API 的 `auto` 模式会先探测本地服务，失败时尝试使用服务端设置的云端模型。笔记网页不使用这个模式。定时任务和站点构建分别见 [weekly-review.yml](../.github/workflows/weekly-review.yml) 和 [pages.yml](../.github/workflows/pages.yml)。

## 本地验证

在仓库根目录安装依赖后执行以下命令。测试使用临时文件和模拟模型响应，不会消耗云端额度。

```sh
cd study-review-agent
python test_notes_review.py
python test_profiles.py
python test_workspace.py
python test_task_persistence.py
python test_weekly_evidence.py
python test_store_contract.py
python test_mcp_reports.py
python build_reports_site.py
cd frontend
npm ci
npm run build
```

真实模型验收请另外运行开头的 SQL 示例。离线测试通过仅能确认程序行为，不能保证不同模型对笔记的理解完全一致。
