# 验证记录

## 原提交（V1）与当前版本的离线对照

在同一台 Windows 机器上，使用第一次提交包中的 `code` 目录作为 V1 基线，在独立临时工作区写入相同 `sample.py`，分别运行两个版本的 `--demo` 并核对报告是否定位到 `sample.py`：

| 样例 | 预期标记 | V1 | 当前版 |
| --- | --- | --- | --- |
| 动态执行表达式 | 是 | 是 | 是 |
| 裸异常捕获 | 是 | 是 | 是 |
| `return a / b` | 是 | 是 | 是 |
| `return total / count` | 是 | 否 | 是 |
| 可变列表默认参数 | 是 | 否 | 是 |
| 先检查 b 为零并抛出异常 | 否 | 是 | 否 |
| 注释包含 eval | 否 | 是 | 否 |
| 字符串包含 except: | 否 | 是 | 否 |
| 常量分母 2 | 否 | 否 | 否 |
| 只捕获 ValueError | 否 | 否 | 否 |

10 个回归样例中，V1 检出 `3/5`、误报 `3/5`；当前版检出 `5/5`、误报 `0/5`。可在本仓库根目录复现：

```powershell
py -3 -B tests/compare_versions.py "第一次提交解压后的code目录"
```

## 自动化测试覆盖（35/35 通过）

运行 `py -3 -B -m unittest discover -s tests -v`，共 **35 项测试全部通过**（保留全部 17 项 V1 原测试 + 13 项 V2 测试 + 5 项 V3 回归测试）：

- **证据与防幻觉**（`tests/test_review_v2.py`、`tests/test_review_v3.py`）：无读取拒收、错误行号/原文拒收、首次补证、前导空白规范化、审查中途改文件作废、超大返回拒入证据。
- **静态分析与去误报**（`tests/test_review_v3.py`）：正向 `if b != 0:` / `if b:` / 三元表达式 / `assert` / `try...except ZeroDivisionError` 零误报；`PY001`–`PY009`（`exec`、`shell=True`、`os.system`、`pickle.loads`、`yaml.load`、SQL 拼接、未关闭 `open`、硬编码凭据）检出与安全写法不误报。
- **多工具离线 Agent 与 Git Diff 模式**（`tests/test_review_v3.py`）：在 `examples/mini_store` 上自动触发 `find_references` 关联跨文件调用点并检出全部 4 项问题；在真实临时 Git 仓库中验证 `--diff` / `diff_only=True` 仅聚焦变更文件并调用 `git_changed_files` 与 `git_diff`，非 Git 或干净仓库返回清晰提示。
- **工具隔离、Web 接口与传输层**（`tests/test_tools.py`、`tests/test_web.py`、`tests/test_llm.py`）：路径越界与 `.env` 敏感文件拦截、同源 Host/Origin 校验、模拟 HTTP 响应与 Token 统计。

## 诚实边界（未实测项）

- 模型模式使用确定性模拟 HTTP 响应验证工具调用、补证与 Token 记账；本轮未消耗付费 API 额度执行真实线上模型评测，不从离线规则通过率推断在线模型对复杂业务逻辑的判别能力。
