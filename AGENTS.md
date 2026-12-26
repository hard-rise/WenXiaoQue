# 闻小鹊 · 周刊校订

在仓库根目录运行 `python scripts/check_reader.py`。本地与 CI 共用这条离线命令。

| 人工判断 | 自动检查与边界 |
|---|---|
| 读者第一次遇到这个术语，能说出它的意思吗？用具体动作解释。 | `reading.py` 的 `ReaderCopy` 在模型和单条编辑入口检查已知缩写。新增术语时补上会误判的反例。 |
| 留哪些数字，才能说清比较对象和结果？样本量、分母和变化幅度不能混淆。 | `check_figures` 限制数字组数。`test_reader_regression.py` 覆盖版本名、区间与比例，数字本身由编辑对照原文。 |
| 哪些研究限制会改变结论？保留样本、适用条件和证据归属。 | `SOURCE_NOTES` 统一生成来源说明，`check_source_note` 检查重复措辞。整期手写正文仍需编辑通读。 |

上述服务位于 `backend/core/services/`，测试位于 `backend/tests/`。
