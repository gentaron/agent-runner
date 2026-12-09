"""夜間スカウトの収集係。公開されている無料の情報源から「今日の候補」を集める。

鍵は使わない（GitHub 検索だけ、渡されていれば GH_TOKEN を使う）。どの情報源も fail-soft：
取れなければ飛ばして続ける。出力は items.json（[{id, source, title, url, summary}]）。
外から来た文字列はすべて「データ」として扱い、制御文字と HTML を落として長さを切る。
"""
import datetime
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

UA = {"User-Agent": "agent-runner-scout/1.0"}


def get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(2_000_000)


def clean(s, n):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:n]


def writer(cfg):
    out = []
    for url in cfg.get("writer_rss", []):
        root = ET.fromstring(get(url))
        for it in list(root.iter("item"))[:8]:
            out.append({"source": "writer", "title": clean(it.findtext("title"), 160),
                        "url": (it.findtext("link") or "").strip(),
                        "summary": clean(it.findtext("description"), 500)})
    return out


def hf_models(cfg):
    data = json.loads(get(cfg["hf_trending_models"]))
    return [{"source": "hf-model", "title": clean(m.get("id"), 120),
             "url": "https://huggingface.co/" + m.get("id", ""),
             "summary": clean("task=%s likes=%s downloads=%s tags=%s" % (
                 m.get("pipeline_tag"), m.get("likes"), m.get("downloads"), ",".join((m.get("tags") or [])[:8])), 300)}
            for m in data if m.get("id")]


def hf_papers(cfg):
    data = json.loads(get(cfg["hf_daily_papers"]))
    out = []
    for d in data:
        p = d.get("paper") or {}
        if p.get("id"):
            out.append({"source": "hf-paper", "title": clean(p.get("title"), 160),
                        "url": "https://huggingface.co/papers/" + p["id"],
                        "summary": clean(p.get("summary"), 500)})
    return out


def gh_hot(cfg):
    c = cfg["github_new_hot"]
    since = (datetime.date.today() - datetime.timedelta(days=c["days"])).isoformat()
    url = "https://api.github.com/search/repositories?q=created:%%3E%s+stars:%%3E%d&sort=stars&order=desc&per_page=%d" % (
        since, c["min_stars"], c["limit"])
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    data = json.loads(get(url, headers))
    return [{"source": "github", "title": clean(r.get("full_name"), 120), "url": r.get("html_url", ""),
             "summary": clean("%s (stars=%s, lang=%s, license=%s)" % (
                 r.get("description"), r.get("stargazers_count"), r.get("language"),
                 (r.get("license") or {}).get("spdx_id")), 400)}
            for r in data.get("items", [])]


def hn(cfg):
    c = cfg["hn_front_page"]
    data = json.loads(get(c["url"]))
    out = []
    for h in data.get("hits", []):
        t = h.get("title") or ""
        if any(re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", t.lower()) for k in c["keywords"]):
            out.append({"source": "hn", "title": clean(t, 160),
                        "url": h.get("url") or "https://news.ycombinator.com/item?id=%s" % h.get("objectID"),
                        "summary": clean("points=%s comments=%s" % (h.get("points"), h.get("num_comments")), 100)})
    return out[: c["limit"]]



def _pick_release(raw, pattern):
    """Newest published, non-draft, non-prerelease release whose tag matches pattern."""
    for r in raw if isinstance(raw, list) else [raw]:
        if r.get("draft") or r.get("prerelease"):
            continue
        if pattern is None or re.fullmatch(pattern, str(r.get("tag_name", ""))):
            return r
    return None


def frontier_release(entry, fetch=get, today=None):
    """Metadata only; no release prose, credentials, downloads or execution.

    Monorepos (e.g. langgraph, whose /releases/latest is often a sub-package such as
    cli==0.4.44) set "tag_pattern"; then recent releases are listed and the newest
    matching one is used. GH_TOKEN (read-only github.token in Actions) is sent when
    present, because 12 unauthenticated calls from a shared runner IP hit the
    60/hour limit.
    """
    repo, area = entry["repo"], entry["area"]
    pattern = entry.get("tag_pattern")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid release repository")
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    path = "/releases?per_page=20" if pattern else "/releases/latest"
    raw = _pick_release(json.loads(fetch("https://api.github.com/repos/" + repo + path, headers, timeout=4)), pattern)
    if raw is None:
        return []
    tag = raw["tag_name"]
    if not re.fullmatch(r"[A-Za-z0-9_.+/=@-]{1,120}", tag):
        raise ValueError("invalid release tag")
    published = datetime.date.fromisoformat(raw["published_at"][:10])
    now = today or datetime.datetime.now(datetime.timezone.utc).date()
    if not 0 <= (now - published).days <= 14:
        return []
    url = raw["html_url"]
    if not url.startswith("https://github.com/" + repo + "/releases/tag/") or any(c.isspace() for c in url):
        raise ValueError("unexpected release URL")
    return [{"source": "frontier-release", "title": repo + " " + tag,
             "url": url, "summary": clean("Official release metadata; area=%s; published=%s; implementation evidence not yet verified" %
                                         (area, published.isoformat()), 300)}]


def main():
    cfg = json.load(open(sys.argv[1]))
    seen = set(open(sys.argv[2]).read().split()) if len(sys.argv) > 2 and os.path.exists(sys.argv[2]) else set()
    items, stats = [], {}
    for name, fn in [("hf-paper", hf_papers), ("hf-model", hf_models), ("github", gh_hot), ("hn", hn), ("writer", writer)]:
        try:
            got = [i for i in fn(cfg) if i["url"].startswith("https://")]
            fresh = [i for i in got if i["url"] not in seen]
            stats[name] = "%d件（うち新規 %d）" % (len(got), len(fresh))
            items += fresh
        except Exception as e:  # fail-soft
            stats[name] = "取得失敗: %s" % clean(str(e), 120)
    # Each upstream fails independently. No additional secret or scheduler.
    for entry in cfg.get("frontier_releases", [])[:12]:
        name = "release:" + entry["repo"]
        try:
            got = frontier_release(entry)
            fresh = [i for i in got if i["url"] not in seen and
                     not any(old["url"] == i["url"] for old in items)]
            items += fresh
            stats[name] = "%d件（うち新規 %d）" % (len(got), len(fresh))
        except Exception as e:
            stats[name] = "取得失敗: " + type(e).__name__
    for n, i in enumerate(items, 1):
        i["id"] = "c%02d" % n
    json.dump({"items": items, "stats": stats}, sys.stdout, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
