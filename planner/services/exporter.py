"""
Renders a board into a presentable plain text report and writes it to ``out/``.

The report contains a header card, a progress bar, a three column kanban view,
a per-assignee workload chart, a task details table with cycle times and a
recent activity timeline. Rendering (pure function of the board view) is kept
separate from writing so it can be unit tested and reused (e.g. for previews).
"""

import textwrap
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .. import conf
from ..core.utils import parse_datetime, slugify, utc_now

WIDTH = 98
COLUMNS = (("OPEN", "TO DO"), ("IN_PROGRESS", "DOING"), ("COMPLETE", "DONE"))
STATUS_ICON = {"OPEN": "□", "IN_PROGRESS": "▣", "COMPLETE": "■"}


class BoardExporter:
    def __init__(self, out_dir: Optional[Path] = None):
        self.out_dir = Path(out_dir or conf.out_dir())

    def export(self, board: dict) -> str:
        """Write the report for ``board`` (a ``describe_board`` view) and return the file name."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        stamp = utc_now().strftime("%Y%m%d-%H%M%S")
        file_name = f"{slugify(board['name'])}_{board['id'].split('_')[-1][:6]}_{stamp}.txt"
        (self.out_dir / file_name).write_text(render_board(board), encoding="utf-8")
        return file_name


# ---------------------------------------------------------------------- rendering
def render_board(board: dict) -> str:
    sections = [
        _header(board),
        _summary(board),
        _progress(board),
        _kanban(board),
        _workload(board),
        _details(board),
        _timeline(board),
        _footer(),
    ]
    return "\n\n".join(s for s in sections if s) + "\n"


def _header(board: dict) -> str:
    inner = WIDTH - 2
    status = f"[ {board['status']} ]"
    line1 = f"  BOARD REPORT".ljust(inner - len(status) - 2) + status + "  "
    name = _truncate(board["name"], inner - 4)
    return "\n".join([
        "┏" + "━" * inner + "┓",
        "┃" + line1 + "┃",
        "┃" + f"  {name}".ljust(inner) + "┃",
        "┗" + "━" * inner + "┛",
    ])


def _summary(board: dict) -> str:
    team = board.get("team") or {}
    created = _parse(board["creation_time"])
    ended = _parse(board["end_time"]) if board.get("end_time") else None
    rows = [
        ("Team", f"{team.get('name') or '-'}   (admin: {team.get('admin') or '-'})"),
        ("Board ID", board["id"]),
        ("Created", _fmt(created)),
        ("Closed", f"{_fmt(ended)}   (ran for {_duration(created, ended)})" if ended
         else f"-   (open for {_duration(created, utc_now())})"),
    ]
    lines = [f"  {label:<12}: {value}" for label, value in rows]
    description = board.get("description") or "-"
    wrapped = textwrap.wrap(description, WIDTH - 18) or ["-"]
    lines.append(f"  {'Description':<12}: {wrapped[0]}")
    lines.extend(" " * 16 + line for line in wrapped[1:])
    return "\n".join(lines)


def _progress(board: dict) -> str:
    p = board["progress"]
    bar_width = 40
    filled = round(bar_width * p["percent"] / 100)
    bar = "▰" * filled + "▱" * (bar_width - filled)
    return "\n".join([
        f"  COMPLETION {bar}  {p['percent']:>3}%   {p['complete']} of {p['total']} tasks complete",
        f"             {STATUS_ICON['OPEN']} To do {p['open']}   "
        f"{STATUS_ICON['IN_PROGRESS']} Doing {p['in_progress']}   "
        f"{STATUS_ICON['COMPLETE']} Done {p['complete']}",
    ])


def _kanban(board: dict) -> str:
    cell = (WIDTH - 11) // 3
    columns: List[List[str]] = []
    for status, label in COLUMNS:
        tasks = [t for t in board["tasks"] if t["status"] == status]
        lines: List[str] = []
        for task in tasks:
            title = textwrap.wrap(task["title"], cell - 2) or [""]
            lines.append(f"{STATUS_ICON[status]} {title[0]}")
            lines.extend(f"  {part}" for part in title[1:])
            lines.append(_truncate(f"  @{task['user_name']}", cell))
            lines.append("")
        if not tasks:
            lines = ["  (empty)", ""]
        columns.append(lines)

    height = max(len(c) for c in columns)
    border = lambda l, m, r: "  " + l + m.join("─" * (cell + 2) for _ in COLUMNS) + r
    row = lambda cells: "  │" + "│".join(f" {c:<{cell}} " for c in cells) + "│"
    counts = {s: sum(1 for t in board["tasks"] if t["status"] == s) for s, _ in COLUMNS}

    out = ["  TASK BOARD", border("┌", "┬", "┐"), row([f"{label} ({counts[s]})" for s, label in COLUMNS]),
           border("├", "┼", "┤")]
    for i in range(height - 1):  # drop the trailing spacer line
        out.append(row([c[i] if i < len(c) else "" for c in columns]))
    out.append(border("└", "┴", "┘"))
    return "\n".join(out)


def _workload(board: dict) -> str:
    if not board["tasks"]:
        return ""
    people = {}
    for task in board["tasks"]:
        entry = people.setdefault(task["user_id"], {
            "label": f"{task['user_display_name']} (@{task['user_name']})",
            "OPEN": 0, "IN_PROGRESS": 0, "COMPLETE": 0,
        })
        entry[task["status"]] += 1
    most = max(sum(e[s] for s, _ in COLUMNS) for e in people.values())
    scale = 30 / most
    lines = ["  MEMBER WORKLOAD   (■ done  ▣ doing  □ to do)"]
    for entry in sorted(people.values(), key=lambda e: -(e["OPEN"] + e["IN_PROGRESS"] + e["COMPLETE"])):
        total = entry["OPEN"] + entry["IN_PROGRESS"] + entry["COMPLETE"]
        bar = "".join(STATUS_ICON[s] * round(entry[s] * scale) for s in ("COMPLETE", "IN_PROGRESS", "OPEN"))
        lines.append(f"  {_truncate(entry['label'], 32):<32} {bar:<31} {total} task(s), {entry['COMPLETE']} done")
    return "\n".join(lines)


def _details(board: dict) -> str:
    if not board["tasks"]:
        return "  TASK LIST\n  No tasks on this board yet."
    header = f"  {'#':>3}  {'Task':<30} {'Assignee':<18} {'Status':<12} {'Created':<13} {'Cycle time':<10}"
    lines = ["  TASK LIST", header, "  " + "─" * (len(header) - 2)]
    for index, task in enumerate(board["tasks"], start=1):
        created = _parse(task["creation_time"])
        if task["status"] == "COMPLETE":
            cycle = _duration(created, _parse(task["status_updated_time"]))
        else:
            cycle = f"{_duration(created, utc_now())}+"
        lines.append(
            f"  {index:>3}  {_truncate(task['title'], 30):<30} {_truncate(task['user_display_name'], 18):<18} "
            f"{task['status']:<12} {created.strftime('%d %b %H:%M'):<13} {cycle:<10}"
        )
        if task.get("description"):
            for part in textwrap.wrap(task["description"], WIDTH - 12):
                lines.append(f"       └ {part}")
    return "\n".join(lines)


def _timeline(board: dict, limit: int = 12) -> str:
    events = []
    for task in board["tasks"]:
        for i, event in enumerate(task.get("history", [])):
            verb = "created" if i == 0 else f"moved to {event['status'].replace('_', ' ')}"
            events.append((event["time"], i, f"{task['title']} {verb} (@{task['user_name']})"))
    if board.get("end_time"):
        events.append((board["end_time"], 10 ** 6, "Board closed"))
    if not events:
        return ""
    events.sort(key=lambda e: (e[0], e[1]), reverse=True)
    lines = [f"  ACTIVITY LOG (latest {min(limit, len(events))} of {len(events)})"]
    for time, _, text in events[:limit]:
        lines.append(f"  {_parse(time).strftime('%d %b %Y %H:%M')}  │  {_truncate(text, WIDTH - 28)}")
    return "\n".join(lines)


def _footer() -> str:
    return "━" * WIDTH + f"\n  Report generated by Project Board Planner on {_fmt(utc_now())}"


# ---------------------------------------------------------------------- formatting helpers
def _parse(value: str) -> datetime:
    return parse_datetime(value)


def _fmt(value: Optional[datetime]) -> str:
    return value.strftime("%d %b %Y, %H:%M UTC") if value else "-"


def _duration(start: datetime, end: Optional[datetime]) -> str:
    seconds = max(0, int(((end or utc_now()) - start).total_seconds()))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _truncate(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"
