# Personal-KB

个人知识库与 AI 自动归纳系统。单用户、单容器、SQLite 落盘，保存笔记后自动调用 DeepSeek 生成摘要和标签。

技术栈：Python 3.11 · FastAPI · SQLAlchemy 2.x · SQLite · Jinja2 · 原生 CSS · marked.js（CDN）· Docker Compose · GitHub Actions。

---

## 目录结构

```
my-kb/
├── .env.example              # 环境变量模板（复制为 .env）
├── .gitignore / .dockerignore
├── requirements.txt          # 运行依赖
├── requirements-dev.txt      # 测试依赖（不进镜像）
├── Dockerfile
├── docker-compose.yml
├── main.py                   # FastAPI 入口 + 全部路由
├── database.py               # 引擎 / 会话 / get_db 依赖
├── models.py                 # Note ORM 模型
├── services/
│   ├── __init__.py
│   └── ai.py                 # DeepSeek 摘要生成 + 后台任务
├── templates/
│   ├── base.html             # 公共骨架
│   ├── index.html            # 列表 + 搜索 + 标签筛选
│   ├── edit.html             # 新建 / 编辑
│   └── detail.html           # 详情（摘要 / 标签 / Markdown 渲染）
├── static/style.css
├── data/                     # SQLite 挂载目录（gitignore，运行时自动创建）
├── scripts/
│   ├── backup.sh             # 备份 + 上传 OSS + 清理
│   ├── crontab.example       # 定时任务示例
│   ├── dev_local.sh          # 本地启动（Linux/macOS）
│   └── dev_local.ps1         # 本地启动（Windows）
├── deploy/nginx/my-kb.conf   # Nginx 反代 + HTTPS 示例
├── tests/                    # pytest 冒烟测试
└── .github/workflows/deploy.yml
```

---

## 一、快速开始（本地）

前置：Python 3.10+（推荐 3.11）。

```bash
cd my-kb
cp .env.example .env          # Windows: copy .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY（留空也能跑，只是不生成摘要）

python -m venv .venv
# Windows:  .\.venv\Scripts\Activate.ps1
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000> 即可使用，接口文档在 <http://127.0.0.1:8000/docs>。

也可以用一键脚本：

| 平台 | 命令 |
| :-- | :-- |
| Windows | `.\scripts\dev_local.ps1` |
| Linux/macOS | `bash scripts/dev_local.sh` |

---

## 二、环境变量

| 变量 | 默认值 | 说明 |
| :-- | :-- | :-- |
| `DATABASE_URL` | `sqlite:///./data/kb.db` | 容器内被 compose 覆盖为 `sqlite:////app/data/kb.db` |
| `DEEPSEEK_API_KEY` | 空 | 留空则跳过 AI 调用，其它功能不受影响 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | |
| `DEEPSEEK_MODEL` | `deepseek-chat` | |
| `AI_TIMEOUT` | `30` | 请求超时（秒） |
| `AI_MAX_TOKENS` | `512` | 限制输出长度，控制成本 |
| `AI_MAX_INPUT_CHARS` | `6000` | 送入模型的正文字符上限 |
| `KB_USERNAME` | `admin` | HTTP Basic Auth 用户名 |
| `KB_PASSWORD` | 空 | **留空 = 关闭应用层鉴权**（此时必须靠 Nginx 保护） |
| `LOG_LEVEL` | `INFO` | |
| `IMAGE` | `ghcr.io/your-github-user/my-kb:latest` | compose 拉取用的镜像名，服务器上必填 |
| `OSS_BUCKET` / `OSS_PREFIX` / `OSS_ENDPOINT` | 空 / `my-kb` / 空 | 备份上传用，仅 `backup.sh` 读取 |

---

## 三、路由一览

| 方法 | 路径 | 说明 |
| :-- | :-- | :-- |
| GET | `/` | 列表页，支持 `?q=关键词` 和 `?tag=标签` |
| GET | `/new` | 新建页 |
| POST | `/save` | 保存新笔记 → 303 跳详情，后台排队 AI 任务 |
| GET | `/note/{id}` | 详情页 |
| GET | `/edit/{id}` | 编辑页 |
| POST | `/update/{id}` | 更新笔记 → 后台重跑 AI 任务 |
| POST | `/delete/{id}` | 删除笔记 → 303 回列表 |
| GET | `/healthz` | 健康检查，容器 HEALTHCHECK 用 |
| GET | `/docs` | Swagger UI |

---

## 四、分阶段验证清单

### M1 · CRUD

```bash
uvicorn main:app --reload
```

- [ ] `/` 显示「还没有笔记」
- [ ] `/new` 写一篇含 Markdown 的笔记，保存后跳到 `/note/1`
- [ ] 详情页正文被正确渲染成 HTML（标题、列表、代码块）
- [ ] `/edit/1` 改标题和正文，保存后生效
- [ ] 删除后回列表，`/note/1` 返回 404
- [ ] `data/kb.db` 已生成

自动化验证：

```bash
pip install -r requirements-dev.txt
pytest -q          # 预期 12 passed
```

### M2 · AI 摘要

- [ ] `.env` 填好 `DEEPSEEK_API_KEY`，重启服务
- [ ] 保存新笔记 → 详情页摘要区几秒内自动出现摘要和 3~6 个标签（页面会自动刷新一次）
- [ ] `docker compose logs` / 终端日志出现「AI 摘要生成成功」
- [ ] 把 Key 改错 → 日志出现「AI 摘要生成失败，已降级为空摘要」，但保存笔记依然成功
- [ ] 把 `DEEPSEEK_API_KEY` 留空 → 日志出现「未配置，跳过」，功能不受影响

### M3 · 搜索与标签筛选

- [ ] `?q=FastAPI` 能命中标题、正文、摘要、标签里的内容
- [ ] 点标签 chip 只显示该标签的笔记（`SQL` 不会误命中 `SQLite`）
- [ ] 关键词 + 标签可叠加，右上「清除」可复位

### M4 · Docker

```bash
docker compose build
docker compose up -d
docker compose ps                       # STATUS 应为 healthy
curl http://127.0.0.1:8000/healthz      # {"status":"ok"}
docker compose logs -f app
```

- [ ] 在容器里建一篇笔记，`docker compose down && docker compose up -d` 后数据仍在（volume 生效）
- [ ] `docker stats kb-app` 内存占用 < 100M

### M5 · ECS 手动部署

见下一节「服务器部署」。

### M6 · CI/CD

- [ ] 推送代码到 `main`，Actions 出现 `Build & Deploy` 且三步全绿
- [ ] ECS 上 `docker compose ps` 显示新镜像已启动，`/healthz` 返回 ok

### M7 · 备份

```bash
sudo bash scripts/backup.sh
ls -lh /opt/my-kb/backup/            # 出现 kb_YYYY-MM-DD_HHMMSS.db.gz 和 kb_latest.db.gz
```

- [ ] `crontab -e` 粘贴 `scripts/crontab.example` 内容
- [ ] 次日检查 `/var/log/kb-backup.log` 有「备份结束 ✅」
- [ ] OSS 控制台能看到对象（配了 `OSS_BUCKET` 且装了 `ossutil`）

---

## 五、服务器部署（M5）

假设部署目录 `/opt/my-kb`。

**1. 装 Docker**

```bash
curl -fsSL https://get.docker.com | sh
sudo systemctl enable --now docker
sudo usermod -aG docker $USER    # 重新登录生效
```

**2. 放 compose 文件与配置**

```bash
sudo mkdir -p /opt/my-kb && cd /opt/my-kb
# 上传 docker-compose.yml，或 git clone 整个仓库后只用 compose 文件
mkdir -p data backup
sudo nano .env
```

`.env` 至少要有（注意 `IMAGE` 和 `KB_PASSWORD`）：

```ini
IMAGE=ghcr.io/your-github-user/my-kb:latest
DEEPSEEK_API_KEY=sk-xxxxxxxx
KB_USERNAME=admin
KB_PASSWORD=换成你的强密码
OSS_BUCKET=你的bucket
OSS_PREFIX=my-kb
OSS_ENDPOINT=oss-cn-hangzhou.aliyuncs.com
```

**3. 起服务**

```bash
docker compose pull app
docker compose up -d
curl http://127.0.0.1:8000/healthz
```

**4. Nginx + HTTPS**

```bash
sudo apt-get update && sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo cp deploy/nginx/my-kb.conf /etc/nginx/conf.d/my-kb.conf
sudo nano /etc/nginx/conf.d/my-kb.conf     # 改 server_name 为你的域名
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d kb.example.com
```

阿里云安全组只放行 80/443，**不要**放行 8000（compose 里已把端口绑定在 `127.0.0.1`）。

---

## 六、CI/CD 配置（M6）

仓库 **Settings → Secrets and variables → Actions** 添加：

| Secret | 说明 |
| :-- | :-- |
| `ECS_HOST` | 服务器公网 IP |
| `ECS_USER` | SSH 用户，如 `root` |
| `ECS_SSH_KEY` | SSH 私钥全文（建议单独生成一把专用密钥） |
| `ECS_PORT` | SSH 端口，可留空（默认 22） |
| `ECS_APP_DIR` | 部署目录，如 `/opt/my-kb` |
| `REGISTRY_USER` | 镜像仓库用户名（GHCR 用 GitHub 用户名） |
| `REGISTRY_TOKEN` | 镜像仓库密码 / PAT（GHCR 需要 `read:packages`） |

生成专用 SSH 密钥：

```bash
ssh-keygen -t ed25519 -C "github-actions-deploy" -f ~/.ssh/kb_deploy -N ""
cat ~/.ssh/kb_deploy.pub >> ~/.ssh/authorized_keys   # 在服务器上追加
# 把 kb_deploy 私钥全文填进 ECS_SSH_KEY
```

> **国内 ECS 拉 GHCR 可能很慢或被墙**。若 `docker compose pull` 超时，改用阿里云 ACR：
> 把 `.github/workflows/deploy.yml` 里 login 步骤的 registry 改成
> `registry.cn-hangzhou.aliyuncs.com`，账号密码换成 `ACR_USERNAME` / `ACR_PASSWORD`，
> `IMAGE` 改成 `registry.cn-hangzhou.aliyuncs.com/<命名空间>/my-kb:latest`。

---

## 七、备份与恢复（M7）

**装 ossutil**（上传 OSS 用，不装则只留本地备份）：

```bash
curl -fsSL https://gosspublic.alicdn.com/ossutil/install.sh | bash
ossutil config      # 按提示填 AccessKeyId / AccessKeySecret / Endpoint
```

**首次手动跑一次**：

```bash
sudo chmod +x /opt/my-kb/scripts/backup.sh
sudo DB_PATH=/opt/my-kb/data/kb.db BACKUP_DIR=/opt/my-kb/backup ENV_FILE=/opt/my-kb/.env \
     bash /opt/my-kb/scripts/backup.sh
ls -lh /opt/my-kb/backup/
```

**加定时任务**：

```bash
crontab -e     # 粘贴 scripts/crontab.example 里的内容
tail -f /var/log/kb-backup.log
```

**恢复**：

```bash
cd /opt/my-kb
docker compose down
gunzip -c backup/kb_latest.db.gz > data/kb.db
docker compose up -d
```

**从 OSS 恢复**：`ossutil cp oss://<bucket>/my-kb/kb_2025-01-01_033000.db.gz ./` 再按上面两步解压。

---

## 八、与设计方案的两处实现取舍

1. **AI 失败时不覆盖已有摘要**。方案写的是「summary/tags 置空」，实现里改成「保持不变 + 打日志」。新建笔记本身就为空，效果一致；更新笔记时避免一次临时 API 抖动把之前生成好的摘要清掉。想严格按方案来，把 `services/ai.py` 里 `run_summary_job` 的早返回删掉即可。
2. **时间用本地时间而非 SQLite 的 UTC**。`models.py` 的 `_now()` 取 `datetime.now()`，容器带 `TZ=Asia/Shanghai`，所以页面时间戳是北京时间。`server_default=func.now()` 保留着，仅作裸 SQL 插入时的兜底。

其余保持方案原样：单容器、无 Redis/Celery、无前端构建链、无多用户体系。

---

## 九、已知限制与后续可做

- **搜索用 `LIKE '%kw%'`**：数据量小够用，中文无需分词配置。笔记上千篇后若嫌慢，可加 SQLite FTS5 虚表：
  ```sql
  CREATE VIRTUAL TABLE notes_fts USING fts5(title, content, content='notes', content_rowid='id', tokenize='unicode61');
  ```
  再用触发器同步，并把 `main.py` 中关键词搜索改为 `notes_fts MATCH :q`。中文若需要更准的切词，可在写入前用 jieba 预处理再过一层 FTS5。
- **Markdown 渲染在前端**，`marked.js` 走后 CDN，离线环境会降级成纯文本（已做兜底）。未做 HTML 净化（未引 DOMPurify），因为只有你自己能写笔记；万一以后要开放输入，务必先加净化。
- **单 worker 运行**：`uvicorn` 默认 1 进程，符合 SQLite 与 BackgroundTasks 的使用方式，不要加 `--workers`。
- **备份只在备份成功时才知道成功**。建议偶尔手动 `gunzip -c` 一份备份到临时库，用 `sqlite3 tmp.db "select count(*) from notes;"` 验证能真正读出来。
