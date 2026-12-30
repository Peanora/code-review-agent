from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .analysis import inspect_python
from .evidence import compare, digest, markdown, verify
from .llm import DemoReviewClient, LLMClient, OpenAICompatibleClient
from .prompts import build_system_prompt
from .tools import ToolRegistry

MAX_TOOL_RESULT_CHARS = 18_000
MAX_CONTEXT_CHARS = 96_000
MAX_SNAPSHOT_CHARS = 2_000_000
MAX_CALLS_PER_TURN = 16
MAX_OFFLINE_REFERENCE_LOOKUPS = 6


class AgentError(RuntimeError):
    """Raised when the agent cannot finish a review."""


@dataclass(frozen=True)
class ReviewResult:
    report: str
    tool_steps: tuple[str, ...]
    data: dict[str, Any]


class ReviewRun:
    """Owns one review run's scope, coverage, tool trace, and grounded source evidence."""

    def __init__(
        self,
        agent: CodeReviewAgent,
        notify: Callable[[list[dict[str, Any]]], None],
        *,
        diff_only: bool = False,
    ) -> None:
        self.agent = agent
        self.tools = ToolRegistry(
            agent.tools.workspace,
            agent.tools.max_file_bytes,
            agent.tools.max_lines_per_read,
        )
        self.notify = notify
        self.diff_only = diff_only
        self.start = time.monotonic()
        self.events: list[dict[str, Any]] = []
        self.steps: list[str] = []
        self.warnings: list[str] = []
        self.lines: dict[str, dict[int, str]] = {}
        self.hashes: dict[str, str] = {}
        self.sources: dict[str, str] = {}
        self.covered: set[str] = set()
        self.plan: dict[str, str] = {}
        self.rejected: list[str] = []
        self.tracked_diff_files: set[str] = set()
        self.legacy: str | None = None
        self.reasoning: Any = None

    def event(self, name: str, detail: str = "") -> None:
        self.events.append(
            {
                "name": name,
                "detail": detail,
                "ms": round((time.monotonic() - self.start) * 1000),
            }
        )
        self.notify(self.events.copy())

    def call(
        self,
        name: str,
        args: dict[str, Any],
        *,
        limit: int | None = None,
    ) -> dict[str, Any]:
        self.steps.append(name)
        result = self.tools.call(name, args)
        detail = str(args.get("path") or args.get("query") or args.get("symbol") or "")
        self.event(name, detail if result["ok"] else str(result["error"])[:180])

        if limit and len(self.tools.to_json(result)) > limit:
            return {"ok": False, "error": "结果太大，请拆分行范围或缩小查询。"}

        if name == "read_file" and result["ok"]:
            data = result["data"]
            path = data["path"]
            if path not in self.sources:
                return {"ok": False, "error": "文件不在本轮计划中。"}
            original = self.sources[path].splitlines()
            chunk = original[data["start_line"] - 1 : data["end_line"]]
            numbered = {
                line_no: line_text for line_no, line_text in enumerate(chunk, data["start_line"])
            }
            expected_text = "\n".join(
                f"{line_no:>5}: {line_text}" for line_no, line_text in numbered.items()
            )
            if len(original) != data["total_lines"] or expected_text != data["text"]:
                raise AgentError("审查期间文件发生变化，请重新审查。")
            self.lines.setdefault(path, {}).update(numbered)
            self.plan[path] = "已读部分"
            if len(self.lines[path]) == len(original):
                self.covered.add(path)
                self.plan[path] = "已审查"
        return result

    def prepare(
        self,
        target: str,
        prior: dict[str, Any],
        incremental: bool,
        request: str,
    ) -> set[str]:
        if self.diff_only:
            git_result = self.call("git_changed_files", {})
            if not git_result["ok"]:
                raise AgentError(str(git_result["error"]))
            git_info = git_result["data"]
            if not git_info["is_git_repo"]:
                raise AgentError("当前工作区不是 Git 仓库，无法使用 Git 变更审查模式。")
            available_files = list(git_info["files"])
            self.tracked_diff_files = set(git_info["tracked_modified"])
            if not available_files:
                raise AgentError("当前工作区相对 HEAD 没有待审查的变更文件。")
            if target and target not in available_files:
                raise AgentError("选中的文件相对 HEAD 没有未提交变更，或不在可审查范围内。")
            paths = [target] if target else available_files
        else:
            if self.agent.offline:
                files = self.call("list_files", {"max_results": 500})["data"]
            else:
                files = self.tools.list_files(max_results=500)
                self.event("索引工作区", f"{len(files['files'])} 个文件")
            if files["truncated"]:
                self.warnings.append("目录超出 500 项，仅列出前 500 个文件。请缩小工作区。")
            if target and target not in files["files"]:
                raise AgentError("选中的文件已移除或不可访问，请刷新目录。")
            paths = [target] if target else files["files"]

        if self.agent.offline:
            paths = [path for path in paths if path.endswith(".py")]
            self.warnings.append(
                "离线模式执行 Python AST 规则与跨文件引用分析，自然语言指令用于文件优先级排序。"
            )
        else:
            paths = [
                path
                for path in paths
                if Path(path).suffix.lower() not in {".md", ".txt"} or target
            ]

        if not paths:
            raise AgentError("没有可审查的文件。离线引擎仅支持 Python 文件。")

        paths.sort(key=lambda path: (path not in request, Path(path).name not in request, path))
        cap = 80 if self.agent.offline else 40
        if len(paths) > cap:
            self.warnings.append(f"本轮只计划前 {cap}/{len(paths)} 个文件，请缩小范围。")

        snapshot_size = 0
        for path in paths[:cap]:
            self.plan[path] = "未读取"
            try:
                source = self.tools.source(path)
                if snapshot_size + len(source) > MAX_SNAPSHOT_CHARS:
                    raise ValueError("超出本轮源码快照预算")
            except (OSError, ValueError) as exc:
                self.plan[path] = "已跳过"
                self.warnings.append(f"{path} · {exc}")
                continue
            snapshot_size += len(source)
            self.sources[path] = source
            self.hashes[path] = digest(source)

        if not self.sources:
            raise AgentError("没有可读取的源码。" + (self.warnings[-1] if self.warnings else ""))

        reused: set[str] = set()
        if incremental:
            reused = {
                path
                for path, file_hash in self.hashes.items()
                if prior["hashes"].get(path) == file_hash
                and prior["plan"].get(path) in ("已审查", "沿用")
            }
            # A cross-file model conclusion may depend on sibling files.
            if not self.agent.offline and self.hashes != prior["hashes"]:
                reused.clear()
                self.warnings.append("跨文件依赖不确定，模型将重新检查计划内的文件。")

        self.covered.update(reused)
        for path in reused:
            self.plan[path] = "沿用"
        self.tools.scope = set(self.sources) - reused

        if self.agent.last and self.hashes != self.agent.last["hashes"]:
            self.agent._memory = []

        self.event("生成审查计划", f"{len(self.plan)} 个文件 · 沿用 {len(reused)} 个")
        return reused

    def _attach_cross_file_references(self, findings: list[dict[str, Any]]) -> None:
        """Trace call sites across sibling files using the read-only find_references tool."""
        if len(self.sources) <= 1 or not findings:
            return

        # Allow searching across all planned workspace files so callers outside the diff are visible.
        previous_scope = self.tools.scope
        self.tools.scope = set(self.sources)
        ref_cache: dict[str, list[dict[str, Any]]] = {}
        lookups = 0
        try:
            for finding in findings:
                symbol = finding.get("symbol")
                if (
                    not isinstance(symbol, str)
                    or not symbol.isidentifier()
                    or symbol.startswith("_")
                    or symbol == "main"
                ):
                    continue
                if symbol not in ref_cache:
                    if lookups >= MAX_OFFLINE_REFERENCE_LOOKUPS:
                        continue
                    lookups += 1
                    res = self.call("find_references", {"symbol": symbol})
                    ref_cache[symbol] = res["data"]["matches"] if res["ok"] else []

                callers = [
                    f"{hit['path']}:{hit['line']}"
                    for hit in ref_cache[symbol]
                    if hit["path"] != finding["path"]
                ]
                if callers:
                    unique_callers = list(dict.fromkeys(callers))[:4]
                    finding["references"] = unique_callers
                    finding["impact"] = (
                        finding["impact"].rstrip("。")
                        + f"；跨文件引用点：{', '.join(unique_callers)}。"
                    )
        finally:
            self.tools.scope = previous_scope

    def local(self) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []
        for path, source in self.sources.items():
            if path not in self.tools.scope:
                continue
            if self.diff_only and path in self.tracked_diff_files:
                self.call("git_diff", {"path": path})
            total_lines = max(1, len(source.splitlines()))
            for start_line in range(1, total_lines + 1, self.tools.max_lines_per_read):
                result = self.call("read_file", {"path": path, "start_line": start_line})
                if not result["ok"]:
                    self.warnings.append(f"{path} · {result['error']}")
                    break
            if path not in self.covered:
                continue
            try:
                findings.extend(inspect_python(path, source))
            except (SyntaxError, ValueError, RecursionError) as exc:
                self.covered.discard(path)
                self.plan[path] = "解析失败"
                self.warnings.append(f"{path} · {exc}")

        self._attach_cross_file_references(findings)
        return verify(findings, self.lines)[0]

    def remote(self, request: str, prior: dict[str, Any]) -> list[dict[str, Any]]:
        agent = self.agent
        plan_scope = set(self.tools.scope or ())
        old_clues = [
            (issue["path"], issue["line"], issue["title"])
            for issue in prior.get("issues", [])
            if issue["path"] in plan_scope
        ]
        user_payload: dict[str, Any] = {
            "要求": request,
            "本轮范围": [path for path in self.plan if path in plan_scope],
            "复查线索": old_clues[:25],
        }
        if self.diff_only:
            user_payload["仅审查Git变更"] = True
            user_payload["可对比HEAD的变更文件"] = sorted(self.tracked_diff_files & plan_scope)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(self.tools.workspace)},
            *agent._memory,
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ]
        seen_calls: set[str] = set()

        for step in range(agent.max_steps):
            context_chars = sum(len(json.dumps(msg, ensure_ascii=False)) for msg in messages)
            if context_chars > MAX_CONTEXT_CHARS:
                raise AgentError("上下文达到上限，请按文件缩小审查范围。")

            self.event("模型决策", f"第 {step + 1} 轮")
            reply = agent.client.complete(messages, self.tools.schemas)
            if not isinstance(reply, dict) or not isinstance(reply.get("content") or "", str):
                raise AgentError("模型回复格式错误。")

            tool_calls = reply.get("tool_calls") or []
            content = reply.get("content") or ""
            messages.append(reply)

            if tool_calls:
                if not isinstance(tool_calls, list) or len(tool_calls) > MAX_CALLS_PER_TURN:
                    raise AgentError(f"单轮工具调用格式错误或超出 {MAX_CALLS_PER_TURN} 项。")
                for tool_call in tool_calls:
                    call_id, tool_name, args = agent._parse_tool_call(tool_call)
                    if (
                        tool_name == "read_file"
                        and args.get("end_line") is None
                        and type(args.get("start_line", 1)) is int
                    ):
                        args["end_line"] = args.get("start_line", 1) + min(
                            159, self.tools.max_lines_per_read - 1
                        )
                    dedup_key = json.dumps([tool_name, args], sort_keys=True)
                    if dedup_key in seen_calls:
                        payload = '{"ok":false,"error":"重复调用，请使用上文结果。"}'
                    else:
                        result = self.call(tool_name, args, limit=MAX_TOOL_RESULT_CHARS)
                        payload = self.tools.to_json(result)
                        if result["ok"]:
                            seen_calls.add(dedup_key)
                    messages.append(
                        {"role": "tool", "tool_call_id": call_id, "content": payload}
                    )
                continue

            # Plain replies from legacy custom clients stay conversational and never count as grounded evidence.
            is_legacy_client = not isinstance(agent.client, OpenAICompatibleClient)
            items: list[dict[str, Any]] | None
            try:
                body = content.strip()
                if body.startswith("```") and body.endswith("```"):
                    body = body.partition("\n")[2][:-3].strip()
                parsed = json.loads(body)["issues"]
                if not isinstance(parsed, list) or len(parsed) > 100:
                    raise ValueError
                items = parsed
            except (ValueError, KeyError, TypeError):
                if is_legacy_client and content.strip() and (self.lines or agent._memory):
                    self.warnings.append("非结构化对话，不能作为审查证据。")
                    self.legacy = content.strip()
                    self.reasoning = reply.get("reasoning_content")
                    return []
                items = None

            if not self.lines or items is None:
                messages.append(
                    {
                        "role": "user",
                        "content": "必须先用 read_file 查看本轮代码，再按约定返回 issues JSON。",
                    }
                )
                continue

            verified, rejected = verify(items, self.lines)
            if rejected and not self.rejected and step + 1 < agent.max_steps:
                self.rejected = rejected
                self.event("请求补证", f"{len(rejected)} 项引文不匹配")
                messages.append(
                    {
                        "role": "user",
                        "content": "核对引文并重新提交全部问题列表。" + str(rejected[:5]),
                    }
                )
                continue
            if self.rejected:
                self.warnings.append(
                    f"首次核验有 {len(self.rejected)} 项引文不匹配，已要求模型补证。"
                )
            if rejected:
                self.warnings.extend(rejected)
                for path in plan_scope:
                    self.covered.discard(path)
                    self.plan[path] = "待补证"
            return verified

        raise AgentError(f"Agent 在 {agent.max_steps} 轮内未完成有效审查。请缩小范围或增加轮数。")


class CodeReviewAgent:
    def __init__(
        self,
        client: LLMClient | DemoReviewClient,
        tools: ToolRegistry,
        max_steps: int = 8,
        memory_turns: int = 3,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps 必须大于等于 1。")
        self.client = client
        self.tools = tools
        self.max_steps = max_steps
        self.memory_turns = max(0, memory_turns)
        self.offline = isinstance(client, DemoReviewClient)
        self.engine = "Python AST" if self.offline else getattr(client, "model", "LLM")
        self._memory: list[dict[str, Any]] = []
        self.last: dict[str, Any] | None = None

    def reset_memory(self) -> None:
        self._memory = []
        self.last = None

    def run(
        self,
        request: str,
        *,
        target: str = "",
        incremental: bool = False,
        diff_only: bool = False,
        notify: Callable[[list[dict[str, Any]]], None] = lambda _events: None,
    ) -> ReviewResult:
        if not request.strip():
            raise AgentError("审查要求不能为空。")

        prior = self.last or {}
        same_scope = (
            prior.get("target"),
            prior.get("request"),
            bool(prior.get("diff_only", False)),
        ) == (target, request, diff_only)
        if not same_scope:
            prior = {}
        if self.last and (self.last["target"] != target or bool(self.last.get("diff_only", False)) != diff_only):
            self._memory = []
        if incremental and not prior:
            raise AgentError("审查范围或要求已改变，请先重新审查。")

        run = ReviewRun(self, notify, diff_only=diff_only)
        usage_offset = len(getattr(self.client, "usage", []))
        attempts_before = getattr(self.client, "attempts", 0)

        reused = run.prepare(target, prior, incremental, request)
        issues = [dict(issue) for issue in prior.get("issues", []) if issue["path"] in reused]
        if run.tools.scope:
            issues += run.local() if self.offline else run.remote(request, prior)

        for path, expected_hash in run.hashes.items():
            if digest(self.tools.source(path)) != expected_hash:
                raise AgentError("源码已变化，旧证据失效，请重新审查。")

        issues.sort(key=lambda issue: ("高中低".index(issue["severity"]), issue["path"], issue["line"]))
        previous = compare(issues, prior.get("issues", []), run.covered, reused)
        if not prior:
            for issue in issues:
                issue["state"] = "首次检出"

        run.event("核对源码引文", f"{len(issues)} 项可定位")
        if len(run.covered) < len(run.plan):
            run.warnings.append("存在未完整审查的文件，详见文件计划。")

        usage_slice = getattr(self.client, "usage", [])[usage_offset:]
        calls = getattr(self.client, "attempts", 0) - attempts_before
        tokens = sum(usage_slice) if len(usage_slice) == calls and None not in usage_slice else None
        if not self.offline and not calls and run.tools.scope:
            tokens = None

        run.event("生成报告", f"{len(run.covered)}/{len(run.plan)} 个文件")
        stats = {
            "ms": run.events[-1]["ms"],
            "planned": len(run.plan),
            "covered": len(run.covered),
            "read": len(run.lines),
            "reused": len(reused),
            "tools": len(run.steps),
            "tokens": tokens,
            "calls": calls,
        }
        data: dict[str, Any] = {
            "engine": self.engine,
            "request": request,
            "target": target,
            "incremental": incremental,
            "diff_only": diff_only,
            "stats": stats,
            "plan": run.plan,
            "issues": issues,
            "previous": previous,
            "warnings": run.warnings,
            "events": run.events,
            "hashes": run.hashes,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        report = run.legacy or markdown(data)
        if run.legacy is not None:
            data["plan"] = {path: "仅对话" for path in run.plan}
            data["warnings"].append("该回复不会作为复审基线。")
        if not self.offline and self.memory_turns:
            memory_entry: dict[str, Any] = {"role": "assistant", "content": report[:1800]}
            if run.reasoning:
                memory_entry["reasoning_content"] = run.reasoning
            self._memory.extend([{"role": "user", "content": request[:1000]}, memory_entry])
            self._memory = self._memory[-2 * self.memory_turns :]
        if run.legacy is None:
            self.last = data
        return ReviewResult(report, tuple(run.steps), data)

    @staticmethod
    def _parse_tool_call(tool_call: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
        try:
            call_id = tool_call["id"]
            function = tool_call["function"]
            name = function["name"]
            args = function.get("arguments", "{}")
            if isinstance(args, str):
                args = json.loads(args)
            if not isinstance(call_id, str) or not isinstance(name, str) or not isinstance(args, dict):
                raise TypeError
            return call_id, name, args
        except (KeyError, TypeError, ValueError) as exc:
            raise AgentError("模型返回了无效的工具调用。") from exc
