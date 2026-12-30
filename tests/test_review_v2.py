import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from code_review_agent.agent import AgentError, CodeReviewAgent
from code_review_agent.analysis import inspect_python
from code_review_agent.llm import DemoReviewClient, OpenAICompatibleClient
from code_review_agent.tools import ToolRegistry
from code_review_agent.web import ReviewWebApp


def tool(name, **args):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": "req",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ],
    }


def reply(*items):
    return {"role": "assistant", "content": json.dumps({"issues": items})}


READ = tool("read_file", path="a.py")
ISSUE = {
    "title": "可变默认值",
    "severity": "中",
    "path": "a.py",
    "line": 1,
    "quote": "def f(x=[]):",
    "impact": "共享",
    "suggestion": "修改默认值",
}


class ReviewFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "a.py"
        self.file.write_text("def f(x=[]):\n    return x\n", encoding="utf8")
        (self.root / "b.py").write_text("secret_marker = 1", encoding="utf8")
        self.tools = ToolRegistry(self.root)
        self.agent = CodeReviewAgent(DemoReviewClient(), self.tools)

    def remote(self, *sequence, target=""):
        client = OpenAICompatibleClient("https://example.invalid", "unused", "test")
        replies = iter(sequence)

        def respond(messages, tools):
            item = next(replies)
            return item(messages, tools) if callable(item) else item

        with patch.object(client, "complete", side_effect=respond):
            return CodeReviewAgent(client, self.tools, max_steps=len(sequence)).run(
                "审查", target=target
            )

    def test_reject_no_source(self):
        with self.assertRaises(AgentError):
            self.remote(reply(ISSUE), reply())

    def test_requires_verbatim_quote_and_location(self):
        for invalid in [{"quote": "def f():"}, {"path": "b.py"}, {"line": 999}, {"line": True}]:
            with self.subTest(invalid):
                r = self.remote(READ, reply(dict(ISSUE, **invalid)))
                self.assertFalse(r.data["issues"])
                self.assertEqual(r.data["plan"]["a.py"], "待补证")

    def test_repair_and_dedup(self):
        r = self.remote(READ, reply(dict(ISSUE, line=999)), reply(ISSUE, ISSUE))
        self.assertEqual(len(r.data["issues"]), 1)
        self.assertEqual(r.data["plan"]["b.py"], "未读取")
        self.assertIn("请求补证", [e["name"] for e in r.data["events"]])

    def test_scope_prevents_reading_sibling(self):
        def check(messages, tools):
            responses = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
            self.assertFalse(responses[0]["ok"])
            self.assertEqual(responses[1]["data"]["matches"], [])
            self.assertFalse(responses[2]["ok"])
            return READ

        self.remote(
            tool("read_file", path="b.py"),
            tool("search_code", query="secret_marker"),
            tool("python_symbols", path="b.py"),
            check,
            reply(ISSUE),
            target="a.py",
        )

    def test_oversized_chunk_not_accepted(self):
        self.file.write_text("x" * 20000, encoding="utf8")
        with self.assertRaises(AgentError):
            self.remote(READ, reply())

    def test_mid_review_change_invalidates_evidence(self):
        def change(messages, tools):
            self.file.write_text("x=0", encoding="utf8")
            return reply(ISSUE)

        with self.assertRaises(AgentError):
            self.remote(READ, change)

    def test_incremental_recheck(self):
        old = self.agent.run("test")
        self.assertEqual(len(old.data["issues"]), 1)
        self.assertEqual(self.agent.run("test", incremental=True).data["stats"]["read"], 0)
        self.file.write_text("def f(x=None):\n    return x\n", encoding="utf8")
        new = self.agent.run("test", incremental=True)
        self.assertEqual(new.data["stats"]["read"], 1)
        self.assertEqual(new.data["stats"]["reused"], 1)
        self.assertEqual(new.data["previous"][0]["state"], "未再检出")
        self.assertEqual(old.data["issues"][0]["state"], "首次检出")

    def test_parse_failure_is_not_a_fix(self):
        self.agent.run("test")
        self.file.write_text("def f(", encoding="utf8")
        r = self.agent.run("test", incremental=True)
        self.assertEqual(r.data["previous"][0]["state"], "待复核")
        self.assertEqual(r.data["stats"]["covered"], 1)

    def test_baseline_is_scoped(self):
        self.agent.run("test")
        with self.assertRaises(AgentError):
            self.agent.run("test", target="a.py", incremental=True)
        self.agent.reset_memory()
        with self.assertRaises(AgentError):
            self.agent.run("test", incremental=True)

    def test_guards_and_comments(self):
        before = "def divide(a,b):\n    return a / b"
        guard = "    if b == 0:\n        raise ValueError('zero')\n"
        after = before.replace("    return", guard + "    return")
        self.assertEqual(len(inspect_python("a.py", before)), 1)
        self.assertEqual(inspect_python("a.py", after + "\n# eval(a)\nmsg='except:'"), [])
        self.assertEqual(
            len(inspect_python("a.py", after.replace("    return", "    b=0\n    return"))), 1
        )

    def test_hidden_files_and_references(self):
        for name in [".env", ".env.local", ".git/config", "credentials.json"]:
            p = self.root / name
            p.parent.mkdir(exist_ok=True)
            p.write_text("secret_marker", encoding="utf8")
            self.assertFalse(self.tools.call("read_file", {"path": name})["ok"])
        self.assertEqual(len(self.tools.find_references("secret_marker")["matches"]), 1)
        self.assertEqual(self.tools.python_symbols("a.py")["symbols"], [{"line": 1, "name": "f"}])

    def test_history_and_reset(self):
        app = ReviewWebApp(self.agent)
        app.review("test")
        app.review("test", incremental=True)
        self.assertEqual(len(app.state()["history"]), 2)
        self.assertEqual(app.source("a.py")["hash"], self.agent.last["hashes"]["a.py"])
        app.reset()
        self.assertFalse(app.state()["history"])

    def test_compatible_transport_usage_and_response(self):
        client = OpenAICompatibleClient("https://example.invalid", "unused", "mock")
        with patch("urllib.request.urlopen") as transport:
            transport.return_value.__enter__.return_value.read.side_effect = [
                json.dumps(
                    {"choices": [{"message": item}], "usage": {"total_tokens": 123}}
                ).encode()
                for item in [READ, reply(ISSUE)]
            ]
            result = CodeReviewAgent(client, self.tools).run("审查")
        self.assertEqual(result.data["stats"]["tokens"], 246)
        self.assertEqual(result.data["stats"]["calls"], 2)
        self.assertEqual(len(result.data["issues"]), 1)
