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


def research_line(today):
    """Today's article of the daily research series, only once it is live on the site."""
    sources = [
        "https://raw.githubusercontent.com/sadrmanesh/ai-blockchain-daily/main/today.json",
        "https://mohammadnasser.com/daily/archive.json",
    ]
    for url in sources:
        try:
            data = json.loads(get(url, timeout=15))
        except Exception as e:
            print(f"warn: {url}: {e}", file=sys.stderr)
            continue
        if isinstance(data, dict) and "days" in data:
            days = [d for d in data.get("days") or [] if d.get("date") == today.isoformat()]
            data = days[0] if days else None
        if not isinstance(data, dict) or data.get("date") != today.isoformat():
            continue
        title, url_en, url_fa = clean(data.get("title_en")), data.get("url_en"), data.get("url_fa")
        if not (title and url_en):
            continue
        line = f"- **Research note, day {int(data['day'])} of 365:** [{title}]({url_en})"
        if url_fa:
            line += f" · [فارسی]({url_fa})"
        return line
    return None


def spotlight(today):
    projects = DATA["projects"]
    idx = (today - date.fromisoformat(DATA["course_start"])).days % len(projects)
    name = projects[idx]
    info = get_json(f"https://api.github.com/repos/{USER}/{name}", gh_headers()) or {}
    desc = clean(info.get("description")) or "Open-source project."
    return f"- **Project spotlight:** [{name}](https://github.com/{USER}/{name}): {desc}"


def writings():
    items = []
    arts = get_json(f"https://dev.to/api/articles?username={USER}&per_page=5")
    ok = isinstance(arts, list)
    arts = arts or []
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
    return [f"- {d} · [{clean(t)}]({u}) on {src}" for d, t, u, src in items[:4]], ok


def releases():
    out = []
    failed = False
    for name in DATA["projects"]:
        r = get_json(f"https://api.github.com/repos/{USER}/{name}/releases/latest", gh_headers())
        if not isinstance(r, dict) or "tag_name" not in r and "message" in r:
            failed = True
        if isinstance(r, dict) and r.get("tag_name"):
            out.append(((r.get("published_at") or "")[:10], name, r["tag_name"], r["html_url"]))
    out.sort(reverse=True)
    return [f"- {d} · [{n} {t}]({u})" for d, n, t, u in out[:4]], not failed


def spotlight_line(today):
    projects = DATA["projects"]
    idx = (today - date.fromisoformat(DATA["course_start"])).days % len(projects)
    name = projects[idx]
    info = get_json(f"https://api.github.com/repos/{USER}/{name}", gh_headers())
    ok = isinstance(info, dict) and "description" in info
    desc = clean(info.get("description")) if ok else ""
    desc = desc or "Open-source project."
    return f"- **Project spotlight:** [{name}](https://github.com/{USER}/{name}): {desc}", ok


def build(today):
    parts = [START, f"### Today · {today.isoformat()}", ""]
    ls = lesson_section(today)
    if ls:
        parts.append(ls)
    try:
        rl = research_line(today)
    except Exception as e:
        print(f"warn: research line: {e}", file=sys.stderr)
        rl = None
    if rl:
        parts.append(rl)
    sl, s_ok = spotlight_line(today)
    parts.append(sl)
    w, w_ok = writings()
    if w:
        parts += ["", "**Latest writings**", ""] + w
    r, r_ok = releases()
    if r:
        parts += ["", "**Latest releases**", ""] + r
    parts += ["", f"<sub>Last updated {today.isoformat()}</sub>", END]
    text = "\n".join(parts)
    assert ZWNJ not in text
    return text, {"writings": w_ok, "releases": r_ok, "spotlight": s_ok}


def keep_previous(section, readme, ok):
    """If a source could not be fetched, keep that list from the previous section."""
    prev = re.search(re.escape(START) + r".*?" + re.escape(END), readme, re.S)
    if not prev:
        return section

    def block(text, heading):
        m = re.search(r"\*\*" + heading + r"\*\*\n\n((?:- .*\n)+)", text)
        return m.group(1) if m else None

    for key, heading in (("writings", "Latest writings"), ("releases", "Latest releases")):
        if ok.get(key):
            continue
        old = block(prev.group(0), heading)
        if not old:
            continue
        cur = re.search(r"\*\*" + heading + r"\*\*\n\n((?:- .*\n)+)", section)
        if cur:
            section = section[:cur.start(1)] + old + section[cur.end(1):]
        elif heading == "Latest releases" and "**Latest writings**" in section:
            section = section.replace("\n<sub>Last updated", f"\n**{heading}**\n\n{old}\n<sub>Last updated", 1)
        print(f"kept previous {heading.lower()} (source unavailable)")
    if not ok.get("spotlight"):
        cur = re.search(r"^- \*\*Project spotlight:\*\* \[([^\]]+)\].*$", section, re.M)
        was = re.search(r"^- \*\*Project spotlight:\*\* \[([^\]]+)\].*$", prev.group(0), re.M)
        if cur and was and cur.group(1) == was.group(1):
            section = section[:cur.start()] + was.group(0) + section[cur.end():]
            print("kept previous project spotlight (source unavailable)")
    return section


def apply(readme, section):
    if START in readme and END in readme:
        return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: section, readme, flags=re.S)
    for anchor in ("### Writing", "### Tech stack", "### Connect"):
        if anchor in readme:
            return readme.replace(anchor, section + "\n\n" + anchor, 1)
    return readme.rstrip("\n") + "\n\n" + section + "\n"


def gitlab_update(section, today, ok):
    tok = os.environ.get("GITLAB_PUSH_TOKEN")
    if not tok:
        print("GitLab: no token configured, skipping")
        return
    import base64, subprocess, tempfile
    auth = base64.b64encode(f"oauth2:{tok}".encode()).decode()
    git_env = {**os.environ,
               "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": "http.https://gitlab.com/.extraheader",
               "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {auth}",
               "GIT_AUTHOR_NAME": AUTHOR_NAME, "GIT_AUTHOR_EMAIL": AUTHOR_EMAIL,
               "GIT_COMMITTER_NAME": AUTHOR_NAME, "GIT_COMMITTER_EMAIL": AUTHOR_EMAIL}

    def git(*args, cwd):
        r = subprocess.run(["git", *args], cwd=cwd, env=git_env, capture_output=True, text=True)
        if r.returncode != 0:
            msg = (r.stderr or r.stdout).replace(tok, "***").replace(auth, "***")
            raise RuntimeError(f"git {args[0]} failed: {msg.strip()[:300]}")
        return r.stdout

    try:
        with tempfile.TemporaryDirectory() as d:
            git("clone", "-q", "--branch", "main", f"https://gitlab.com/{USER}/{USER}.git", ".", cwd=d)
            p = Path(d) / "README.md"
            cur = p.read_text(encoding="utf-8")
            new = apply(cur, keep_previous(section, cur, ok))
            if new == cur:
                print("GitLab: no changes")
                return
            p.write_text(new, encoding="utf-8")
            git("add", "README.md", cwd=d)
            git("commit", "-q", "-m", "Update daily lesson and latest writings", cwd=d)
            git("push", "-q", "origin", "main", cwd=d)
            print("GitLab: committed", git("rev-parse", "--short", "HEAD", cwd=d).strip())
    except Exception as e:
        print(f"GitLab: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    if os.environ.get("TODAY"):
        today = date.fromisoformat(os.environ["TODAY"])
    section, ok = build(today)
    p = ROOT / "README.md"
    old = p.read_text(encoding="utf-8")
    if "--gitlab-only" not in sys.argv:
        p.write_text(apply(old, keep_previous(section, old, ok)), encoding="utf-8")
    if "--github-only" not in sys.argv:
        gitlab_update(section, today, ok)
    print(section)


if __name__ == "__main__":
    main()
