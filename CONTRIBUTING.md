# 参与闻小鹊开发

遇到阅读、订阅或编辑问题，可在 [Issues](https://github.com/hard-rise/WenXiaoQue/issues) 附上复现步骤、预期行为、实际结果和浏览器版本。请先检查截图、地址栏和日志中的个人信息。安全问题请走[私下反馈渠道](SECURITY.md)。

## 离线检查

按 [README](README.md#快速开始) 安装依赖。在仓库根目录运行以下命令，校订规则测试会生成临时配置，无需模型密钥、SMTP 或正在运行的数据库。

```powershell
.\.venv\Scripts\python.exe scripts/check_reader.py
.\.venv\Scripts\python.exe -m ruff check backend
npm.cmd test --prefix frontend
npm.cmd run build --prefix frontend
```

修改周刊表达规则时，同时提交一个应该拦住的例子和一个应该放行的例子。对照[校订清单](AGENTS.md)，单独核实模型有没有把计划写成结果、把子集当成新增样本。

## 数据库测试

在本机 `.env` 中为 `TEST_DB_NAME` 指定独立的 MySQL 库，例如 `wenxiaoquetest`。DB_USER 需要在这个库上建表和执行迁移的权限。可由管理员预建空库，再使用 `--reuse-db`。测试会更改测试数据。请核对地址和库名，避免连接开发库、线上库或备份恢复库。

```powershell
.\.venv\Scripts\python.exe backend/manage.py check
.\.venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe -m pytest --reuse-db -ra
```

后端测试默认模拟邮件和模型。需要单独验证 SMTP 时，先阅读[投递指南](docs/真实订阅与域名上线.md)。真实发信命令不属于回归测试。

## 提交改动

- 从最新的 `main` 建分支，每次拉取请求解决一个问题，写明复现方法和验证结果。
- 数据结构改动要包含 Django 迁移文件。新增权限要同时测试允许和拒绝访问的场景。
- 改动阅读布局时附上桌面和手机效果图，使用示例数据。涉及接口或配置时更新对应文档和脱敏模板。
- 暂存文件后运行 `python scripts/check_distribution.py` 核对文件、链接和上游校验值，再检查 `git diff --cached --stat` 和 `git diff --cached`。拒绝提交真实邮件、会话、访问密钥、备份或课程资料。
- 如更新 Horizon 快照，请同步上游版本、文件摘要及许可证，并重新验证适配层。
