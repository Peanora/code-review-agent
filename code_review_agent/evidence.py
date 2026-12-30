"""Bind review findings to actually read lines and compare consecutive review scopes."""

from __future__ import annotations

from collections import defaultdict, deque
from hashlib import sha256
from typing import Any

REQUIRED_ISSUE_FIELDS = ("path", "quote", "severity", "title", "impact", "suggestion")
VALID_SEVERITIES = ("高", "中", "低")


def digest(source: str) -> str:
    """Return a deterministic SHA-256 hex digest for source snapshot comparison."""
    return sha256(source.encode("utf-8")).hexdigest()


def verify(
    items: list[dict[str, Any]],
    read_lines: dict[str, dict[int, str]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate candidate findings against lines actually read in the current run.

    Accepts exact line matches as well as matches that differ only in leading/trailing
    whitespace (canonicalizing the stored quote to the exact disk line). Unread files,
    out-of-range line numbers, or mismatched source content are always rejected.
    """
    verified: list[dict[str, Any]] = []
    rejected: list[str] = []
    seen_keys: set[tuple[str, int, str]] = set()

    for item in items:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(field), str) and item[field].strip()
            for field in REQUIRED_ISSUE_FIELDS
        ):
            rejected.append("问题字段缺失")
            continue

        path = item["path"]
        line = item.get("line")
        severity = item["severity"]
        quote = item["quote"]
        actual_line = read_lines.get(path, {}).get(line) if type(line) is int else None

        quote_matches = actual_line is not None and (
            actual_line == quote or actual_line.strip() == quote.strip()
        )
        if type(line) is not int or not quote_matches or severity not in VALID_SEVERITIES:
            rejected.append(f"{path[:150]} · 行号、原文或严重度不匹配")
            continue

        dedup_key = (path, line, item["title"])
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        record: dict[str, Any] = {
            "path": path,
            "line": line,
            "quote": actual_line,
            "severity": severity,
            "title": item["title"],
            "impact": item["impact"],
            "suggestion": item["suggestion"],
            "rule": str(item.get("rule") or item["title"])[:120],
        }
        references = item.get("references")
        if isinstance(references, list) and all(isinstance(ref, str) for ref in references):
            record["references"] = references[:10]
        verified.append(record)

    return verified, rejected


def compare(
    current: list[dict[str, Any]],
    prior: list[dict[str, Any]],
    covered: set[str],
    reused: set[str],
) -> list[dict[str, Any]]:
    """Diff current verified issues against the previous baseline for the same scope."""
    remaining: dict[tuple[str, str, str], deque[dict[str, Any]]] = defaultdict(deque)
    for issue in prior:
        key = (issue["path"], issue["rule"], issue["quote"].strip())
        remaining[key].append(issue)

    for issue in current:
        key = (issue["path"], issue["rule"], issue["quote"].strip())
        if remaining[key]:
            remaining[key].popleft()
            issue["state"] = "沿用" if issue["path"] in reused else "仍存在"
        else:
            issue["state"] = "新增"

    return [
        dict(issue, state="未再检出" if issue["path"] in covered else "待复核")
        for queue in remaining.values()
        for issue in queue
    ]


def markdown(data: dict[str, Any]) -> str:
    """Render a structured review snapshot to a standalone Markdown report."""
    stats = data["stats"]
    scope_label = " · 仅 Git 变更" if data.get("diff_only") else ""
    rows = [
        "# Code Review Agent",
        "",
        data["request"],
        "",
        (
            f"{data['engine']}{scope_label} · 已覆盖 {stats['covered']}/{stats['planned']} 个文件 · "
            f"本轮读取 {stats['read']} · 沿用 {stats['reused']} · {stats['ms']} ms"
        ),
        (
            f"工具调用 {stats['tools']} · 模型请求 {stats['calls']} · Tokens "
            + (str(stats["tokens"]) if stats["tokens"] is not None else "未知")
        ),
        "",
        "## 审查结果",
    ]
    if not data["issues"]:
        rows.append("在已检查范围内未发现可定位的问题。")
    for issue in data["issues"]:
        rows.extend(
            [
                "",
                f"### [{issue['severity']}] {issue['title']} · {issue['state']}",
                f"`{issue['path']}:{issue['line']}`",
                "",
                "    " + issue["quote"],
                "",
                issue["impact"],
            ]
        )
        if issue.get("references"):
            rows.extend(["", "关联引用  " + "、".join(f"`{ref}`" for ref in issue["references"])])
        rows.extend(["", "建议  " + issue["suggestion"]])
    if data["previous"]:
        rows += ["", "## 上轮问题变化"]
        rows += [
            f"- {issue['state']} · {issue['path']}:{issue['line']} · {issue['title']}"
            for issue in data["previous"]
        ]
    rows += [
        "",
        "## 审查范围与限制",
        "引文已核对，缺陷判断仍需人工确认。未再检出不代表修复通过。",
        *("- " + warning for warning in data["warnings"]),
        "",
        "## 文件计划",
    ]
    rows.extend(f"- {path} · {state}" for path, state in data["plan"].items())
    rows.extend(
        ["", "## 执行记录", *(f"- {event['name']}  {event['detail']}" for event in data["events"])]
    )
    return "\n".join(rows)
