#!/usr/bin/env python3
"""Rebuild the DAILY section of the profile README (GitHub and, optionally, GitLab)."""
import json, os, re, sys, urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((Path(__file__).parent / "data.json").read_text(encoding="utf-8"))
START, END = "<!-- DAILY:START -->", "<!-- DAILY:END -->"
USER = "sadrmanesh"
AUTHOR_NAME, AUTHOR_EMAIL = "Naser Sadrmanesh", "info.sadrmanesh@gmail.com"
ZWNJ = "\u200c"


def get(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "profile-readme", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def get_json(url, headers=None):
    try:
        return json.loads(get(url, headers))
    except Exception as e:
        print(f"warn: {url}: {e}", file=sys.stderr)
        return None


def gh_headers():
    tok = os.environ.get("GITHUB_TOKEN")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def clean(s):
    return (s or "").replace(ZWNJ, " ").replace("|", "/").strip()


def lesson_section(today):
    start = date.fromisoformat(DATA["course_start"])
    lessons, base = DATA["lessons"], DATA["course_url"]
    n = (today - start).days + 1
    if n < 1:
        return None
    if n <= len(lessons):
        # only list a lesson once its page is live
        while n > 1:
            try:
                get(f"{base}/{n}", timeout=15)
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    n -= 1
                    continue
                break
            except Exception:
                break
        label = f"lesson {n} of {len(lessons)}"
    else:
        n = (today - start).days % len(lessons) + 1
        label = f"lesson {n} of {len(lessons)}, revisited"
    return f"- **Blockchain in plain language, {label}:** [{clean(lessons[n-1])}]({base}/{n})"


def spotlight(today):
    projects = DATA["projects"]
    idx = (today - date.fromisoformat(DATA["course_start"])).days % len(projects)
    name = projects[idx]
    info = get_json(f"https://api.github.com/repos/{USER}/{name}", gh_headers()) or {}
    desc = clean(info.get("description")) or "Open-source project."
    return f"- **Project spotlight:** [{name}](https://github.com/{USER}/{name}): {desc}"


def writings():
    items = []
    arts = get_json(f"https://dev.to/api/articles?username={USER}&per_page=5") or []
    for a in arts:
        items.append((a["published_at"][:10], a["title"], a["url"], "Dev.to"))
    try:
        root = ET.fromstring(get(f"https://virgool.io/feed/@{USER}", timeout=15))
        for it in root.iter("item"):
            d = datetime.strptime(it.findtext("pubDate")[5:16].strip(), "%d %b %Y").date().isoformat()
            items.append((d, it.findtext("title"), it.findtext("link"), "Virgool"))
    except Exception as e:
        print(f"warn: virgool: {e}", file=sys.stderr)
    items.sort(key=lambda x: x[0], reverse=True)
    return [f"- {d} · [{clean(t)}]({u}) on {src}" for d, t, u, src in items[:4]]


def releases():
    out = []
    for name in DATA["projects"]:
        r = get_json(f"https://api.github.com/repos/{USER}/{name}/releases/latest", gh_headers())
        if r and r.get("tag_name"):
            out.append(((r.get("published_at") or "")[:10], name, r["tag_name"], r["html_url"]))
    out.sort(reverse=True)
    return [f"- {d} · [{n} {t}]({u})" for d, n, t, u in out[:4]]


def build(today):
    parts = [START, f"### Today · {today.isoformat()}", ""]
    ls = lesson_section(today)
    if ls:
        parts.append(ls)
    parts.append(spotlight(today))
    w = writings()
    if w:
        parts += ["", "**Latest writings**", ""] + w
    r = releases()
    if r:
        parts += ["", "**Latest releases**", ""] + r
    parts += ["", f"<sub>Last updated {today.isoformat()}</sub>", END]
    text = "\n".join(parts)
    assert ZWNJ not in text
    return text


def apply(readme, section):
    if START in readme and END in readme:
        return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: section, readme, flags=re.S)
    for anchor in ("### Writing", "### Tech stack", "### Connect"):
        if anchor in readme:
            return readme.replace(anchor, section + "\n\n" + anchor, 1)
    return readme.rstrip("\n") + "\n\n" + section + "\n"


def gitlab_update(section, today):
    tok = os.environ.get("GITLAB_PUSH_TOKEN")
    if not tok:
        print("GitLab: no token configured, skipping")
        return
    proj = urllib.parse.quote(f"{USER}/{USER}", safe="")
    base = f"https://gitlab.com/api/v4/projects/{proj}"
    h = {"PRIVATE-TOKEN": tok}
    try:
        cur = get(f"{base}/repository/files/README.md/raw?ref=main", h)
    except Exception as e:
        print(f"GitLab: cannot read README ({e}); check token", file=sys.stderr)
        sys.exit(1)
    new = apply(cur, section)
    if new == cur:
        print("GitLab: no changes")
        return
    body = json.dumps({
        "branch": "main",
        "commit_message": "Update daily lesson and latest writings",
        "author_name": AUTHOR_NAME, "author_email": AUTHOR_EMAIL,
        "actions": [{"action": "update", "file_path": "README.md", "content": new}],
    }).encode()
    req = urllib.request.Request(f"{base}/repository/commits", data=body, method="POST",
                                 headers={**h, "Content-Type": "application/json", "User-Agent": "profile-readme"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("GitLab: committed", json.loads(r.read())["short_id"])


def main():
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    if os.environ.get("TODAY"):
        today = date.fromisoformat(os.environ["TODAY"])
    section = build(today)
    p = ROOT / "README.md"
    if "--gitlab-only" not in sys.argv:
        old = p.read_text(encoding="utf-8")
        p.write_text(apply(old, section), encoding="utf-8")
    if "--github-only" not in sys.argv:
        gitlab_update(section, today)
    print(section)


if __name__ == "__main__":
    main()
