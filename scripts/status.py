#!/usr/bin/env python3
"""status.py: حالة الفريق من نشاط GitHub، ويكتبها في status.json (للصفحة index.html).

يقرأ بمفتاح قراءة بس (STATUS_TOKEN) من المستودعين الخاصين:
  - أحداث المستودع (رفع، تعليق، PR).
  - التشغيلات الشغالة الحين.
ويكتب لكل موظف: آخر نشاط (وقت) ووصف عام قصير.
بدون رسائل الكود ولا محتوى التعليقات ولا أي بيانات عملاء.
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

OWNER = "salim7312-oss"
REPOS = ["store-platform", "harfa-studio"]
TOKEN = os.environ.get("STATUS_TOKEN", "").strip()
NAMES = {"فهد": "fahd", "خالد": "khalid", "دوت": "dot", "ريم": "reem", "راشد": "rashed", "ماجد": "majed", "ليان": "layan", "سارة": "sara", "يوسف": "yousef"}
LABELS = {"فهد": "fahd", "ماجد": "majed", "سارة": "sara", "ليان": "layan", "خالد": "khalid"}


def get(path):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "team-status"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def by_branch(repo, ref):
    b = (ref or "").replace("refs/heads/", "")
    if repo == "harfa-studio":
        if b.startswith("majed-"):
            return "majed"
        if b.startswith("render/"):
            return "layan"
        return "rashed"
    if "custody" in b:
        return "khalid"
    if b.startswith("rashed-"):
        return "rashed"
    if b in ("main", ""):
        return None
    return "fahd"


def by_text(body, login):
    if login and "codex" in login.lower():
        return "khalid"
    m = re.search(r"من:\s*(\S+)", body or "")
    if m:
        for k, v in NAMES.items():
            if m.group(1).startswith(k):
                return v
    return None


def main():
    if not TOKEN:
        sys.exit("STATUS_TOKEN غير موجود")
    people = {}

    def note(pid, when, what):
        if not pid or not when:
            return
        cur = people.get(pid)
        if not cur or when > cur["last"]:
            people[pid] = {"last": when, "what": what}

    running = []
    for repo in REPOS:
        try:
            events = get(f"/repos/{OWNER}/{repo}/events?per_page=100")
        except Exception as ex:  # ما يوقف الكل لو مستودع واحد فشل
            print(repo, "events failed:", type(ex).__name__)
            events = []
        for e in events:
            t, p, when = e.get("type"), e.get("payload") or {}, e.get("created_at")
            login = (e.get("actor") or {}).get("login", "")
            if t == "PushEvent":
                b = (p.get("ref") or "").replace("refs/heads/", "")
                note(by_branch(repo, b), when, f"رفع على فرع {b}")
            elif t in ("IssueCommentEvent", "PullRequestReviewCommentEvent"):
                n = (p.get("issue") or p.get("pull_request") or {}).get("number")
                pid = by_text((p.get("comment") or {}).get("body"), login)
                note(pid, when, f"كتب في #{n}")
            elif t == "PullRequestEvent":
                pr = p.get("pull_request") or {}
                act = {"opened": "فتح", "closed": "قفل" if not pr.get("merged") else "دمج", "synchronize": "حدّث",
                       "reopened": "أعاد فتح"}.get(p.get("action"), p.get("action"))
                note(by_branch(repo, (pr.get("head") or {}).get("ref")), when, f"{act} PR #{pr.get('number')}")
        if not events:  # بعض المستودعات ما ترجع أحداث: نقرأ آخر رفعة لكل فرع بدالها
            try:
                branches = [b["name"] for b in get(f"/repos/{OWNER}/{repo}/branches?per_page=100")]
            except Exception as ex:
                print(repo, "branches failed:", type(ex).__name__)
                branches = []
            for b in branches[:40]:
                pid = by_branch(repo, b)
                if not pid or b == "main":
                    continue
                try:
                    c = get(f"/repos/{OWNER}/{repo}/commits/{urllib.request.quote(b, safe='')}")
                    note(pid, ((c.get("commit") or {}).get("committer") or {}).get("date"), f"رفع على فرع {b}")
                except Exception as ex:
                    print(repo, b, "commit failed:", type(ex).__name__)
        try:
            recent = get(f"/repos/{OWNER}/{repo}/actions/runs?per_page=15").get("workflow_runs", [])
        except Exception as ex:
            print(repo, "recent runs failed:", type(ex).__name__)
            recent = []
        for r in recent:
            name = r.get("name") or ""
            pid = "layan" if name.startswith("render") else by_branch(repo, r.get("head_branch"))
            if pid and r.get("status") == "completed":
                note(pid, r.get("updated_at"), f"خلّص تشغيل {name}")
        try:
            runs = get(f"/repos/{OWNER}/{repo}/actions/runs?status=in_progress&per_page=20").get("workflow_runs", [])
        except Exception as ex:
            print(repo, "runs failed:", type(ex).__name__)
            runs = []
        for r in runs:
            name = r.get("name") or ""
            pid = "layan" if name.startswith("render") else by_branch(repo, r.get("head_branch")) or "fahd"
            running.append(pid)
            note(pid, r.get("run_started_at") or r.get("created_at"), f"يشغّل {name}")

    # صناديق الفريق: Issue مفتوحة عليها وسم موظف. آخر تعليق منه = خلّص وينتظر، غير كذا = يشتغل (لو النشاط قريب)
    state = {}
    nowdt = datetime.now(timezone.utc)
    for repo in REPOS:
        try:
            issues = get(f"/repos/{OWNER}/{repo}/issues?state=open&per_page=50")
        except Exception as ex:
            print(repo, "issues failed:", type(ex).__name__)
            issues = []
        for it in issues:
            if it.get("pull_request"):
                continue
            for lb in it.get("labels") or []:
                pid = LABELS.get(lb.get("name"))
                if not pid:
                    continue
                try:
                    cs = get(f"/repos/{OWNER}/{repo}/issues/{it['number']}/comments?per_page=100")
                except Exception:
                    cs = []
                last = cs[-1] if cs else None
                mine = bool(last and by_text(last.get("body"), (last.get("user") or {}).get("login")) == pid)
                when = (last or it).get("updated_at") or it.get("updated_at")
                age = (nowdt - datetime.fromisoformat(when.replace("Z", "+00:00"))).total_seconds() / 60
                st = "wait" if mine else ("work" if age < 90 else None)
                if st and state.get(pid) != "work":
                    state[pid] = st
                    note(pid, when, f"خلّص مهمة #{it['number']}، ينتظر الرد" if st == "wait" else f"يشتغل على مهمة #{it['number']}")
    for pid in set(running):
        state[pid] = "work"
    for pid, st in state.items():
        people.setdefault(pid, {"last": nowdt.strftime("%Y-%m-%dT%H:%M:%SZ"), "what": ""})["state"] = st
    if any(v == "wait" for v in state.values()):
        people.setdefault("saleem", {"last": nowdt.strftime("%Y-%m-%dT%H:%M:%SZ"), "what": "عنده قرارات تنتظره"})["state"] = "wait"
    if any(v == "work" for v in state.values()):
        people.setdefault("rashed", {"last": nowdt.strftime("%Y-%m-%dT%H:%M:%SZ"), "what": "يتابع الفريق"})["state"] = "work"

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for pid in set(running):
        people[pid]["running"] = True
    out = {"updated": now, "people": people}
    with open("status.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
