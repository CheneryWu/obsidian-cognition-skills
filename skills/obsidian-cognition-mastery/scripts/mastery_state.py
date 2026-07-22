#!/usr/bin/env python3
"""Deterministic reader/writer for the cognition mastery overview."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
LOCAL_SETTINGS_PATH = SKILL_ROOT / "settings.local.json"
DEFAULT_MASTERY = "00-领域入口/认知掌握度.md"
STATUS_NAMES = ("未测", "需复习", "理解中", "可调用", "稳定掌握")
DIMENSIONS = {"recall": "复述", "distinction": "辨析", "application": "应用"}
INTERVALS = {"需复习": 1, "理解中": 3, "可调用": 7, "稳定掌握": 30}
RECORD_HEADER = "| 框架 | 认知 | 核心结论 | 复述 | 辨析 | 应用 | 综合状态 | 尝试次数 | 最近验证 | 下次复习 |"


def die(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(2)


def load_settings() -> dict:
    if not LOCAL_SETTINGS_PATH.exists():
        return {}
    try:
        settings = json.loads(LOCAL_SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        die(f"无法读取本地 Skill 配置：{exc}")
    if not isinstance(settings, dict):
        die("本地 Skill 配置必须是 JSON 对象。")
    return settings


def find_vault(raw: str | None) -> Path:
    settings = load_settings()
    candidates: list[Path] = []
    if raw:
        candidates.append(Path(raw))
    env_path = os.environ.get("OBSIDIAN_COGNITION_VAULT")
    if env_path:
        candidates.append(Path(env_path))
    cwd = Path.cwd().resolve()
    candidates.extend([cwd, *cwd.parents])
    configured = settings.get("default_vault")
    if configured:
        candidates.append(Path(configured))

    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.expanduser().resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "AGENTS.md").exists() and (candidate / settings.get("mastery_path", DEFAULT_MASTERY)).exists():
            return candidate
    die("找不到包含 AGENTS.md 和认知掌握度总览的 Vault。请使用 --vault 或 OBSIDIAN_COGNITION_VAULT。")


def mastery_path(vault: Path) -> Path:
    return vault / load_settings().get("mastery_path", DEFAULT_MASTERY)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        die(f"无法读取 {path}：{exc}")


def split_row(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return []
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def stem(cell: str) -> str:
    value = cell.strip()
    if value.startswith("[[") and value[-2:] == "]]":
        value = value[2:-2]
    return value.split("|", 1)[0].split("#", 1)[0].strip()


def record_rows(text: str) -> list[tuple[int, dict[str, str]]]:
    lines = text.splitlines()
    headers = [cell.strip() for cell in RECORD_HEADER[1:-1].split("|")]
    try:
        header_index = next(index for index, line in enumerate(lines) if line.strip() == RECORD_HEADER)
    except StopIteration:
        die("总控表缺少概念掌握记录表。")
    rows: list[tuple[int, dict[str, str]]] = []
    for index in range(header_index + 2, len(lines)):
        if not lines[index].strip().startswith("|"):
            break
        cells = split_row(lines[index])
        if len(cells) == len(headers):
            rows.append((index, dict(zip(headers, cells))))
    return rows


def row_key(row: dict[str, str]) -> tuple[str, str]:
    return stem(row["认知"]), row["核心结论"]


def find_row(rows: list[tuple[int, dict[str, str]]], cognition: str, concept: str) -> tuple[int, dict[str, str]]:
    for index, row in rows:
        if row_key(row) == (cognition, concept):
            return index, row
    die(f"找不到掌握记录：{cognition}｜{concept}")


def h2_bounds(text: str, heading: str) -> tuple[int, int] | None:
    lines = text.splitlines()
    starts = [index for index, line in enumerate(lines) if line.strip() == f"## {heading}"]
    if not starts:
        return None
    start = starts[0] + 1
    end = next((index for index in range(start, len(lines)) if lines[index].startswith("## ")), len(lines))
    return start, end


def runtime(text: str) -> dict[str, str]:
    bounds = h2_bounds(text, "练习运行状态")
    if bounds is None:
        return {}
    lines = text.splitlines()[bounds[0] : bounds[1]]
    result: dict[str, str] = {}
    for line in lines:
        match = re.match(r"^- ([^：]+)：(.*)$", line.strip())
        if match:
            result[match.group(1)] = match.group(2).strip()
    return result


def set_runtime(text: str, values: dict[str, str]) -> str:
    bounds = h2_bounds(text, "练习运行状态")
    if bounds is None:
        die("总控表缺少练习运行状态栏目。")
    lines = text.splitlines()
    current = runtime(text)
    current.update(values)
    replacement = ["## 练习运行状态", ""] + [f"- {key}：{value}" for key, value in current.items()]
    lines[bounds[0] - 1 : bounds[1]] = replacement
    return "\n".join(lines) + "\n"


def current_error_keys(text: str) -> set[tuple[str, str]]:
    bounds = h2_bounds(text, "当前错题")
    if bounds is None:
        return set()
    lines = text.splitlines()[bounds[0] : bounds[1]]
    result: set[tuple[str, str]] = set()
    for line in lines:
        match = re.match(r"^### (.+?)｜(.+?)\s*$", line.strip())
        if match:
            result.add((match.group(1), match.group(2)))
    return result


def upsert_error(text: str, cognition: str, concept: str, question: str, error_model: str, boundary: str, date: str) -> str:
    bounds = h2_bounds(text, "当前错题")
    if bounds is None:
        die("总控表缺少当前错题栏目。")
    lines = text.splitlines()
    section = lines[bounds[0] : bounds[1]]
    title = f"### {cognition}｜{concept}"
    block = [title, "", f"- 题目：{question}", f"- 错误模型：{error_model}", f"- 正确边界：{boundary}", f"- 发现日期：{date}"]
    start = next((i for i, line in enumerate(section) if line.strip() == title), None)
    if start is not None:
        end = next((i for i in range(start + 1, len(section)) if section[i].startswith("### ")), len(section))
        section[start:end] = block
    else:
        section = block + [""]
    lines[bounds[0] : bounds[1]] = section
    return "\n".join(lines) + "\n"


def remove_error(text: str, cognition: str, concept: str) -> str:
    bounds = h2_bounds(text, "当前错题")
    if bounds is None:
        return text
    lines = text.splitlines()
    section = lines[bounds[0] : bounds[1]]
    title = f"### {cognition}｜{concept}"
    start = next((i for i, line in enumerate(section) if line.strip() == title), None)
    if start is not None:
        end = next((i for i in range(start + 1, len(section)) if section[i].startswith("### ")), len(section))
        del section[start:end]
    if not any(line.startswith("### ") for line in section):
        section = ["", "当前没有错题记录。首次出现未解决误区时，使用“认知文件名｜核心结论”作为三级标题，并记录题目、错误模型、正确边界和发现日期；不保存完整聊天记录。", ""]
    lines[bounds[0] : bounds[1]] = section
    return "\n".join(lines) + "\n"


def archive_corrected_error(text: str, cognition: str, concept: str, date: str) -> str:
    bounds = h2_bounds(text, "已纠正误区")
    if bounds is None:
        die("总控表缺少已纠正误区栏目。")
    lines = text.splitlines()
    entry = f"- {date}｜{cognition}｜{concept}：通过延迟复习纠正。"
    section = lines[bounds[0] : bounds[1]]
    if not any(line.startswith("- ") for line in section):
        section = ["", entry, ""]
    else:
        section.append(entry)
    lines[bounds[0] : bounds[1]] = section
    return "\n".join(lines) + "\n"


def compute_status(scores: dict[str, str], had_error: bool, confirm_stable: bool, old_status: str, old_date: str, date: dt.date) -> str:
    values = [scores[name] for name in ("复述", "辨析", "应用")]
    if had_error or "0" in values:
        return "需复习"
    if all(value == "-" for value in values):
        return "未测"
    if scores["复述"] == "2" and scores["辨析"] in {"1", "2"} and scores["应用"] in {"1", "2"}:
        if confirm_stable:
            if old_status not in {"可调用", "稳定掌握"} or old_date == "-":
                die("标记稳定掌握前，需要已有可调用状态和延迟复习日期。")
            previous = dt.date.fromisoformat(old_date)
            if (date - previous).days < 7:
                die("稳定掌握必须与上次可调用验证至少间隔 7 天。")
            return "稳定掌握"
        return "稳定掌握" if old_status == "稳定掌握" else "可调用"
    return "理解中"


def update_summary(text: str) -> str:
    rows = record_rows(text)
    counts_by_cognition: dict[str, Counter] = {}
    for _, row in rows:
        counts_by_cognition.setdefault(stem(row["认知"]), Counter())[row["综合状态"]] += 1

    lines = text.splitlines()
    summary_header = "| 框架 | 认知 | 总数 | 未测 | 需复习 | 理解中 | 可调用 | 稳定掌握 |"
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == summary_header)
    except StopIteration:
        die("总控表缺少掌握总览表。")
    for index in range(start + 2, len(lines)):
        if not lines[index].strip().startswith("|"):
            break
        cells = split_row(lines[index])
        if len(cells) != 8:
            continue
        cognition = stem(cells[1])
        if cognition not in counts_by_cognition:
            continue
        counter = counts_by_cognition[cognition]
        values = [str(sum(counter.values()))] + [str(counter[name]) for name in STATUS_NAMES]
        cells[2:] = values
        lines[index] = "| " + " | ".join(cells) + " |"

    total = Counter(row["综合状态"] for _, row in rows)
    sentence = f"当前共 {len(rows)} 个核心结论：未测 {total['未测']}，需复习 {total['需复习']}，理解中 {total['理解中']}，可调用 {total['可调用']}，稳定掌握 {total['稳定掌握']}。"
    for index, line in enumerate(lines):
        if line.startswith("当前共 ") and "个核心结论" in line:
            lines[index] = sentence
            break

    return "\n".join(lines) + "\n"


def atomic_write(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def status_command(vault: Path) -> None:
    text = read_text(mastery_path(vault))
    rows = record_rows(text)
    today = dt.date.today()
    due = []
    untested = []
    for _, row in rows:
        key = f"{stem(row['认知'])}｜{row['核心结论']}"
        if row["综合状态"] == "未测":
            untested.append(key)
        elif row["下次复习"] != "-" and dt.date.fromisoformat(row["下次复习"]) <= today:
            due.append({"key": key, "status": row["综合状态"], "next_review": row["下次复习"]})
    total = Counter(row["综合状态"] for _, row in rows)
    print(json.dumps({"vault": str(vault), "runtime": runtime(text), "counts": dict(total), "due": due, "untested": untested}, ensure_ascii=False, indent=2))


def record_command(args: argparse.Namespace) -> None:
    vault = find_vault(args.vault)
    path = mastery_path(vault)
    text = read_text(path)
    rows = record_rows(text)
    index, row = find_row(rows, args.cognition, args.concept)
    old_status = row["综合状态"]
    old_date = row["最近验证"]
    today = dt.date.fromisoformat(args.date)
    scores = {name: row[name] for name in ("复述", "辨析", "应用")}
    if args.dimension:
        scores[DIMENSIONS[args.dimension]] = str(args.score)
    errors = current_error_keys(text)
    key = (args.cognition, args.concept)
    if args.clear_error:
        if key in errors:
            text = archive_corrected_error(text, *key, args.date)
        text = remove_error(text, *key)
        errors.discard(key)
    has_error = key in errors
    status = compute_status(scores, has_error, args.confirm_stable, old_status, old_date, today)
    if args.dimension and args.score == 0:
        if not all((args.question, args.error_model, args.correct_boundary)):
            die("0 分必须同时提供 --question、--error-model、--correct-boundary。")
        text = upsert_error(text, *key, args.question, args.error_model, args.correct_boundary, args.date)
        has_error = True
        status = "需复习"
    if args.clear_error and "0" not in scores.values():
        has_error = False
    if has_error:
        status = "需复习"
    attempts = int(row["尝试次数"])
    if args.dimension and old_date != args.date:
        attempts += 1
    row.update({"复述": scores["复述"], "辨析": scores["辨析"], "应用": scores["应用"], "综合状态": status, "尝试次数": str(attempts), "最近验证": args.date})
    row["下次复习"] = (today + dt.timedelta(days=INTERVALS[status])).isoformat() if status != "未测" else "-"
    cells = [row[name] for name in ("框架", "认知", "核心结论", "复述", "辨析", "应用", "综合状态", "尝试次数", "最近验证", "下次复习")]
    lines = text.splitlines()
    lines[index] = "| " + " | ".join(cells) + " |"
    text = "\n".join(lines) + "\n"
    text = re.sub(r"(?m)^updated: \d{4}-\d{2}-\d{2}$", f"updated: {args.date}", text, count=1)
    text = update_summary(text)
    atomic_write(path, text)
    print(json.dumps({"key": f"{args.cognition}｜{args.concept}", "status": status, "scores": scores, "next_review": row["下次复习"]}, ensure_ascii=False))


def start_session(args: argparse.Namespace) -> None:
    vault = find_vault(args.vault)
    path = mastery_path(vault)
    text = read_text(path)
    current = runtime(text)
    pending = current.get("待继续概念", "-")
    if pending not in {"", "-"}:
        die("当前轮次仍有待继续概念，请先完成或暂停当前轮次。")
    if not 1 <= len(args.target) <= 3:
        die("每轮必须指定 1 至 3 个概念。")
    available = {f"{stem(row['认知'])}｜{row['核心结论']}" for _, row in record_rows(text)}
    invalid = [target for target in args.target if target not in available]
    if invalid:
        die(f"轮次目标不存在：{'；'.join(invalid)}")
    targets = "；".join(args.target)
    round_number = int(current.get("已完成轮次", "0")) + 1
    text = set_runtime(text, {"当前轮次": str(round_number), "当前轮次目标": targets, "当前轮次已完成": f"0/{len(args.target)}", "待继续概念": args.target[0], "最近练习": args.date, "建议下次练习": args.date})
    atomic_write(path, text)
    print(json.dumps({"round": round_number, "targets": args.target, "pending": args.target[0]}, ensure_ascii=False))


def complete_concept(args: argparse.Namespace) -> None:
    vault = find_vault(args.vault)
    path = mastery_path(vault)
    text = read_text(path)
    current = runtime(text)
    targets = [item.strip() for item in current.get("当前轮次目标", "").split("；") if item.strip()]
    if not targets:
        die("当前没有活动轮次。")
    key = f"{args.cognition}｜{args.concept}"
    if key not in targets:
        die("该概念不在当前轮次目标中。")
    if key != current.get("待继续概念"):
        die("只能完成当前待继续概念，不能跳过轮次顺序。")
    completed = int(current.get("当前轮次已完成", "0/0").split("/", 1)[0]) + 1
    remaining = targets[completed:]
    total = len(targets)
    values = {"当前轮次已完成": f"{completed}/{total}", "最近练习": args.date, "建议下次练习": args.date}
    if remaining:
        values["待继续概念"] = remaining[0]
    else:
        finished_rounds = int(current.get("已完成轮次", "0")) + 1
        values.update({"已完成轮次": str(finished_rounds), "当前轮次": str(finished_rounds), "待继续概念": "-", "建议下次练习": (dt.date.fromisoformat(args.date) + dt.timedelta(days=1)).isoformat()})
        if finished_rounds >= 3:
            values["模式"] = "常规"
            values["外部提醒"] = "可启用（使用 automation_update 创建到期检查）"
    text = set_runtime(text, values)
    atomic_write(path, text)
    print(json.dumps({"completed": completed, "total": total, "remaining": remaining, "finished_rounds": values.get("已完成轮次")}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="认知掌握度总控表读写工具")
    parser.add_argument("--vault", help="Vault 路径；也可使用 OBSIDIAN_COGNITION_VAULT")
    subparsers = parser.add_subparsers(dest="command", required=True)

    sub = subparsers.add_parser("status")

    sub = subparsers.add_parser("record")
    sub.add_argument("--cognition", required=True)
    sub.add_argument("--concept", required=True)
    sub.add_argument("--dimension", choices=tuple(DIMENSIONS))
    sub.add_argument("--score", type=int, choices=(0, 1, 2))
    sub.add_argument("--date", default=dt.date.today().isoformat())
    sub.add_argument("--question", default="")
    sub.add_argument("--error-model", default="")
    sub.add_argument("--correct-boundary", default="")
    sub.add_argument("--clear-error", action="store_true")
    sub.add_argument("--confirm-stable", action="store_true")

    sub = subparsers.add_parser("start-session")
    sub.add_argument("--target", action="append", required=True)
    sub.add_argument("--date", default=dt.date.today().isoformat())

    sub = subparsers.add_parser("complete-concept")
    sub.add_argument("--cognition", required=True)
    sub.add_argument("--concept", required=True)
    sub.add_argument("--date", default=dt.date.today().isoformat())

    args = parser.parse_args()
    if args.command == "status":
        status_command(find_vault(args.vault))
    elif args.command == "record":
        if args.dimension and args.score is None:
            die("指定 dimension 时必须提供 score。")
        record_command(args)
    elif args.command == "start-session":
        start_session(args)
    elif args.command == "complete-concept":
        complete_concept(args)


if __name__ == "__main__":
    main()
