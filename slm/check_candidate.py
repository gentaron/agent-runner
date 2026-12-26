"""モデル候補の CPU 実行に必要なメモリと重み取得の可否を、外部通信なしで記録する。

固定版・容量・重み取得・無料枠のいずれかが確かめられなければ未検証として出力し、
経路の切替や自動昇格は行わない。
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "candidates.json")
MEM_TOTAL = re.compile(r"^MemTotal:\s+(\d+)\s+kB$", re.M)
OVERHEAD = 1.2
BITS_4 = 4.0


def ram_gib(meminfo):
    with open(meminfo, encoding="utf-8") as f:
        m = MEM_TOTAL.search(f.read())
    return round(int(m.group(1)) / 1048576, 2) if m else None


def required_gib(cand):
    return round(cand["params_b"] * 1e9 * BITS_4 / 8 / 1024**3 * OVERHEAD, 2)


def cached_weights(cand, weights_root):
    parts = cand["id"].split("/")
    dirs = [os.path.join(weights_root, *parts),
            os.path.join(weights_root, "models--" + "--".join(parts))]
    files = []
    for d in dirs:
        if os.path.isdir(d):
            for base, _, names in os.walk(d):
                files += [os.path.join(base, n) for n in names if n.endswith(".safetensors")]
    return len(files)


def inspect(cand, meminfo="/proc/meminfo", weights_root=None):
    if weights_root is None:
        home = os.environ.get("HF_HOME") or os.path.expanduser("~/.cache/huggingface")
        weights_root = os.path.join(home, "hub")
    ram = ram_gib(meminfo)
    need = required_gib(cand)
    cached = cached_weights(cand, weights_root)
    pinned = bool(cand.get("revision"))
    checks = {
        "pinned_version": {
            "verified": pinned,
            "reason": None if pinned else "固定リビジョンが未確認",
        },
        "cpu_capacity": {
            "verified": False,
            "ram_gib": ram,
            "required_gib_estimate": need,
            "fits_estimate": ram is not None and need <= ram,
            "reason": "4bit 換算の見積り。実重みと実行は未確認",
        },
        "weights": {
            "verified": False,
            "cached_files": cached,
            "reason": "外部取得はしない。ローカルキャッシュのみ確認",
        },
        "free_tier": {
            "verified": False,
            "reason": "無料枠・課金条件は外部確認なし",
        },
    }
    return {
        "id": cand["id"],
        "version": cand["version"],
        "license": cand["license"],
        "license_scope": cand.get("license_scope"),
        "status": "verified" if all(c["verified"] for c in checks.values()) else "unverified",
        "enable": bool(cand.get("enable", False)),
        "checks": checks,
    }


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONFIG
    with open(path, encoding="utf-8") as f:
        cands = json.load(f)["candidates"]
    print(json.dumps([inspect(c) for c in cands], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
