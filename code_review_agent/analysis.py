"""Local Python AST analyzer. Never imports or executes target source code."""

from __future__ import annotations

import ast
import re
from typing import Any

SHELL_CALLS = {"run", "Popen", "call", "check_call", "check_output"}
UNSAFE_DESERIALIZE_MODULES = {"pickle", "cPickle", "marshal"}
SQL_METHODS = {"execute", "executemany"}
SECRET_NAME_PATTERN = re.compile(
    r"(?:^|_)(?:api_key|secret|secret_key|password|passwd|access_token|auth_token|private_key)(?:$|_)",
    re.IGNORECASE,
)
PLACEHOLDER_SUBSTRINGS = (
    "replace",
    "example",
    "dummy",
    "changeme",
    "your_",
    "your-",
    "placeholder",
    "unused",
    "test",
    "mock",
    "xxxx",
    "****",
)


def _is_zero_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) in (int, float) and node.value == 0


def _test_checks_zero(test: ast.AST, var_name: str) -> bool:
    """Return True when `test` evaluates to True iff `var_name` is zero/falsy."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return isinstance(test.operand, ast.Name) and test.operand.id == var_name
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        op = test.ops[0]
        left, right = test.left, test.comparators[0]
        if isinstance(left, ast.Name) and left.id == var_name and _is_zero_constant(right):
            return isinstance(op, (ast.Eq, ast.LtE))
        if _is_zero_constant(left) and isinstance(right, ast.Name) and right.id == var_name:
            return isinstance(op, (ast.Eq, ast.GtE))
    return False


def _test_checks_nonzero(test: ast.AST, var_name: str) -> bool:
    """Return True when `test` guarantees `var_name` is non-zero when True."""
    if isinstance(test, ast.Name) and test.id == var_name:
        return True
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return any(_test_checks_nonzero(value, var_name) for value in test.values)
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        op = test.ops[0]
        left, right = test.left, test.comparators[0]
        if isinstance(left, ast.Name) and left.id == var_name and _is_zero_constant(right):
            return isinstance(op, (ast.NotEq, ast.Gt, ast.Lt))
        if _is_zero_constant(left) and isinstance(right, ast.Name) and right.id == var_name:
            return isinstance(op, (ast.NotEq, ast.Lt, ast.Gt))
    return False


def _writes_name(node: ast.AST, var_name: str) -> bool:
    return any(
        isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store) and child.id == var_name
        for child in ast.walk(node)
    )


def _is_early_exit_guard(statement: ast.AST, var_name: str) -> bool:
    if isinstance(statement, ast.Assert):
        return _test_checks_nonzero(statement.test, var_name)
    if not isinstance(statement, ast.If) or not statement.body:
        return False
    if not isinstance(statement.body[-1], (ast.Return, ast.Raise, ast.Continue, ast.Break)):
        return False
    return _test_checks_zero(statement.test, var_name)


def _catches_zero_division(try_node: ast.Try) -> bool:
    for handler in try_node.handlers:
        if handler.type is None:
            return True
        targets = (
            handler.type.elts
            if isinstance(handler.type, ast.Tuple)
            else [handler.type]
        )
        for target in targets:
            if isinstance(target, ast.Name) and target.id in {
                "ZeroDivisionError",
                "ArithmeticError",
                "Exception",
            }:
                return True
    return False


def _is_zero_guarded(node: ast.BinOp, parents: dict[ast.AST, ast.AST]) -> bool:
    """Check whether a variable divisor is guarded by an early exit, branch, ternary, or try."""
    if not isinstance(node.right, ast.Name):
        return True
    var_name = node.right.id
    child: ast.AST = node

    while child in parents:
        parent = parents[child]

        if isinstance(parent, ast.IfExp):
            if child is parent.body and _test_checks_nonzero(parent.test, var_name):
                return True
            if child is parent.orelse and _test_checks_zero(parent.test, var_name):
                return True

        if isinstance(parent, ast.Try) and child in parent.body and _catches_zero_division(parent):
            return True

        for field in ("body", "orelse"):
            block = getattr(parent, field, None)
            if isinstance(block, list) and child in block:
                reassigned = False
                for previous in reversed(block[: block.index(child)]):
                    if _is_early_exit_guard(previous, var_name):
                        return True
                    if _writes_name(previous, var_name):
                        reassigned = True
                        break
                if reassigned:
                    return False
                if isinstance(parent, ast.If):
                    if field == "body" and _test_checks_nonzero(parent.test, var_name):
                        return True
                    if field == "orelse" and _test_checks_zero(parent.test, var_name):
                        return True

        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            break
        child = parent

    return False


def _enclosing_symbol(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str | None:
    current: ast.AST = node
    while current in parents:
        current = parents[current]
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return current.name
    return None


def _is_inside_with_context(call: ast.Call, parents: dict[ast.AST, ast.AST]) -> bool:
    current: ast.AST = call
    while current in parents:
        parent = parents[current]
        if isinstance(parent, ast.withitem) and current is parent.context_expr:
            return True
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Return)):
            return isinstance(parent, ast.Return)
        current = parent
    return False


def _is_dynamic_sql_arg(arg: ast.AST) -> bool:
    if isinstance(arg, ast.JoinedStr):
        return True
    if isinstance(arg, ast.BinOp) and isinstance(arg.op, (ast.Add, ast.Mod)):
        return any(
            isinstance(side, ast.Constant) and isinstance(side.value, str)
            for side in (arg.left, arg.right)
        )
    if (
        isinstance(arg, ast.Call)
        and isinstance(arg.func, ast.Attribute)
        and arg.func.attr == "format"
        and isinstance(arg.func.value, ast.Constant)
        and isinstance(arg.func.value.value, str)
    ):
        return True
    return False


def _looks_like_real_secret(value: str) -> bool:
    cleaned = value.strip()
    if len(cleaned) < 8 or " " in cleaned:
        return False
    lowered = cleaned.lower()
    if any(marker in lowered for marker in PLACEHOLDER_SUBSTRINGS):
        return False
    return True


def inspect_python(path: str, source: str) -> list[dict[str, Any]]:
    """Run deterministic Python AST checks without importing or executing code."""
    tree = ast.parse(source)
    lines = source.splitlines()
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    findings: list[dict[str, Any]] = []

    def add(
        node: ast.AST,
        rule: str,
        severity: str,
        title: str,
        impact: str,
        suggestion: str,
    ) -> None:
        lineno = getattr(node, "lineno", 1)
        if not 1 <= lineno <= len(lines):
            return
        finding: dict[str, Any] = {
            "path": path,
            "line": lineno,
            "quote": lines[lineno - 1],
            "rule": rule,
            "severity": severity,
            "title": title,
            "impact": impact,
            "suggestion": suggestion,
        }
        symbol = _enclosing_symbol(node, parents)
        if symbol:
            finding["symbol"] = symbol
        findings.append(finding)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
                if func_name == "eval":
                    add(
                        node,
                        "PY001",
                        "高",
                        "直接执行 eval 表达式",
                        "输入一旦来自外部，表达式就可能执行任意 Python 代码。",
                        "只需要数值时用 Decimal 或 ast.literal_eval 解析；需要运算时限制允许的运算符。",
                    )
                elif func_name == "exec":
                    add(
                        node,
                        "PY001",
                        "高",
                        "直接执行 exec 动态代码",
                        "exec 会在当前命名空间动态执行任意代码，外部输入可导致代码注入。",
                        "改用显式函数分发映射表或受限解析器，避免运行时拼接和执行代码字符串。",
                    )
                elif func_name == "open" and not _is_inside_with_context(node, parents):
                    add(
                        node,
                        "PY008",
                        "中",
                        "未使用 with 管理文件句柄",
                        "异常提前退出时文件句柄可能无法及时关闭，导致资源泄漏或写入未刷新。",
                        "改用 `with open(...) as fp:` 上下文管理器自动关闭文件。",
                    )
            elif isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                owner = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                if owner == "subprocess" and attr in SHELL_CALLS:
                    if any(
                        kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                        for kw in node.keywords
                    ):
                        add(
                            node,
                            "PY005",
                            "高",
                            "subprocess 启用了 shell=True",
                            "通过系统 Shell 解析命令字符串，参数含特殊字符时可能引发命令注入。",
                            "移除 shell=True，改用参数列表形式传参（如 `subprocess.run(['cmd', arg])`）。",
                        )
                elif owner == "os" and attr in {"system", "popen"}:
                    add(
                        node,
                        "PY005",
                        "高",
                        f"使用 os.{attr} 执行系统命令",
                        "命令经由系统 Shell 解释执行，拼接外部输入存在命令注入风险且难以控制超时。",
                        "改用 `subprocess.run([...], check=True)` 并显式传递参数列表与超时时间。",
                    )
                elif owner in UNSAFE_DESERIALIZE_MODULES and attr in {"load", "loads"}:
                    add(
                        node,
                        "PY006",
                        "高",
                        f"不安全的反序列化调用 {owner}.{attr}",
                        "反序列化不可信数据可能触发任意代码执行。",
                        "改用 JSON 等纯数据格式交换数据，避免对外部输入使用 pickle/marshal。",
                    )
                elif owner == "yaml" and attr == "load":
                    has_safe_loader = any(
                        kw.arg == "Loader"
                        and (
                            (isinstance(kw.value, ast.Name) and "Safe" in kw.value.id)
                            or (isinstance(kw.value, ast.Attribute) and "Safe" in kw.value.attr)
                        )
                        for kw in node.keywords
                    )
                    if not has_safe_loader:
                        add(
                            node,
                            "PY006",
                            "高",
                            "yaml.load 未指定 SafeLoader",
                            "未限定安全加载器时，恶意 YAML 载荷可能构造任意 Python 对象。",
                            "改用 `yaml.safe_load(...)` 或显式传入 `Loader=yaml.SafeLoader`。",
                        )
                elif attr in SQL_METHODS and node.args and _is_dynamic_sql_arg(node.args[0]):
                    add(
                        node,
                        "PY007",
                        "高",
                        "SQL 语句疑似使用字符串拼接",
                        "将变量直接拼接进 SQL 文本可能触发 SQL 注入或特殊字符语法错误。",
                        "改用参数化占位符查询（如 `cursor.execute('SELECT ... WHERE id = ?', (user_id,))`）。",
                    )

        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            add(
                node,
                "PY002",
                "低",
                "捕获所有异常",
                "裸 except 会掩盖编程错误，甚至吞掉用户中断。",
                "仅捕获预期的异常类型，让其他错误继续向上传递。",
            )

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in [*node.args.defaults, *node.args.kw_defaults]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    add(
                        default,
                        "PY003",
                        "中",
                        "可变对象作为默认参数",
                        "多次调用会共享同一个对象，前一次的数据可能留到下一次。",
                        "将参数默认值改为 None，在函数内部创建新对象。",
                    )

        elif (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod))
            and isinstance(node.right, ast.Name)
            and not _is_zero_guarded(node, parents)
        ):
            add(
                node,
                "PY004",
                "中",
                "没有处理除数为零",
                f"当前代码块未见对 {node.right.id} 的零值保护，传入 0 可能触发异常。",
                "核对调用方约束，必要时在计算前检查除数并明确零值行为。",
            )

        elif isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                if _looks_like_real_secret(node.value.value):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and SECRET_NAME_PATTERN.search(target.id):
                            add(
                                node,
                                "PY009",
                                "高",
                                f"疑似硬编码敏感凭据（{target.id}）",
                                "将密钥或口令直接写入源码，提交仓库后极易造成凭据泄露。",
                                "改由环境变量或受保护的配置文件读取凭据，并在 .gitignore 中排除敏感文件。",
                            )
                            break

    return findings
