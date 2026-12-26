# 闻小鹊 · WenXiaoQue

**一周 AI，准点报。** 一份可以自己架设的中文 AI 科普周刊，写给大学生和不在 AI 行业工作的读者。

一篇论文发布了，一个工具更新了，跟我有什么关系？闻小鹊把一周的报道按主题整理，每条先用 **50 字以内**说清发生了什么。感兴趣时，展开 **150 字以内**的解读，或直接读原文。

[快速开始](#快速开始) · [编辑第一期](#编辑第一期) · [架构与数据库](docs/架构与数据库.md) · [参与开发](CONTRIBUTING.md) · [MIT](LICENSE)

![闻小鹊首页，本期精选下方可按五个方向阅读](docs/images/front-page.png)

*上图使用本地示例数据。首次安装会创建五个栏目，首页在首期发布后显示新闻。*

## 从一条新闻到一期周刊

| 使用场景 | 在哪里操作 |
| --- | --- |
| 想用半分钟看懂一条新闻 | 在首页切换精选，或按公司与产品、数学、医疗、计算机技术、教育阅读。 |
| 只想在每周更新时收到提醒 | 验证邮箱，在「我的订阅」选择栏目。读者可以自行关闭邮件或退订。 |
| 记得上个月读过一篇文章 | 在往期按时间翻报，按栏目看周榜，或在收藏里搜索标题和解读。 |
| 要维护一份周刊 | 在编辑台核对来源、修改单条稿件，预览正文和收件范围后确认发布。 |

当期阅读和邮件订阅免费。单栏会员（4.9 元/月）可查看所选栏目的往期、周榜和收藏，全栏会员（9.9 元/月）覆盖五个栏目。开通和续期由用户申请、管理员审核，项目未接入在线收款。

## 快速开始

下面用 Windows PowerShell 启动本地阅读站、编辑台和后台工作进程。准备好 Git、Python 3.11、Node.js 24、MySQL 8.4。只想验证文字校订逻辑，可以直接运行[离线测试](CONTRIBUTING.md#离线检查)。

### 1. 安装依赖

```powershell
git clone https://github.com/hard-rise/WenXiaoQue.git
Set-Location WenXiaoQue
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
npm.cmd ci --prefix frontend
Copy-Item .env.example .env
```

### 2. 配置本地数据库

在 MySQL 中创建空库 `wenxiaoque`，使用 `utf8mb4` 和 InnoDB。为项目创建独立账号，授予该库的迁移及读写权限。运行集成测试时还需要[独立测试库](CONTRIBUTING.md#数据库测试)。

在本机打开 `.env`，填写 `DB_USER`、`DB_PASSWORD`、`DB_HOST` 和 `DB_PORT`。用下面的命令生成随机值，填入 `DJANGO_SECRET_KEY`。每个环境单独生成，保留 `.env` 在本机。

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(50))"
```

### 3. 初始化并启动

```powershell
.\.venv\Scripts\python.exe backend/manage.py migrate
.\.venv\Scripts\python.exe backend/manage.py createcachetable
.\.venv\Scripts\python.exe backend/manage.py seed_sources
.\.venv\Scripts\python.exe backend/manage.py bootstrap_local_admin
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

打开[本站首页](http://127.0.0.1:5173/)检查五个栏目，再打开[健康检查](http://127.0.0.1:8000/api/v1/health/)。首次生成的开发管理员凭据保存在 `runtime/admin-login.txt`。使用该账号登录后进入[编辑台](http://127.0.0.1:5173/manage)。

默认关闭模型调用和定时调度。验证邮件写入 `runtime/mail/`，可在本机打开邮件中的链接完成注册。修改配置后，等编辑台任务完成，再重启服务。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-local.ps1
```

## 编辑第一期

1. **选来源。** 新增来源默认停用。按[来源维护指南](docs/五栏目与信息源扩展.md)试采一条，检查正文、发布时间和栏目，再启用并采集。
2. **配置模型。** 默认支持通义千问。切换到 DeepSeek 时，把 [DeepSeek 示例](.env.deepseek.example)中的模型配置合并进本机 `.env`。填写对应密钥和当前单价，最后设置 `AI_ENABLED=true` 并重启。五个栏目默认共享每周 20 元预算。
3. **核稿。** 在编辑台选择素材所在周，分析并生成草稿。每栏每期最多 5 条。对照原文检查数字、证据来源和适用条件。选本周时要确认提前截稿时间。
4. **发布。** 保存稿件，再核对预览和收件范围。确认后系统按订阅生成投递任务。先用本地邮件预览验证，再按需[配置实际投递](docs/真实订阅与域名上线.md)。

[周刊审核](docs/周刊编辑与首期试用.md) · [首页精选](docs/读者与精选升级-20261123.md) · [发布故障排查](docs/发布与阅读维护.md)

## 项目结构

| 目录 | 职责 |
| --- | --- |
| [frontend](frontend/) | Vue 3、Vite。读者页面、移动端翻报和管理员编辑台。 |
| [backend](backend/) | Django、Django REST Framework。账号权限、采集、模型分析、审核与投递。 |
| [scripts](scripts/) | 开发环境启停、离线检查、订阅流程验收。 |
| [deploy](deploy/) | Docker Compose、Nginx、Gunicorn、定时任务与备份配置。 |
| [third_party/horizon](third_party/horizon/) | 固定版本的 Horizon 源码、许可证和文件校验清单。 |

MySQL 同时保存业务记录和任务队列。单机部署运行一个工作进程，调度器按北京时间排队。数据库由 [accounts](backend/accounts/migrations/) 和 [core](backend/core/migrations/) 的迁移文件创建。

[接口与路由](docs/接口与网站设计.md) · [本地 OpenAPI](http://127.0.0.1:8000/api/docs/) · [统计口径](docs/浏览与收藏统计.md) · [部署、备份与恢复](docs/部署迁移手册.md) · [安全反馈](SECURITY.md)

## 许可与致谢

闻小鹊原创代码采用 [MIT 许可证](LICENSE)。项目通过[适配层](backend/core/services/horizon.py)复用 [Horizon](https://github.com/Thysrael/Horizon) 的内容处理、网址检查及分析和去重提示。保留了[上游版本记录](third_party/horizon/UPSTREAM.json)与[原始许可](third_party/horizon/LICENSE)。

转载或分发新闻、论文和配图时，请遵循各来源的授权条件。
