import subprocess
import tempfile
import unittest
from pathlib import Path

from code_review_agent.agent import AgentError, CodeReviewAgent
from code_review_agent.analysis import inspect_python
from code_review_agent.evidence import verify
from code_review_agent.llm import DemoReviewClient
from code_review_agent.tools import ToolRegistry
from code_review_agent.web import ReviewWebApp


class ReviewV3Tests(unittest.TestCase):
    def test_verify_normalizes_whitespace_and_canonicalizes_quote(self) -> None:
        read_lines = {"store/pricing.py": {11: "    discount = eval(formula)"}}
        valid, rejected = verify(
            [
                {
                    "path": "store/pricing.py",
                    "line": 11,
                    "quote": "discount = eval(formula)",
                    "severity": "高",
                    "title": "动态执行",
                    "impact": "任意代码执行",
                    "suggestion": "改用 Decimal",
                }
            ],
            read_lines,
        )
        self.assertFalse(rejected)
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["quote"], "    discount = eval(formula)")

        still_valid, still_rejected = verify(
            [
                {
                    "path": "store/pricing.py",
                    "line": 11,
                    "quote": "discount = Decimal(formula)",
                    "severity": "高",
                    "title": "伪造引文",
                    "impact": "测试",
                    "suggestion": "测试",
                }
            ],
            read_lines,
        )
        self.assertFalse(still_valid)
        self.assertEqual(len(still_rejected), 1)

    def test_zero_division_guards_avoid_false_positives(self) -> None:
        safe_snippets = [
            "def f(a, b):\n    if b != 0:\n        return a / b\n    return 0\n",
            "def f(a, b):\n    if b:\n        return a / b\n    return 0\n",
            "def f(a, b):\n    return a / b if b else 0\n",
            "def f(a, b):\n    assert b != 0\n    return a / b\n",
            "def f(a, b):\n    try:\n        return a / b\n    except ZeroDivisionError:\n        return 0\n",
            "def f(a, b):\n    if 0 == b:\n        raise ValueError()\n    return a / b\n",
            "def f(a, b):\n    if b == 0:\n        return 0\n    else:\n        return a / b\n",
        ]
        for snippet in safe_snippets:
            with self.subTest(snippet=snippet):
                self.assertEqual(inspect_python("safe.py", snippet), [])

        unsafe = "def f(a, b):\n    if b != 0:\n        b = 0\n        return a / b\n"
        findings = inspect_python("unsafe.py", unsafe)
        self.assertEqual([item["rule"] for item in findings], ["PY004"])

    def test_expanded_security_and_resource_rules(self) -> None:
        code = "\n".join(
            [
                "import os, pickle, subprocess, yaml",
                "API_KEY = 'sk-live-998877665544332211'",
                "SAFE_PLACEHOLDER = 'replace-with-your-key'",
                "def run_all(cmd, raw, cur, user_id):",
                "    exec(cmd)",
                "    subprocess.run(cmd, shell=True)",
                "    os.system(cmd)",
                "    pickle.loads(raw)",
                "    yaml.load(raw)",
                "    yaml.load(raw, Loader=yaml.SafeLoader)",
                "    cur.execute(f'SELECT * FROM users WHERE id={user_id}')",
                "    cur.execute('SELECT * FROM users WHERE id=?', (user_id,))",
                "    fh = open('out.txt', 'w')",
                "    with open('ok.txt', 'r') as ok:",
                "        return ok.read()",
            ]
        )
        rules = [item["rule"] for item in inspect_python("sec.py", code)]
        self.assertEqual(rules.count("PY001"), 1)
        self.assertEqual(rules.count("PY005"), 2)
        self.assertEqual(rules.count("PY006"), 2)
        self.assertEqual(rules.count("PY007"), 1)
        self.assertEqual(rules.count("PY008"), 1)
        self.assertEqual(rules.count("PY009"), 1)

    def test_offline_agent_traces_cross_file_references_on_mini_store(self) -> None:
        mini_store = Path(__file__).resolve().parents[1] / "examples" / "mini_store"
        agent = CodeReviewAgent(DemoReviewClient(), ToolRegistry(mini_store))
        result = agent.run("检查金额计算和异常处理")
        self.assertEqual(len(result.data["issues"]), 4)
        self.assertIn("find_references", result.tool_steps)
        refs_found = [
            ref for issue in result.data["issues"] for ref in issue.get("references", [])
        ]
        self.assertTrue(any("tests/" in ref for ref in refs_found))

    def test_git_diff_review_mode_scopes_to_changed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Non-git directory fails cleanly
            non_git_agent = CodeReviewAgent(DemoReviewClient(), ToolRegistry(root))
            with self.assertRaises(AgentError):
                non_git_agent.run("审查变更", diff_only=True)

            def git(*args: str) -> None:
                subprocess.run(
                    ["git", "-C", str(root), *args],
                    check=True,
                    capture_output=True,
                )

            git("init")
            git("config", "user.email", "test@example.com")
            git("config", "user.name", "Test")
            (root / "clean.py").write_text("def ok(x):\n    return x + 1\n", encoding="utf-8")
            (root / "target.py").write_text("def calc(a, b):\n    return a + b\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "init")

            # Clean repo has nothing to diff-review
            agent = CodeReviewAgent(DemoReviewClient(), ToolRegistry(root))
            with self.assertRaises(AgentError):
                agent.run("审查变更", diff_only=True)

            # Modify only target.py
            (root / "target.py").write_text("def calc(expr):\n    return eval(expr)\n", encoding="utf-8")
            app = ReviewWebApp(agent)
            state = app.state()
            self.assertTrue(state["git_repo"])
            self.assertEqual(state["changed_files"], ["target.py"])

            res = app.review("审查变更", diff_only=True)
            self.assertTrue(res["diff_only"])
            self.assertEqual(list(res["plan"].keys()), ["target.py"])
            self.assertIn("git_changed_files", res["tool_steps"])
            self.assertIn("git_diff", res["tool_steps"])
            self.assertEqual(len(res["issues"]), 1)
            self.assertEqual(res["issues"][0]["rule"], "PY001")


if __name__ == "__main__":
    unittest.main()
