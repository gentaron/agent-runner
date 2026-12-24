#!/usr/bin/env python3
"""直近コミットから引き継ぎ用Markdownを標準出力へ出す。"""
from __future__ import annotations

import subprocess
import sys


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def changed_files() -> list[str]:
    out = git("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "HEAD")
    return [f for f in out.splitlines() if f]


def main() -> int:
    subject = git("log", "-1", "--pretty=format:%s")
    body = git("log", "-1", "--pretty=format:%b").strip()
    files = changed_files()
    summary = subject + (("\n" + body) if body else "")

    print("# 引き継ぎ")
    print()
    print("## 目的")
    print(f"- {subject or '（記載なし）'}")
    print()
    print("## 変更点")
    print(f"- 直近コミット: {summary or '（なし）'}")
    if files:
        print("- 変更ファイル:")
        for f in files:
            print(f"  - {f}")
    else:
        print("- 変更ファイル: （なし）")
    print()
    print("## 未完了")
    print("- （記載なし）")
    print()
    print("## 次の一手")
    print("- 変更内容を確認し、必要ならテストとドキュメントを更新する。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as e:
        msg = (e.stderr or e.stdout or str(e)).strip()
        print(f"error: {msg}", file=sys.stderr)
        raise SystemExit(1)
