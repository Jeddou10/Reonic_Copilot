"""Build the project map: docs/project_map/map.json -> docs/project_map/index.html (one self-contained page).

The map is the team's picture of the whole project: every area, component and small point, coloured by status
(green done, amber partly, blue in progress, red not started, purple blocked, grey stretch). This script:
- checks each point's `detect` rule against the repo, so a "done" claim without code shows up as a warning;
- finds things that exist but are not on the map yet (backend packages, skills, tasks in docs/TASKS.md);
- adds live repo facts (branch, commit, test count, lines of code) and renders the page.

Standard library only, so it runs anywhere and fast enough for a hook.

    python scripts/build_project_map.py            # rebuild the page, print a summary and warnings
    python scripts/build_project_map.py --open     # rebuild and open it in the browser
    python scripts/build_project_map.py --check    # exit 1 if the map has errors (claims without code, unmapped work)
    python scripts/build_project_map.py --hook     # used by the Claude Code Stop hook (see .claude/settings.json)

Skill: .claude/skills/code-chart/SKILL.md
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import re
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "docs" / "project_map" / "map.json"
OUT = ROOT / "docs" / "project_map" / "index.html"
HOOK_STATE = ROOT / ".cache" / "project_map_hook.json"

STATUSES = ["done", "partial", "doing", "todo", "blocked", "stretch"]
WEIGHT = {"done": 1.0, "partial": 0.5, "doing": 0.25, "todo": 0.0, "blocked": 0.0}
CODE_DIRS = ("backend/src/", "frontend/src/", "eval/", "scripts/", "contracts/", "data/testcases/", ".claude/skills/")
BIG_CHANGE_LINES = 15


# --------------------------------------------------------------------------------------------- repo facts


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10,
                              check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def repo_facts() -> dict:
    tests = 0
    for f in glob.glob(str(ROOT / "backend" / "tests" / "**" / "test_*.py"), recursive=True):
        tests += len(re.findall(r"^\s*def test_", Path(f).read_text(encoding="utf-8", errors="ignore"), re.MULTILINE))
    loc = 0
    for f in glob.glob(str(ROOT / "backend" / "src" / "**" / "*.py"), recursive=True):
        loc += sum(1 for line in Path(f).read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip())
    return {
        "branch": git("branch", "--show-current"),
        "commit": git("rev-parse", "--short", "HEAD"),
        "commitDate": git("log", "-1", "--format=%cd", "--date=format:%a %d %b %H:%M"),
        "dirtyFiles": len([x for x in git("status", "--porcelain").splitlines() if x.strip()]),
        "testFunctions": tests,
        "backendLines": loc,
        "builtAt": dt.datetime.now().strftime("%a %d %b %Y, %H:%M"),
    }


def tasks_from_md() -> dict[str, str]:
    path = ROOT / "docs" / "TASKS.md"
    if not path.exists():
        return {}
    out = {}
    for m in re.finditer(r"^\|\s*([A-Z]\d+[a-z]?)\s*\|.*\|\s*([^|]+?)\s*\|\s*$", path.read_text(encoding="utf-8"), re.MULTILINE):
        out[m[1]] = m[2]
    return out


# --------------------------------------------------------------------------------------------- detect rules


def _code_lines(py: Path) -> int:
    """Non-empty lines outside the module docstring."""
    text = py.read_text(encoding="utf-8", errors="ignore")
    text = re.sub(r'^\s*(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')', "", text, count=1)
    return sum(1 for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))


def detect(rule: dict | None) -> dict | None:
    """Check one point against the repo. Returns {ok, text} or None when the point has no rule."""
    if not rule:
        return None
    try:
        if "file" in rule:
            paths = rule["file"] if isinstance(rule["file"], list) else [rule["file"]]
            missing = [p for p in paths if not (ROOT / p).exists()]
            return {"ok": not missing, "text": "missing: " + ", ".join(missing) if missing else f"{len(paths)} file(s) present"}
        if "glob" in rule:
            n = len(glob.glob(str(ROOT / rule["glob"]), recursive=True))
            need = rule.get("min", 1)
            return {"ok": n >= need, "text": f"{n} match(es) for {rule['glob']} (need {need})"}
        if "grep" in rule:
            files = glob.glob(str(ROOT / rule["path"]), recursive=True)
            pat = re.compile(rule["grep"], re.MULTILINE)
            hits = [Path(f).relative_to(ROOT).as_posix() for f in files if Path(f).is_file()
                    and pat.search(Path(f).read_text(encoding="utf-8", errors="ignore"))]
            return {"ok": bool(hits), "text": f"found in {hits[0]}" if hits else f"/{rule['grep']}/ not found in {rule['path']}"}
        if "module" in rule:
            pkg = ROOT / rule["module"]
            files = list(pkg.rglob("*.py")) if pkg.is_dir() else ([pkg] if pkg.exists() else [])
            lines = sum(_code_lines(f) for f in files)
            need = rule.get("min", 15)
            return {"ok": lines >= need, "text": f"{lines} code lines in {rule['module']} (need {need}; below = stub)"}
        if "tests" in rule:
            n = 0
            for f in glob.glob(str(ROOT / rule["tests"]), recursive=True):
                n += len(re.findall(r"^\s*def test_", Path(f).read_text(encoding="utf-8", errors="ignore"), re.MULTILINE))
            need = rule.get("min", 1)
            return {"ok": n >= need, "text": f"{n} test(s) in {rule['tests']} (need {need})"}
    except (OSError, re.error) as exc:
        return {"ok": False, "text": f"rule error: {exc}"}
    return {"ok": False, "text": f"unknown rule {rule}"}


# --------------------------------------------------------------------------------------------- build


def progress(points: list[dict]) -> tuple[float, dict]:
    counts = {s: 0 for s in STATUSES}
    for p in points:
        counts[p["status"]] += 1
    counted = [p for p in points if p["status"] != "stretch"]
    pct = 100 * sum(WEIGHT[p["status"]] for p in counted) / len(counted) if counted else 100.0
    return round(pct, 1), counts


def rollup(counts: dict, total: int) -> str:
    if counts["blocked"]:
        return "blocked"
    real = total - counts["stretch"]
    if real == 0:
        return "stretch"
    if counts["done"] == real:
        return "done"
    if counts["done"] or counts["partial"] or counts["doing"]:
        return "doing" if counts["doing"] else "partial"
    return "todo"


def build() -> dict:
    data = json.loads(MAP.read_text(encoding="utf-8"))
    tasks = tasks_from_md()
    warnings: list[dict] = []
    mapped_paths: set[str] = set()
    mapped_tasks: set[str] = set()
    all_points: list[dict] = []
    ids: set[str] = set()

    for area in data["areas"]:
        area_points = []
        for comp in area["components"]:
            mapped_paths.update(p.rstrip("/") for p in comp.get("paths", []))
            for pt in comp["points"]:
                if pt["status"] not in STATUSES:
                    warnings.append({"level": "error", "where": pt["id"], "text": f"unknown status '{pt['status']}'"})
                    pt["status"] = "todo"
                if pt["id"] in ids:
                    warnings.append({"level": "error", "where": pt["id"], "text": "duplicate point id"})
                ids.add(pt["id"])
                if pt.get("task"):
                    mapped_tasks.add(pt["task"])
                    if pt["task"] in tasks:
                        pt["taskStatus"] = tasks[pt["task"]]
                pt["check"] = detect(pt.get("detect"))
                chk = pt["check"]
                if chk and pt["status"] == "done" and not chk["ok"]:
                    warnings.append({"level": "error", "where": pt["id"], "text": f"marked done, but the check failed: {chk['text']}"})
                elif chk and pt["status"] in {"todo", "blocked"} and chk["ok"]:
                    warnings.append({"level": "info", "where": pt["id"], "text": f"code found ({chk['text']}): is it done or partly done now?"})
                pt["area"], pt["component"] = area["id"], comp["id"]
                area_points.append(pt)
            comp["pct"], comp["counts"] = progress(comp["points"])
            comp["status"] = rollup(comp["counts"], len(comp["points"]))
        area["pct"], area["counts"] = progress(area_points)
        area["status"] = rollup(area["counts"], len(area_points))
        all_points += area_points

    # work that exists but is not on the map
    for pkg in sorted((ROOT / "backend" / "src" / "copilot").iterdir()):
        rel = pkg.relative_to(ROOT).as_posix()
        if pkg.name.startswith("__") or (pkg.is_file() and pkg.suffix != ".py"):
            continue
        if not any(rel == m or rel.startswith(m + "/") or m.startswith(rel + "/") for m in mapped_paths):
            warnings.append({"level": "error", "where": rel, "text": "backend code that is not on the map: add a component or point"})
    for skill in sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")):
        rel = skill.parent.relative_to(ROOT).as_posix()
        if rel not in mapped_paths:
            warnings.append({"level": "error", "where": rel, "text": "skill not on the map: add it under Agentic workspace"})
    for tid, st in tasks.items():
        if tid not in mapped_tasks:
            warnings.append({"level": "error", "where": f"TASKS {tid}", "text": f"task in docs/TASKS.md ({st}) has no point on the map"})
        elif st.lower().startswith("done") and any(p.get("task") == tid and p["status"] in {"todo", "blocked"} for p in all_points):
            warnings.append({"level": "info", "where": f"TASKS {tid}", "text": "TASKS.md says done, but some of its points are still not started"})

    total_pct, total_counts = progress(all_points)
    data["summary"] = {"pct": total_pct, "counts": total_counts, "points": len(all_points)}
    data["warnings"] = warnings
    data["facts"] = repo_facts()
    def pr_number(p: dict) -> int:
        m = re.search(r"(\d+)\s*$", str(p.get("pr", "")))
        return int(m.group(1)) if m else 0

    # Newest date first; on the same date, later pull requests first, then later on the map.
    dated = [(p["updated"], pr_number(p), i, p) for i, p in enumerate(all_points) if p.get("updated")]
    dated.sort(key=lambda t: t[:3], reverse=True)
    data["recent"] = [
        {"id": p["id"], "title": p["title"], "status": p["status"], "updated": p["updated"], "component": p["component"]}
        for *_, p in dated[:10]
    ]
    return data


def render(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE.replace("__MAP_JSON__", payload).replace("__TITLE__", data.get("project", "Project map"))


# --------------------------------------------------------------------------------------------- hook


def changed_code() -> tuple[list[str], int, bool]:
    """Files changed vs HEAD (plus untracked) in code areas, total changed lines, and whether map.json changed."""
    names = set(git("diff", "--name-only", "HEAD").splitlines()) | set(
        git("ls-files", "--others", "--exclude-standard").splitlines()
    )
    code = sorted(n for n in names if n.startswith(CODE_DIRS))
    lines = 0
    for row in git("diff", "--numstat", "HEAD").splitlines():
        parts = row.split("\t")
        if len(parts) == 3 and parts[2].startswith(CODE_DIRS) and parts[0].isdigit():
            lines += int(parts[0]) + int(parts[1])
    for n in code:
        if n not in git("diff", "--name-only", "HEAD").splitlines():  # untracked: count its lines
            try:
                lines += sum(1 for _ in (ROOT / n).open(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    return code, lines, "docs/project_map/map.json" in names


def hook() -> int:
    """Stop hook: rebuild the page; after a big code change without a map update, ask the agent once to update it.

    Never fails: any problem becomes a one-line notice for the user, never a broken session.
    """
    try:
        return _hook()
    except Exception as exc:  # noqa: BLE001 - the map must never break a session
        print(json.dumps({"systemMessage": f"project map hook skipped: {exc}"}))
        return 0


def _hook() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(build()), encoding="utf-8")
    code, lines, map_changed = changed_code()
    if map_changed or not code or lines < BIG_CHANGE_LINES:
        return 0
    fingerprint = hashlib.sha1(("|".join(code) + str(lines)).encode()).hexdigest()
    state = json.loads(HOOK_STATE.read_text(encoding="utf-8")) if HOOK_STATE.exists() else {}
    if state.get("fingerprint") == fingerprint:
        return 0  # already asked for this exact change set
    HOOK_STATE.parent.mkdir(parents=True, exist_ok=True)
    HOOK_STATE.write_text(json.dumps({"fingerprint": fingerprint}), encoding="utf-8")
    shown = ", ".join(code[:6]) + (f" and {len(code) - 6} more" if len(code) > 6 else "")
    print(json.dumps({
        "decision": "block",
        "reason": (
            f"Project map check: {len(code)} code file(s) changed ({lines} lines: {shown}) but docs/project_map/map.json "
            "was not updated. Follow .claude/skills/code-chart/SKILL.md: add or update the points for what was built "
            "(status, files, tests, detect rule, updated date), run `python scripts/build_project_map.py`, fix its "
            "warnings, then tell the user what moved on the map. If the change does not affect any feature, say so in one line."
        ),
    }))
    return 0


def main(argv: list[str]) -> int:
    if "--hook" in argv:
        return hook()
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(data), encoding="utf-8")
    s, c = data["summary"], data["summary"]["counts"]
    print(f"Project map: {s['pct']}% done | {s['points']} points | done {c['done']}, partly {c['partial']}, "
          f"in progress {c['doing']}, not started {c['todo']}, blocked {c['blocked']}, stretch {c['stretch']}")
    for area in data["areas"]:
        print(f"  {area['pct']:5.1f}%  {area['title']}")
    errors = [w for w in data["warnings"] if w["level"] == "error"]
    for w in data["warnings"]:
        print(f"  [{w['level']}] {w['where']}: {w['text']}")
    print(f"Wrote {OUT.relative_to(ROOT).as_posix()}")
    if "--open" in argv:
        webbrowser.open(OUT.as_uri())
    return 1 if ("--check" in argv and errors) else 0


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ · Project map</title>
<style>
  :root {
    --bg: #f6f7f9; --card: #ffffff; --ink: #111827; --muted: #6b7280; --line: #e5e7eb;
    --done: #15803d; --done-bg: #dcfce7; --partial: #b45309; --partial-bg: #fef3c7;
    --doing: #1d4ed8; --doing-bg: #dbeafe; --todo: #b91c1c; --todo-bg: #fee2e2;
    --blocked: #6d28d9; --blocked-bg: #ede9fe; --stretch: #4b5563; --stretch-bg: #f3f4f6;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--ink); background: var(--bg); }
  header { background: linear-gradient(120deg, #0f172a, #1e3a5f); color: #fff; padding: 28px 32px 24px; }
  .wrap { max-width: 1480px; margin: 0 auto; }
  .top { display: grid; grid-template-columns: auto 1fr auto; gap: 28px; align-items: center; }
  h1 { margin: 0 0 4px; font-size: 26px; letter-spacing: -0.01em; }
  .sub { color: #cbd5e1; font-size: 13px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
  .chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px; font-size: 13px; font-weight: 600; }
  .countdown { text-align: right; }
  .countdown .big { font-size: 30px; font-weight: 800; font-variant-numeric: tabular-nums; }
  .countdown .lbl { color: #cbd5e1; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; }
  .facts { display: flex; gap: 18px; margin-top: 10px; color: #cbd5e1; font-size: 13px; justify-content: flex-end; flex-wrap: wrap; }
  .facts b { color: #fff; }
  .ring text { font-weight: 800; }
  main { padding: 22px 32px 60px; }
  .toolbar { position: sticky; top: 0; z-index: 5; background: rgba(246,247,249,.95); backdrop-filter: blur(6px); padding: 12px 0; display: flex; gap: 10px; flex-wrap: wrap; align-items: center; border-bottom: 1px solid var(--line); margin-bottom: 18px; }
  .toolbar button, .toolbar input { font: inherit; border: 1px solid var(--line); background: #fff; border-radius: 8px; padding: 6px 12px; cursor: pointer; }
  .toolbar button.on { border-color: var(--ink); box-shadow: inset 0 0 0 1px var(--ink); }
  .toolbar input { cursor: text; min-width: 260px; }
  .spacer { flex: 1; }
  h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin: 26px 0 10px; }
  .flow { display: flex; flex-wrap: wrap; align-items: stretch; row-gap: 12px; padding: 4px 2px 10px; }
  .stage { flex: 0 0 158px; background: var(--card); border: 1px solid var(--line); border-top: 6px solid; border-radius: 10px; padding: 10px 12px; cursor: pointer; transition: transform .12s, box-shadow .12s; }
  .stage:hover { transform: translateY(-2px); box-shadow: 0 6px 16px rgba(0,0,0,.08); }
  .stage .n { font-size: 11px; color: var(--muted); font-weight: 700; }
  .stage .t { font-weight: 700; font-size: 14px; margin: 2px 0 8px; min-height: 38px; }
  .arrow { flex: 0 0 26px; display: flex; align-items: center; justify-content: center; color: #9ca3af; font-size: 20px; }
  .bar { height: 8px; background: #eef0f3; border-radius: 99px; overflow: hidden; display: flex; }
  .bar span { display: block; height: 100%; }
  .pct { font-size: 12px; color: var(--muted); margin-top: 4px; font-variant-numeric: tabular-nums; }
  .panels { display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; }
  .panel { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; }
  .panel h3 { margin: 0 0 8px; font-size: 15px; }
  .warn { display: grid; grid-template-columns: 22px 1fr; gap: 6px; padding: 6px 0; border-top: 1px dashed var(--line); font-size: 13px; }
  .warn:first-of-type { border-top: 0; }
  .warn code { font-size: 12px; }
  .recent { display: flex; gap: 8px; align-items: center; padding: 5px 0; font-size: 13px; border-top: 1px dashed var(--line); }
  .recent:first-of-type { border-top: 0; }
  .area { margin-top: 30px; }
  .area-head { display: grid; grid-template-columns: auto 1fr 260px; gap: 14px; align-items: center; margin-bottom: 12px; }
  .area-head .ico { font-size: 26px; }
  .area-head h2 { margin: 0; color: var(--ink); font-size: 19px; text-transform: none; letter-spacing: 0; }
  .area-head p { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 14px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; display: flex; flex-direction: column; }
  .card .stripe { height: 6px; }
  .card .body { padding: 12px 14px 8px; }
  .card .head { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; }
  .card h4 { margin: 0; font-size: 16px; }
  .card .desc { color: var(--muted); font-size: 13px; margin: 4px 0 8px; }
  .tags { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 8px; }
  .tag { font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 6px; background: #f1f5f9; color: #334155; }
  .pill { font-size: 12px; font-weight: 700; padding: 3px 9px; border-radius: 999px; white-space: nowrap; }
  ul.points { list-style: none; margin: 8px 0 0; padding: 0; border-top: 1px solid var(--line); }
  ul.points li { border-bottom: 1px solid #f1f3f5; }
  .pt { display: grid; grid-template-columns: 24px 1fr auto; gap: 8px; align-items: center; padding: 7px 2px; cursor: pointer; }
  .pt:hover { background: #fafbfc; }
  .dot { width: 20px; height: 20px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 900; color: #fff; }
  .pt .ttl { font-size: 14px; }
  .pt .mini { font-size: 11px; color: var(--muted); }
  .detail { display: none; padding: 4px 4px 12px 34px; font-size: 13px; color: #374151; }
  li.open .detail { display: block; }
  .detail .row { margin: 4px 0; }
  .detail code { background: #f3f4f6; padding: 1px 6px; border-radius: 5px; font-size: 12px; }
  .ok { color: var(--done); font-weight: 700; } .ko { color: var(--todo); font-weight: 700; }
  .hidden { display: none !important; }
  footer { color: var(--muted); font-size: 13px; margin-top: 40px; border-top: 1px solid var(--line); padding-top: 16px; }
  .legend { display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 8px; }
  @media (max-width: 900px) { .top, .panels, .area-head { grid-template-columns: 1fr; } .countdown { text-align: left; } .facts { justify-content: flex-start; } }
</style>
</head>
<body>
<header><div class="wrap">
  <div class="top">
    <svg class="ring" width="118" height="118" viewBox="0 0 118 118" id="ring"></svg>
    <div>
      <h1 id="title"></h1>
      <div class="sub" id="sub"></div>
      <div class="chips" id="chips"></div>
    </div>
    <div class="countdown">
      <div class="lbl">Time to submission</div>
      <div class="big" id="countdown">–</div>
      <div class="lbl" id="deadline"></div>
      <div class="facts" id="facts"></div>
    </div>
  </div>
</div></header>
<main><div class="wrap">
  <div class="toolbar" id="toolbar">
    <span style="font-weight:700">Show:</span>
    <span id="filters"></span>
    <input id="search" placeholder="Search points, files, task ids…">
    <span class="spacer"></span>
    <button id="gaps">Only what is left</button>
    <button id="expand">Expand all</button>
  </div>

  <h2>Pipeline at a glance: click a stage</h2>
  <div class="flow" id="flow"></div>

  <div class="panels">
    <div class="panel"><h3 id="warn-title">Checks</h3><div id="warnings"></div></div>
    <div class="panel"><h3>Recently updated</h3><div id="recent"></div></div>
  </div>

  <div id="areas"></div>

  <footer>
    <div class="legend" id="legend"></div>
    Generated by <code>scripts/build_project_map.py</code> from <code>docs/project_map/map.json</code>.
    To update: type <code>/code-chart</code> in Claude Code, or edit the JSON and run <code>python scripts/build_project_map.py --open</code>.
    Each point with a check is verified against the code on every build; a green claim without code shows up under Checks.
  </footer>
</div></main>

<script>
const M = __MAP_JSON__;
const S = {
  done:    {label: "Done",           icon: "✓", c: "var(--done)",    bg: "var(--done-bg)"},
  partial: {label: "Partly done",    icon: "◐", c: "var(--partial)", bg: "var(--partial-bg)"},
  doing:   {label: "In progress",    icon: "▶", c: "var(--doing)",   bg: "var(--doing-bg)"},
  todo:    {label: "Not started",    icon: "✗", c: "var(--todo)",    bg: "var(--todo-bg)"},
  blocked: {label: "Blocked",        icon: "!", c: "var(--blocked)", bg: "var(--blocked-bg)"},
  stretch: {label: "Stretch / later", icon: "○", c: "var(--stretch)", bg: "var(--stretch-bg)"},
};
const ORDER = ["done", "partial", "doing", "todo", "blocked", "stretch"];
const esc = s => String(s ?? "").replace(/[&<>"]/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[ch]));
const pill = st => `<span class="pill" style="color:${S[st].c};background:${S[st].bg}">${S[st].icon} ${S[st].label}</span>`;
const dot = st => `<span class="dot" style="background:${S[st].c}" title="${S[st].label}">${S[st].icon}</span>`;
function bar(counts, total) {
  const real = Math.max(1, total);
  return `<div class="bar">${ORDER.map(k => counts[k] ? `<span style="width:${100 * counts[k] / real}%;background:${S[k].c}" title="${counts[k]} ${S[k].label}"></span>` : "").join("")}</div>`;
}
const total = c => ORDER.reduce((a, k) => a + (c[k] || 0), 0);

// header
document.getElementById("title").textContent = M.project;
const F = M.facts;
document.getElementById("sub").innerHTML = `${esc(M.tagline || "")}<br>Branch <b>${esc(F.branch)}</b> · commit <b>${esc(F.commit)}</b> (${esc(F.commitDate)}) · built ${esc(F.builtAt)}${F.dirtyFiles ? ` · <b>${F.dirtyFiles}</b> uncommitted file(s)` : ""}`;
const sc = M.summary.counts;
document.getElementById("chips").innerHTML = ORDER.filter(k => sc[k]).map(k => `<span class="chip" style="background:${S[k].bg};color:${S[k].c}">${S[k].icon} ${sc[k]} ${S[k].label}</span>`).join("");
document.getElementById("facts").innerHTML = `<span><b>${M.summary.points}</b> points</span><span><b>${F.testFunctions}</b> tests</span><span><b>${F.backendLines}</b> backend lines</span>`;
(function ring() {
  const r = 50, C = 2 * Math.PI * r; let off = 0; let arcs = "";
  const real = total(sc) - (sc.stretch || 0) || 1;
  for (const k of ["done", "partial", "doing", "blocked", "todo"]) {
    const n = sc[k] || 0; if (!n) continue;
    const len = C * n / real;
    arcs += `<circle cx="59" cy="59" r="${r}" fill="none" stroke="${getComputedStyle(document.documentElement).getPropertyValue("--" + k)}" stroke-width="14" stroke-dasharray="${len} ${C - len}" stroke-dashoffset="${-off}" transform="rotate(-90 59 59)"/>`;
    off += len;
  }
  document.getElementById("ring").innerHTML = `<circle cx="59" cy="59" r="${r}" fill="none" stroke="rgba(255,255,255,.12)" stroke-width="14"/>${arcs}<text x="59" y="57" text-anchor="middle" fill="#fff" font-size="24">${Math.round(M.summary.pct)}%</text><text x="59" y="76" text-anchor="middle" fill="#cbd5e1" font-size="11">overall</text>`;
})();
(function countdown() {
  const end = new Date(M.deadline);
  document.getElementById("deadline").textContent = M.deadlineLabel || end.toString();
  function tick() {
    const ms = end - new Date();
    if (ms <= 0) { document.getElementById("countdown").textContent = "Deadline passed"; return; }
    const h = Math.floor(ms / 3.6e6), m = Math.floor(ms % 3.6e6 / 6e4);
    document.getElementById("countdown").textContent = `${h} h ${String(m).padStart(2, "0")} min`;
  }
  tick(); setInterval(tick, 30000);
})();

// pipeline strip
const comps = M.areas.flatMap(a => a.components.map(c => ({...c, area: a.id})));
const stages = comps.filter(c => c.stage).sort((a, b) => a.stage - b.stage);
document.getElementById("flow").innerHTML = stages.map((c, i) =>
  `${i ? '<div class="arrow">→</div>' : ""}<div class="stage" style="border-top-color:${S[c.status].c}" onclick="go('${c.id}')">
     <div class="n">STAGE ${c.stage} · ${S[c.status].icon} ${S[c.status].label}</div><div class="t">${esc(c.title)}</div>
     ${bar(c.counts, c.points.length)}<div class="pct">${c.pct}% · ${c.counts.done}/${c.points.length - c.counts.stretch} points</div></div>`).join("");

// checks and recent
const W = M.warnings;
const errs = W.filter(w => w.level === "error").length;
document.getElementById("warn-title").innerHTML = errs ? `Checks: <span class="ko">${errs} to fix</span>` : `Checks: <span class="ok">all claims match the code</span>`;
document.getElementById("warnings").innerHTML = W.length ? W.map(w => `<div class="warn"><span>${w.level === "error" ? "⚠️" : "💡"}</span><div><code>${esc(w.where)}</code> ${esc(w.text)}</div></div>`).join("")
  : `<div class="warn"><span>✅</span><div>Every "done" point passed its check, and everything in the repo is on the map.</div></div>`;
document.getElementById("recent").innerHTML = M.recent.map(r => `<div class="recent">${dot(r.status)}<span style="flex:1">${esc(r.title)}</span><span class="mini" style="color:var(--muted)">${esc(r.updated)}</span></div>`).join("") || "<div class='recent'>No dates yet.</div>";

// areas
document.getElementById("areas").innerHTML = M.areas.map(a => `
  <section class="area" id="area-${a.id}">
    <div class="area-head"><div class="ico">${a.icon || "■"}</div>
      <div><h2>${esc(a.title)} ${pill(a.status)}</h2><p>${esc(a.description || "")}</p></div>
      <div>${bar(a.counts, total(a.counts))}<div class="pct">${a.pct}% done · ${a.counts.done} done, ${a.counts.todo} not started</div></div></div>
    <div class="grid">${a.components.map(card).join("")}</div>
  </section>`).join("");

function card(c) {
  const tags = [...(c.stage ? [`Stage ${c.stage}`] : []), ...(c.tasks || [])].map(t => `<span class="tag">${esc(t)}</span>`).join("");
  return `<div class="card" id="comp-${c.id}" data-status="${c.status}">
    <div class="stripe" style="background:${S[c.status].c}"></div>
    <div class="body">
      <div class="head"><h4>${esc(c.title)}</h4>${pill(c.status)}</div>
      <div class="desc">${esc(c.description || "")}</div>
      <div class="tags">${tags}${(c.paths || []).map(p => `<span class="tag" style="background:#eef2ff;color:#3730a3">${esc(p)}</span>`).join("")}</div>
      ${bar(c.counts, c.points.length)}<div class="pct">${c.pct}% · ${c.counts.done} of ${c.points.length - c.counts.stretch} points done</div>
      <ul class="points">${c.points.map(point).join("")}</ul>
    </div></div>`;
}
function point(p) {
  const chk = p.check ? `<div class="row">Check: <span class="${p.check.ok ? "ok" : "ko"}">${p.check.ok ? "✓ passes" : "✗ fails"}</span> · ${esc(p.check.text)}</div>` : "";
  const files = (p.files || []).length ? `<div class="row">Files: ${p.files.map(f => `<code>${esc(f)}</code>`).join(" ")}</div>` : "";
  const tests = (p.tests || []).length ? `<div class="row">Tests: ${p.tests.map(f => `<code>${esc(f)}</code>`).join(" ")}</div>` : "";
  const task = p.task ? `<div class="row">Task <b>${esc(p.task)}</b>${p.taskStatus ? ` · TASKS.md says: <i>${esc(p.taskStatus)}</i>` : ""}</div>` : "";
  const pr = p.pr ? `<div class="row">Pull request: <a href="${esc(p.pr)}" target="_blank">${esc(p.pr)}</a></div>` : "";
  const upd = p.updated ? `<div class="row">Updated ${esc(p.updated)}</div>` : "";
  const hay = [p.id, p.title, p.detail, p.task, ...(p.files || []), ...(p.tests || [])].join(" ").toLowerCase();
  return `<li data-status="${p.status}" data-hay="${esc(hay)}"><div class="pt" onclick="this.parentElement.classList.toggle('open')">
      ${dot(p.status)}<div><div class="ttl">${esc(p.title)}</div>${p.check && !p.check.ok && p.status === "done" ? '<div class="mini ko">claimed done, check fails</div>' : ""}</div>
      <span class="mini">${esc(p.task || "")}</span></div>
    <div class="detail">${p.detail ? `<div class="row">${esc(p.detail)}</div>` : ""}${task}${files}${tests}${chk}${pr}${upd}</div></li>`;
}
function go(id) { const el = document.getElementById("comp-" + id); el.scrollIntoView({behavior: "smooth", block: "center"}); el.animate([{boxShadow: "0 0 0 4px #60a5fa"}, {boxShadow: "0 0 0 0 transparent"}], 1400); }

// filters
const active = new Set(ORDER);
document.getElementById("filters").innerHTML = ORDER.map(k => `<button class="on" data-k="${k}" style="color:${S[k].c}">${S[k].icon} ${S[k].label}</button>`).join(" ");
document.getElementById("legend").innerHTML = ORDER.map(k => `<span>${dot(k)} ${S[k].label}</span>`).join("");
document.querySelectorAll("#filters button").forEach(b => b.onclick = () => { b.classList.toggle("on"); active[b.classList.contains("on") ? "add" : "delete"](b.dataset.k); apply(); });
document.getElementById("search").oninput = apply;
let onlyGaps = false;
document.getElementById("gaps").onclick = e => { onlyGaps = !onlyGaps; e.target.classList.toggle("on", onlyGaps); apply(); };
let expanded = false;
document.getElementById("expand").onclick = e => { expanded = !expanded; e.target.textContent = expanded ? "Collapse all" : "Expand all"; document.querySelectorAll("ul.points li").forEach(li => li.classList.toggle("open", expanded)); };
function apply() {
  const q = document.getElementById("search").value.trim().toLowerCase();
  document.querySelectorAll("ul.points li").forEach(li => {
    const st = li.dataset.status;
    const show = active.has(st) && (!onlyGaps || st !== "done") && (!q || li.dataset.hay.includes(q));
    li.classList.toggle("hidden", !show);
  });
  document.querySelectorAll(".card").forEach(c => c.classList.toggle("hidden", !c.querySelector("ul.points li:not(.hidden)")));
  document.querySelectorAll(".area").forEach(a => a.classList.toggle("hidden", !a.querySelector(".card:not(.hidden)")));
}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
