# Code Review Agent

软件工程 Homework 1 升级版。输入审查要求，Agent 通过受控只读工具链检索代码、追踪跨文件引用或聚焦 Git 变更，并由本地证据核验器把每一条核对过的引文标在源码旁。修改文件后，可用同一范围增量复审并导出 Markdown 报告。

## 先体验完整流程

Windows 需要 Python 3.10+ 及 Python Launcher（`py`）。项目仅使用 Python 标准库。解压后双击 **离线体验.bat**，浏览器自动打开 Mini Store，首次扫描无须密钥。其他系统在项目根目录执行以下命令（将 `py -3` 换成 `python3` 即可）：

```powershell
py -3 -B -m code_review_agent --demo --web --port 0 --open-browser --workspace examples/mini_store
```

1. 点击右侧高风险问题，定位到 `store/pricing.py` 第 11 行，查看原文、跨文件引用点（如 `tests/` 调用位置）、影响和修复建议。
2. 点击左下角的 **Agent 轨迹**，检查实际执行的只读工具链（`list_files` → `read_file` → `find_references`）。
3. 在示例副本中将 `discount = eval(formula)` 改成 `discount = Decimal(formula)`，保存并刷新文件，过期批注会自动隐藏。
4. 点击 **增量复审**，重新读取 1 个变更文件、沿用 6 个未变文件，问题由 4 项变为 3 项；在「复审变化」与「历史记录」中对照前后报告。
5. 在「审查设置」中可选择单文件或勾选 **仅审查 Git 变更文件（Diff 模式）**，也可点击 **导出报告** 保存 Markdown。

将自己的项目文件夹拖到 **离线体验.bat** 可直接做本地 Python AST 审查。示例包含刻意保留的缺陷，请勿用不可信输入运行示例。

## 使用 DeepSeek 或兼容接口

在项目根目录复制配置模板（已有 `.env` 时保留原配置），填写自己的密钥并核对服务地址、可用模型与思考模式参数：

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

将项目文件夹拖到 **启动Web界面.bat**，或运行命令行：

```powershell
py -3 -B -m code_review_agent --web --open-browser --workspace "待审项目路径"
py -3 -B -m code_review_agent --workspace "待审项目路径" --request "检查金额计算的边界条件" --verbose
py -3 -B -m code_review_agent --workspace "待审项目路径" --diff --verbose
py -3 -B -m code_review_agent --demo --workspace examples/mini_store
```

交互模式支持 `:diff`（仅审查 Git 变更）、`:recheck`（增量复审）、`:reset`（清空记忆）与 `:quit`。确认调用在线模型后，会将审查请求、历史摘要和工具返回的代码片段发送给所配服务，可能产生费用；提交作业包时切勿包含 `.env`。

## 使用边界

- 本机单用户服务。浏览器标签共享内存会话，最多保留最近 10 份报告，关闭服务后清空。
- 目录最多列 500 个文本文件；每轮计划最多 80 个离线 Python 文件或 40 个模型文件，快照上限 200 万字符，单文件上限 300 KB。
- 仅验证引用的源码行真实存在，不执行待审程序，也不替代单元测试。离线引擎覆盖 `PY001`–`PY009`（`eval`/`exec`、裸 `except`、可变默认参数、未保护除零、Shell 命令注入、不安全反序列化、SQL 字符串拼接、未用 `with` 的文件句柄、疑似硬编码凭据）及跨文件引用追踪；复杂跨函数数据流仍需人工或在线模型复核。
- 本地 Git 可选。`git_changed_files` 与 `git_diff` 仅对本地 Git 仓库生效，非 Git 目录不影响其他只读工具。

## 测试与设计

```powershell
py -3 -B -m unittest discover -s tests -v
```

- [设计说明](Design.md)：Agent 架构、7 项只读工具、证据核验、Git Diff 模式与增量复审设计。
- [验证记录](Verification.md)：V1 与当前版对照实验、自动化测试覆盖与未验证边界。
