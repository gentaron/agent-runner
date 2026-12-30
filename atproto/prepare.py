#!/usr/bin/env python3
"""公開サイトのビルド結果を、AT Protocol 側の写しとして出せる形に整えて検査する。

写しは読むためだけのもの。関数（API）は動かないので、API の宛先を本家に向ける。
こうしないと、合言葉の入力欄に入れた文字が、写しを置いている会社へ送られてしまう。
"""
from pathlib import Path
import re
import sys

ORIGIN = "https://genesisvault.netlify.app"
MAX_FILES = 1000          # wisp.place の上限
MAX_BYTES = 300_000_000   # 同上（無料）
API = re.compile(r"""(["'`])/api/""")
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{40}|xprv[A-Za-z0-9]{50}")
# Netlify・Vercel・Cloudflare の設定と、裏側のプログラム。写しでは使わない
DROP = ("_worker.js", "_routes.json", ".assetsignore", "sw.js")


def prepare(root):
    root = Path(root)
    if not (root / "index.html").is_file():
        raise SystemExit("index.html がありません。ビルドに失敗しています")
    for name in DROP:
        path = root / name
        if path.is_file():
            path.unlink()
        elif path.exists():
            raise SystemExit(f"裏側のプログラムがフォルダで入っています: {name}")
    files = [p for p in root.rglob("*") if p.is_file() or p.is_symlink()]
    for path in files:
        if path.is_symlink():
            raise SystemExit(f"リンクは送りません: {path.relative_to(root)}")
        if path.suffix not in (".html", ".js", ".json", ".xml", ".txt", ".webmanifest"):
            continue
        text = path.read_text(encoding="utf-8")
        if SECRET.search(text):
            raise SystemExit(f"鍵らしい文字列があります: {path.relative_to(root)}")
        if path.suffix in (".html", ".js"):
            path.write_text(API.sub(rf"\1{ORIGIN}/api/", text), encoding="utf-8")
    home = (root / "index.html").read_text(encoding="utf-8")
    if f'rel="canonical" href="{ORIGIN}/"' not in home:
        raise SystemExit("本家を指す canonical がありません。検索で本家と競合します")
    size = sum(p.stat().st_size for p in files)
    if len(files) > MAX_FILES or size > MAX_BYTES:
        raise SystemExit(f"大きすぎます: {len(files)} 個 / {size} バイト")
    return len(files), size


if __name__ == "__main__":
    count, total = prepare(sys.argv[1])
    print(f"{count} 個 / {total // 1_000_000} MB")
