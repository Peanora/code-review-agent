"""Run only against your own trusted V1 checkout. No model calls or target execution."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

CASES = [
    ("动态执行", True, "answer = eval(text)"),
    ("裸异常捕获", True, "try:\n    run()\nexcept:\n    pass"),
    ("普通除法", True, "def divide(a,b):\n    return a / b"),
    ("更名后的除法", True, "def avg(total,count):\n    return total / count"),
    ("可变参数", True, "def push(x, items=[]):\n    items.append(x)"),
    (
        "已检查零值",
        False,
        "def divide(a,b):\n    if b == 0:\n        raise ValueError()\n    return a / b",
    ),
    ("注释", False, "# eval(text)"),
    ("字符串", False, "msg = 'except:'"),
    ("常量分母", False, "def half(a):\n    return a / 2"),
    ("限定异常类型", False, "try:\n    int(s)\nexcept ValueError:\n    pass"),
]


def detected(root, workspace):
    run = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "code_review_agent",
            "--demo",
            "--request",
            "审查示例代码",
            "--workspace",
            str(workspace),
        ],
        cwd=root,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        check=True,
        capture_output=True,
        encoding="utf-8",
        timeout=10,
    )
    return "sample.py:" in run.stdout


if __name__ == "__main__":
    baseline = Path(sys.argv[1]).resolve()
    current = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        for name, expected, snippet in CASES:
            Path(temp, "sample.py").write_text(snippet + "\n", encoding="utf8")
            print(name, int(expected), int(detected(baseline, temp)), int(detected(current, temp)))
