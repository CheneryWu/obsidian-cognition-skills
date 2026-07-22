from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

try:
    import yaml
except ImportError as exc:
    print(f"Vault 审计无法运行：PyYAML 导入失败（{exc}）。", file=sys.stderr)
    raise SystemExit(2)


ALLOWED_TYPES = {"overview", "cognition", "source"}
ALLOWED_COGNITION_STATUSES = {"current", "candidate", "superseded", "rejected"}
ALLOWED_MASTERY_STATUSES = {"未测", "需复习", "理解中", "可调用", "稳定掌握"}
ALLOWED_MASTERY_SCORES = {"-", "0", "1", "2"}
FRAMEWORK_DIRECTORY = "00-领域入口/认知框架"
MASTERY_PATH = "00-领域入口/认知掌握度.md"
FORBIDDEN_MARKDOWN_DIRECTORY_NAMES = {
    "backup",
    "backups",
    "snapshot",
    "snapshots",
    "备份",
    "快照",
}
MASTERY_SUMMARY_HEADERS = ("框架", "认知", "总数", "未测", "需复习", "理解中", "可调用", "稳定掌握")
MASTERY_RECORD_HEADERS = (
    "框架",
    "认知",
    "核心结论",
    "复述",
    "辨析",
    "应用",
    "综合状态",
    "尝试次数",
    "最近验证",
    "下次复习",
)
MASTERY_RUNTIME_FIELDS = (
    "模式",
    "已完成轮次",
    "当前轮次",
    "当前轮次目标",
    "当前轮次已完成",
    "待继续概念",
    "最近练习",
    "建议下次练习",
    "外部提醒",
)
MAX_COGNITION_STEM_LENGTH = 12
LEGACY_COGNITION_PROPERTIES = {
    "practice_state",
    "action_state",
    "importance",
    "last_reviewed",
    "last_practiced",
    "next_review",
    "current_method",
}
GOVERNED_DIRECTORIES = (
    "00-领域入口",
    "10-当前认知",
    "20-资料来源",
    "30-待验证",
    "99-归档/已处理来源",
    "99-归档/历史认知",
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
H1_RE = re.compile(r"(?m)^#\s+\S")
H2_RE = re.compile(r"(?m)^##\s+(.+?)\s*$")
H3_RE = re.compile(r"(?m)^###\s+(.+?)\s*$")
TABLE_SEPARATOR_RE = re.compile(r"^\|?(?:\s*:?-{3,}:?\s*\|)+\s*$")


@dataclass
class Note:
    path: Path
    relative: str
    stem: str
    properties: dict
    body: str
    text: str


@dataclass
class Issue:
    code: str
    path: str
    message: str


def relative_path(path: Path, vault: Path) -> str:
    return path.relative_to(vault).as_posix()


def parse_note(path: Path, vault: Path, issues: list[Issue]) -> Note:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    properties: dict = {}
    body = text

    if not lines or lines[0].strip() != "---":
        issues.append(Issue("frontmatter.missing", relative_path(path, vault), "缺少 YAML Properties。"))
    else:
        try:
            end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
        except StopIteration:
            issues.append(Issue("frontmatter.unclosed", relative_path(path, vault), "YAML Properties 未闭合。"))
        else:
            raw = "\n".join(lines[1:end])
            body = "\n".join(lines[end + 1 :]).lstrip("\n")
            try:
                loaded = yaml.safe_load(raw) or {}
                if not isinstance(loaded, dict):
                    raise TypeError("Properties 必须是对象")
                properties = loaded
            except Exception as exc:
                issues.append(Issue("frontmatter.invalid", relative_path(path, vault), f"YAML 无法解析：{exc}"))

    return Note(
        path=path,
        relative=relative_path(path, vault),
        stem=path.stem,
        properties=properties,
        body=body,
        text=text,
    )


def is_date(value: object) -> bool:
    return isinstance(value, (dt.date, dt.datetime)) or (
        isinstance(value, str) and DATE_RE.fullmatch(value) is not None
    )


def require(note: Note, name: str, issues: list[Issue]) -> None:
    value = note.properties.get(name)
    if value is None or value == "" or value == []:
        issues.append(Issue("property.required", note.relative, f"缺少必填属性：{name}。"))


def link_stem(raw: str) -> str:
    target = raw.strip()
    if target.startswith("[[") and target.endswith(']]'):
        target = target[2:-2]
    target = target.split("|", 1)[0].split("#", 1)[0].strip()
    return Path(target).stem


def framework_stems(notes: list[Note]) -> tuple[str, ...]:
    return tuple(
        sorted(
            note.stem
            for note in notes
            if note.relative.startswith(f"{FRAMEWORK_DIRECTORY}/")
        )
    )


def check_empty_sections(note: Note, issues: list[Issue]) -> None:
    matches = list(H2_RE.finditer(note.body))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(note.body)
        content = note.body[match.end() : end].strip()
        if not content:
            issues.append(Issue("content.empty-section", note.relative, f"空栏目：{match.group(1)}。"))


def check_empty_tables(note: Note, issues: list[Issue]) -> None:
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in note.body.splitlines() + [""]:
        if line.strip().startswith("|"):
            current.append(line.strip())
        elif current:
            blocks.append(current)
            current = []

    for block in blocks:
        if len(block) >= 2 and TABLE_SEPARATOR_RE.fullmatch(block[1]) and len(block) == 2:
            issues.append(Issue("content.empty-table", note.relative, "存在只有表头、没有内容的空表格。"))


def h2_section(body: str, heading: str) -> str | None:
    matches = list(H2_RE.finditer(body))
    for index, match in enumerate(matches):
        if match.group(1) != heading:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        return body[match.end() : end].strip()
    return None


def split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return []
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def parse_section_table(
    note: Note,
    heading: str,
    expected_headers: tuple[str, ...],
    issue_prefix: str,
    issues: list[Issue],
) -> list[dict[str, str]]:
    section = h2_section(note.body, heading)
    if section is None:
        issues.append(Issue(f"{issue_prefix}.section", note.relative, f"缺少栏目：{heading}。"))
        return []

    lines = section.splitlines()
    header_index = next((index for index, line in enumerate(lines) if line.strip().startswith("|")), None)
    if header_index is None or header_index + 1 >= len(lines):
        issues.append(Issue(f"{issue_prefix}.table", note.relative, f"{heading} 缺少 Markdown 表格。"))
        return []

    headers = split_table_row(lines[header_index])
    if tuple(headers) != expected_headers:
        issues.append(
            Issue(
                f"{issue_prefix}.headers",
                note.relative,
                f"{heading} 表头应为：{'、'.join(expected_headers)}。",
            )
        )
        return []
    if not TABLE_SEPARATOR_RE.fullmatch(lines[header_index + 1].strip()):
        issues.append(Issue(f"{issue_prefix}.separator", note.relative, f"{heading} 表格分隔行无效。"))
        return []

    rows: list[dict[str, str]] = []
    for line in lines[header_index + 2 :]:
        if not line.strip().startswith("|"):
            break
        cells = split_table_row(line)
        if len(cells) != len(headers):
            issues.append(Issue(f"{issue_prefix}.row", note.relative, f"{heading} 存在列数不一致的表格行。"))
            continue
        rows.append(dict(zip(headers, cells)))
    return rows


def current_concept_headings(note: Note) -> list[str]:
    section = h2_section(note.body, "当前认知")
    if section is None:
        return []
    return [match.group(1) for match in H3_RE.finditer(section)]


def parse_nonnegative_int(value: str) -> int | None:
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def valid_mastery_date(value: str) -> bool:
    return value == "-" or DATE_RE.fullmatch(value) is not None


def check_mastery(vault: Path, notes: list[Note], issues: list[Issue]) -> None:
    mastery = next((note for note in notes if note.relative == MASTERY_PATH), None)
    if mastery is None:
        issues.append(Issue("mastery.missing", MASTERY_PATH, "认知掌握度总览不存在。"))
        return
    if mastery.properties.get("type") != "overview":
        issues.append(Issue("mastery.type", mastery.relative, "认知掌握度必须使用 type: overview。"))

    current_cognitions = {
        note.stem: note
        for note in notes
        if note.properties.get("type") == "cognition" and note.properties.get("status") == "current"
    }
    expected_concepts = {
        (stem, heading)
        for stem, note in current_cognitions.items()
        for heading in current_concept_headings(note)
    }

    framework_membership: dict[str, str] = {}
    for framework in framework_stems(notes):
        framework_note = next(
            (note for note in notes if note.relative == f"{FRAMEWORK_DIRECTORY}/{framework}.md"),
            None,
        )
        if framework_note is None:
            continue
        for match in LINK_RE.finditer(framework_note.body):
            stem = link_stem(match.group(1))
            if stem in current_cognitions:
                framework_membership[stem] = framework

    record_rows = parse_section_table(
        mastery,
        "概念掌握记录",
        MASTERY_RECORD_HEADERS,
        "mastery.records",
        issues,
    )
    records: dict[tuple[str, str], dict[str, str]] = {}
    for row in record_rows:
        cognition = link_stem(row["认知"])
        concept = row["核心结论"]
        key = (cognition, concept)
        if key in records:
            issues.append(Issue("mastery.duplicate", mastery.relative, f"掌握记录重复：{cognition}｜{concept}。"))
            continue
        records[key] = row

        if key not in expected_concepts:
            issues.append(Issue("mastery.unexpected", mastery.relative, f"非当前核心结论进入掌握表：{cognition}｜{concept}。"))
        expected_framework = framework_membership.get(cognition)
        if expected_framework is not None and row["框架"] != expected_framework:
            issues.append(
                Issue(
                    "mastery.framework",
                    mastery.relative,
                    f"框架不一致：{cognition}｜{concept} 应属于 {expected_framework}。",
                )
            )

        scores = {name: row[name] for name in ("复述", "辨析", "应用")}
        for name, value in scores.items():
            if value not in ALLOWED_MASTERY_SCORES:
                issues.append(Issue("mastery.score", mastery.relative, f"{cognition}｜{concept} 的{name}分数无效：{value}。"))
        status = row["综合状态"]
        if status not in ALLOWED_MASTERY_STATUSES:
            issues.append(Issue("mastery.status", mastery.relative, f"{cognition}｜{concept} 的状态无效：{status}。"))
        attempts = parse_nonnegative_int(row["尝试次数"])
        if attempts is None:
            issues.append(Issue("mastery.attempts", mastery.relative, f"{cognition}｜{concept} 的尝试次数无效。"))
        for name in ("最近验证", "下次复习"):
            if not valid_mastery_date(row[name]):
                issues.append(Issue("mastery.date", mastery.relative, f"{cognition}｜{concept} 的{name}日期无效：{row[name]}。"))

        if status == "未测":
            if set(scores.values()) != {"-"} or attempts != 0 or row["最近验证"] != "-" or row["下次复习"] != "-":
                issues.append(Issue("mastery.untested", mastery.relative, f"未测记录包含测试结果：{cognition}｜{concept}。"))
        else:
            if attempts in (None, 0) or row["最近验证"] == "-" or row["下次复习"] == "-":
                issues.append(Issue("mastery.tested", mastery.relative, f"已测试记录缺少次数或复习日期：{cognition}｜{concept}。"))

        numeric_scores = {name: int(value) for name, value in scores.items() if value != "-" and value.isdigit()}
        if any(value == 0 for value in numeric_scores.values()) and status != "需复习":
            issues.append(Issue("mastery.zero-status", mastery.relative, f"存在 0 分但未标记需复习：{cognition}｜{concept}。"))
        if status == "理解中" and 1 not in numeric_scores.values():
            issues.append(Issue("mastery.learning-status", mastery.relative, f"理解中记录必须至少有一个 1 分：{cognition}｜{concept}。"))
        if status == "可调用":
            if scores["复述"] != "2" or scores["辨析"] not in {"1", "2"} or scores["应用"] not in {"1", "2"}:
                issues.append(Issue("mastery.callable-status", mastery.relative, f"可调用证据不足：{cognition}｜{concept}。"))
        if status == "稳定掌握":
            if scores["复述"] != "2" or scores["辨析"] not in {"1", "2"} or scores["应用"] != "2":
                issues.append(Issue("mastery.stable-status", mastery.relative, f"稳定掌握证据不足：{cognition}｜{concept}。"))

    for cognition, concept in sorted(expected_concepts - set(records)):
        issues.append(Issue("mastery.missing-concept", mastery.relative, f"缺少当前核心结论：{cognition}｜{concept}。"))

    error_section = h2_section(mastery.body, "当前错题")
    error_keys: set[tuple[str, str]] = set()
    if error_section is None:
        issues.append(Issue("mastery.errors-section", mastery.relative, "缺少栏目：当前错题。"))
    else:
        matches = list(H3_RE.finditer(error_section))
        for index, match in enumerate(matches):
            title = match.group(1)
            parts = [part.strip() for part in title.split("｜", 1)]
            if len(parts) != 2:
                issues.append(Issue("mastery.error-title", mastery.relative, f"错题标题格式无效：{title}。"))
                continue
            key = (parts[0], parts[1])
            if key in error_keys:
                issues.append(Issue("mastery.error-duplicate", mastery.relative, f"错题记录重复：{title}。"))
                continue
            error_keys.add(key)
            if key not in records:
                issues.append(Issue("mastery.error-target", mastery.relative, f"错题找不到掌握记录：{title}。"))
            end = matches[index + 1].start() if index + 1 < len(matches) else len(error_section)
            content = error_section[match.end() : end]
            for label in ("题目", "错误模型", "正确边界", "发现日期"):
                if re.search(rf"(?m)^- {label}：\S", content) is None:
                    issues.append(Issue("mastery.error-field", mastery.relative, f"错题 {title} 缺少字段：{label}。"))
            date_match = re.search(r"(?m)^- 发现日期：(\S+)", content)
            if date_match and DATE_RE.fullmatch(date_match.group(1)) is None:
                issues.append(Issue("mastery.error-date", mastery.relative, f"错题 {title} 的发现日期无效。"))

    for key, row in records.items():
        has_zero = "0" in {row["复述"], row["辨析"], row["应用"]}
        has_error = key in error_keys
        if has_error and row["综合状态"] != "需复习":
            issues.append(Issue("mastery.error-status", mastery.relative, f"存在当前错题但未标记需复习：{key[0]}｜{key[1]}。"))
        if has_zero and not has_error:
            issues.append(Issue("mastery.zero-error", mastery.relative, f"存在 0 分但缺少当前错题：{key[0]}｜{key[1]}。"))

    summary_rows = parse_section_table(
        mastery,
        "掌握总览",
        MASTERY_SUMMARY_HEADERS,
        "mastery.summary",
        issues,
    )
    summaries: dict[str, dict[str, str]] = {}
    for row in summary_rows:
        cognition = link_stem(row["认知"])
        if cognition in summaries:
            issues.append(Issue("mastery.summary-duplicate", mastery.relative, f"掌握汇总重复：{cognition}。"))
            continue
        summaries[cognition] = row
        if cognition not in current_cognitions:
            issues.append(Issue("mastery.summary-unexpected", mastery.relative, f"非当前认知进入掌握汇总：{cognition}。"))
            continue
        expected_framework = framework_membership.get(cognition)
        if expected_framework is not None and row["框架"] != expected_framework:
            issues.append(Issue("mastery.summary-framework", mastery.relative, f"掌握汇总框架不一致：{cognition}。"))

        cognition_records = [record for key, record in records.items() if key[0] == cognition]
        expected_counts = Counter(record["综合状态"] for record in cognition_records)
        expected_values = {"总数": len(cognition_records), **{status: expected_counts[status] for status in ALLOWED_MASTERY_STATUSES}}
        for name, expected in expected_values.items():
            value = parse_nonnegative_int(row[name])
            if value != expected:
                issues.append(Issue("mastery.summary-count", mastery.relative, f"{cognition} 的{name}应为 {expected}。"))

    for cognition in sorted(set(current_cognitions) - set(summaries)):
        issues.append(Issue("mastery.summary-missing", mastery.relative, f"掌握汇总缺少当前认知：{cognition}。"))

    total_match = re.search(
        r"当前共 (\d+) 个核心结论：未测 (\d+)，需复习 (\d+)，理解中 (\d+)，可调用 (\d+)，稳定掌握 (\d+)。",
        mastery.body,
    )
    total_counts = Counter(row["综合状态"] for row in records.values())
    expected_total = (len(records),) + tuple(total_counts[status] for status in ("未测", "需复习", "理解中", "可调用", "稳定掌握"))
    if total_match is None:
        issues.append(Issue("mastery.total", mastery.relative, "掌握总览缺少总计行。"))
    elif tuple(int(value) for value in total_match.groups()) != expected_total:
        issues.append(Issue("mastery.total-count", mastery.relative, f"掌握总计应为：{expected_total}。"))

    runtime_section = h2_section(mastery.body, "练习运行状态")
    if runtime_section is None:
        issues.append(Issue("mastery.runtime-section", mastery.relative, "缺少栏目：练习运行状态。"))
        return
    runtime: dict[str, str] = {}
    for line in runtime_section.splitlines():
        match = re.match(r"^- ([^：]+)：(.*)$", line.strip())
        if match:
            runtime[match.group(1)] = match.group(2).strip()
    for field in MASTERY_RUNTIME_FIELDS:
        if not runtime.get(field):
            issues.append(Issue("mastery.runtime-field", mastery.relative, f"练习运行状态缺少字段：{field}。"))

    mode = runtime.get("模式")
    if mode not in {"试运行", "常规"}:
        issues.append(Issue("mastery.runtime-mode", mastery.relative, f"练习模式无效：{mode}。"))
    completed_rounds = parse_nonnegative_int(runtime.get("已完成轮次", ""))
    current_round = parse_nonnegative_int(runtime.get("当前轮次", ""))
    if completed_rounds is None or current_round is None:
        issues.append(Issue("mastery.runtime-round", mastery.relative, "练习轮次必须是非负整数。"))
    elif mode == "试运行" and completed_rounds >= 3:
        issues.append(Issue("mastery.runtime-mode", mastery.relative, "完成 3 轮后应切换为常规模式。"))
    elif mode == "常规" and completed_rounds < 3:
        issues.append(Issue("mastery.runtime-mode", mastery.relative, "未完成 3 轮不得切换为常规模式。"))

    progress_match = re.fullmatch(r"(\d+)/(\d+)", runtime.get("当前轮次已完成", ""))
    if progress_match is None:
        issues.append(Issue("mastery.runtime-progress", mastery.relative, "当前轮次已完成必须使用 N/M 格式。"))
    else:
        done, total = (int(value) for value in progress_match.groups())
        targets = [item.strip() for item in runtime.get("当前轮次目标", "").split("；") if item.strip() and item.strip() != "-"]
        if total != len(targets) or done > total:
            issues.append(Issue("mastery.runtime-progress", mastery.relative, "轮次完成数量与当前目标不一致。"))
        record_keys = {f"{key[0]}｜{key[1]}" for key in records}
        for target in targets:
            if target not in record_keys:
                issues.append(Issue("mastery.runtime-target", mastery.relative, f"当前轮次目标不存在：{target}。"))
        pending = runtime.get("待继续概念", "-")
        if done < total and pending not in targets[done:]:
            issues.append(Issue("mastery.runtime-pending", mastery.relative, "待继续概念与当前轮次进度不一致。"))
        if done == total and pending != "-":
            issues.append(Issue("mastery.runtime-pending", mastery.relative, "当前轮次已完成但仍存在待继续概念。"))

    for field in ("最近练习", "建议下次练习"):
        value = runtime.get(field, "")
        if DATE_RE.fullmatch(value) is None:
            issues.append(Issue("mastery.runtime-date", mastery.relative, f"{field}必须使用 YYYY-MM-DD。"))


def check_cognition_filenames(notes: list[Note], issues: list[Issue]) -> None:
    cognitions = [note for note in notes if note.properties.get("type") == "cognition"]
    stem_counts = Counter(note.stem for note in cognitions)

    for note in cognitions:
        if note.stem.startswith("认知-"):
            issues.append(Issue("cognition.legacy-prefix", note.relative, "认知文件名不再使用“认知-”类型前缀。"))
        if len(note.stem) > MAX_COGNITION_STEM_LENGTH:
            issues.append(
                Issue(
                    "cognition.filename-length",
                    note.relative,
                    f"认知图谱标签过长：{len(note.stem)} 个字符，最多允许 {MAX_COGNITION_STEM_LENGTH} 个。",
                )
            )
        if stem_counts[note.stem] > 1:
            issues.append(Issue("cognition.duplicate-filename", note.relative, f"认知文件名重复：{note.stem}。"))


def check_vault_index_hygiene(vault: Path, all_files: list[Path], issues: list[Issue]) -> None:
    markdown_files = [path for path in all_files if path.suffix.lower() == ".md"]
    paths_by_stem: dict[str, list[Path]] = {}

    for path in markdown_files:
        relative = path.relative_to(vault)
        paths_by_stem.setdefault(path.stem.casefold(), []).append(path)
        forbidden_parts = [
            part
            for part in relative.parts[:-1]
            if part.casefold() in FORBIDDEN_MARKDOWN_DIRECTORY_NAMES
        ]
        if forbidden_parts:
            issues.append(
                Issue(
                    "vault.markdown-snapshot",
                    relative.as_posix(),
                    "Markdown 回滚快照必须移到 Vault 根目录之外。",
                )
            )

    for paths in paths_by_stem.values():
        if len(paths) < 2:
            continue
        locations = "、".join(sorted(path.relative_to(vault).as_posix() for path in paths))
        issues.append(
            Issue(
                "vault.duplicate-markdown-stem",
                paths[0].stem,
                f"Markdown 文件名重复，会造成内部链接和 Graph 歧义：{locations}。",
            )
        )


def check_cognition(note: Note, all_stems: set[str], issues: list[Issue]) -> None:
    for name in ("status", "updated", "sources"):
        require(note, name, issues)

    status = note.properties.get("status")
    if status not in ALLOWED_COGNITION_STATUSES:
        issues.append(Issue("cognition.status", note.relative, f"不允许的认知状态：{status}。"))
    if note.properties.get("updated") is not None and not is_date(note.properties["updated"]):
        issues.append(Issue("date.invalid", note.relative, "updated 必须使用 YYYY-MM-DD。"))

    legacy = sorted(LEGACY_COGNITION_PROPERTIES.intersection(note.properties))
    if legacy:
        issues.append(Issue("cognition.legacy-properties", note.relative, f"存在旧模型属性：{', '.join(legacy)}。"))

    sources = note.properties.get("sources")
    if sources is not None and not isinstance(sources, list):
        issues.append(Issue("cognition.sources-type", note.relative, "sources 必须是 YAML 列表。"))
    elif isinstance(sources, list):
        for source in sources:
            if not isinstance(source, str) or not source.startswith("[[") or not source.endswith(']]'):
                issues.append(Issue("cognition.source-link", note.relative, f"无效的来源链接：{source!r}。"))
                continue
            if link_stem(source) not in all_stems:
                issues.append(Issue("link.missing", note.relative, f"来源链接不存在：{source}。"))

    if status == "current" and not note.relative.startswith("10-当前认知/"):
        issues.append(Issue("cognition.location", note.relative, "current cognition 必须位于 10-当前认知。"))
    if status == "candidate" and not note.relative.startswith("30-待验证/"):
        issues.append(Issue("cognition.location", note.relative, "candidate cognition 必须位于 30-待验证。"))
    if status in {"superseded", "rejected"} and not note.relative.startswith("99-归档/历史认知/"):
        issues.append(Issue("cognition.location", note.relative, "历史认知必须位于 99-归档/历史认知。"))

    if not H1_RE.search(note.body):
        issues.append(Issue("content.title", note.relative, "正文缺少一级标题。"))
    headings = {match.group(1) for match in H2_RE.finditer(note.body)}
    for required_heading in ("当前认知", "对我的实际意义"):
        if required_heading not in headings:
            issues.append(Issue("content.required-section", note.relative, f"缺少默认栏目：{required_heading}。"))
    check_empty_sections(note, issues)
    check_empty_tables(note, issues)


def check_source(note: Note, issues: list[Issue]) -> None:
    for name in ("title", "author", "source_system", "source_date", "imported"):
        require(note, name, issues)
    for name in ("source_date", "imported", "processed_date"):
        value = note.properties.get(name)
        if value not in (None, "") and not is_date(value):
            issues.append(Issue("date.invalid", note.relative, f"{name} 必须使用 YYYY-MM-DD。"))

    archived = note.relative.startswith("99-归档/已处理来源/")
    inbox = note.relative.startswith("20-资料来源/")
    if archived and note.properties.get("processed_date") in (None, ""):
        issues.append(Issue("source.processed-date", note.relative, "已归档来源必须填写 processed_date。"))
    if inbox and note.properties.get("processed_date") not in (None, ""):
        issues.append(Issue("source.inbox-date", note.relative, "待处理来源不得提前填写 processed_date。"))
    if "## AI处理结果" in note.body:
        issues.append(Issue("source.processing-appendix", note.relative, "来源正文不得包含 AI处理结果附录。"))


def check_internal_links(note: Note, all_stems: set[str], issues: list[Issue]) -> None:
    for match in LINK_RE.finditer(note.body):
        raw = match.group(1)
        stem = link_stem(raw)
        if stem and stem not in all_stems:
            issues.append(Issue("link.missing", note.relative, f"内部链接不存在：{raw}。"))
        if stem.startswith("方法-"):
            issues.append(Issue("link.legacy-method", note.relative, f"仍引用旧方法节点：{raw}。"))


def check_frameworks(vault: Path, notes: list[Note], issues: list[Issue]) -> None:
    framework_notes = {
        note.stem: note
        for note in notes
        if note.relative.startswith(f"{FRAMEWORK_DIRECTORY}/")
    }
    active_cognitions = {
        note.stem: note
        for note in notes
        if note.properties.get("type") == "cognition"
        and note.properties.get("status") in {"current", "candidate"}
    }

    for note in framework_notes.values():
        if note.properties.get("type") != "overview":
            issues.append(Issue("framework.type", note.relative, "认知框架目录只允许 overview 笔记。"))

    frameworks = framework_stems(notes)
    if active_cognitions and not frameworks:
        issues.append(Issue("framework.missing", FRAMEWORK_DIRECTORY, "存在当前或候选认知，但没有一级框架入口。"))

    memberships: Counter = Counter()
    for framework in frameworks:
        note = framework_notes.get(framework)
        if note is None:
            continue
        linked_cognitions = {
            link_stem(match.group(1))
            for match in LINK_RE.finditer(note.body)
            if link_stem(match.group(1)) in active_cognitions
        }
        memberships.update(linked_cognitions)

    for stem, note in active_cognitions.items():
        if memberships[stem] == 0:
            issues.append(Issue("framework.unassigned", note.relative, "当前或候选认知未归入任何一级框架。"))
        elif memberships[stem] > 1:
            issues.append(Issue("framework.multiple", note.relative, "当前或候选认知被归入多个一级框架。"))

    map_path = vault / "00-领域入口" / "认知地图.md"
    if map_path.exists():
        map_text = map_path.read_text(encoding="utf-8")
        for framework in frameworks:
            if f"[[{framework}]]" not in map_text:
                issues.append(Issue("map.framework", relative_path(map_path, vault), f"认知地图缺少框架：{framework}。"))


def check_map(vault: Path, counts: Counter, issues: list[Issue]) -> None:
    path = vault / "00-领域入口" / "认知地图.md"
    if not path.exists():
        issues.append(Issue("map.missing", "00-领域入口/认知地图.md", "认知地图不存在。"))
        return
    text = path.read_text(encoding="utf-8")
    expected = {
        "待处理来源": counts["inbox_sources"],
        "已归档来源": counts["archived_sources"],
        "当前认知": counts["current"],
        "待确认认知": counts["candidate"],
        "历史认知": counts["history"],
    }
    for label, count in expected.items():
        if not re.search(rf"^- {re.escape(label)}：{count} 篇$", text, re.MULTILINE):
            issues.append(Issue("map.count", relative_path(path, vault), f"{label}计数应为 {count}。"))
    if "[[认知掌握度]]" not in text:
        issues.append(Issue("map.mastery", relative_path(path, vault), "认知地图缺少掌握度入口。"))


def check_infrastructure(vault: Path, issues: list[Issue]) -> None:
    cognition_base = vault / "00-领域入口" / "认知总览.base"
    source_base = vault / "00-领域入口" / "来源处理总览.base"
    required_files = (
        cognition_base,
        source_base,
        vault / "90-模板" / "模板-认知.md",
        vault / MASTERY_PATH,
    )
    for path in required_files:
        if not path.exists():
            issues.append(Issue("infrastructure.missing", relative_path(path, vault), "必要基础文件不存在。"))

    if cognition_base.exists():
        text = cognition_base.read_text(encoding="utf-8")
        for marker in ('type == "cognition"', "当前认知", "待确认认知", "历史认知"):
            if marker not in text:
                issues.append(Issue("base.cognition", relative_path(cognition_base, vault), f"缺少配置：{marker}。"))
    if source_base.exists():
        text = source_base.read_text(encoding="utf-8")
        for marker in ('type == "source"', 'file.inFolder("20-资料来源")', 'file.inFolder("99-归档/已处理来源")'):
            if marker not in text:
                issues.append(Issue("base.source", relative_path(source_base, vault), f"缺少配置：{marker}。"))

    old_paths = (
        vault / "90-模板" / "模板-方法候选.md",
        vault / "00-领域入口" / "认知候选总览.base",
        vault / "99-归档" / "系统样例",
        vault / "10-认知方法",
    )
    for path in old_paths:
        if path.exists():
            issues.append(Issue("infrastructure.legacy", relative_path(path, vault), "旧方法模型基础设施仍然存在。"))

    try:
        types = json.loads((vault / ".obsidian" / "types.json").read_text(encoding="utf-8"))
        if types.get("types", {}).get("sources") != "multitext":
            issues.append(Issue("obsidian.sources-type", ".obsidian/types.json", "sources 必须配置为 multitext。"))
        app = json.loads((vault / ".obsidian" / "app.json").read_text(encoding="utf-8"))
        if app.get("newFileFolderPath") != "20-资料来源":
            issues.append(Issue("obsidian.inbox", ".obsidian/app.json", "新文件默认目录必须是 20-资料来源。"))
        graph = json.loads((vault / ".obsidian" / "graph.json").read_text(encoding="utf-8"))
        graph_search = graph.get("search", "")
        graph_paths = (FRAMEWORK_DIRECTORY, "10-当前认知", "30-待验证", "99-归档/历史认知")
        for graph_path in graph_paths:
            if f'path:"{graph_path}"' not in graph_search:
                issues.append(Issue("obsidian.graph-filter", ".obsidian/graph.json", f"认知图缺少目录：{graph_path}。"))
        if 'file:"认知地图"' not in graph_search:
            issues.append(Issue("obsidian.graph-filter", ".obsidian/graph.json", "认知图缺少根节点：认知地图。"))
        if 'file:"认知掌握度"' in graph_search:
            issues.append(Issue("obsidian.graph-mastery", ".obsidian/graph.json", "默认认知图不得显示认知掌握度总览。"))
        if graph.get("showOrphans") is not True:
            issues.append(Issue("obsidian.graph-orphans", ".obsidian/graph.json", "认知图必须显示孤立 cognition。"))
        if graph.get("showTags") is not False or graph.get("showAttachments") is not False:
            issues.append(Issue("obsidian.graph-noise", ".obsidian/graph.json", "认知图必须隐藏标签和附件。"))
    except (OSError, json.JSONDecodeError) as exc:
        issues.append(Issue("obsidian.config", ".obsidian", f"Obsidian 配置无法解析：{exc}"))


def governed_markdown(vault: Path) -> list[Path]:
    files: list[Path] = []
    for directory in GOVERNED_DIRECTORIES:
        root = vault / directory
        if root.exists():
            files.extend(root.rglob("*.md"))
    return sorted(set(files))


def main() -> int:
    parser = argparse.ArgumentParser(description="审计个人认知 Vault 的最小内容契约。")
    parser.add_argument("--vault", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    vault = args.vault.resolve()

    issues: list[Issue] = []
    all_files = [path for path in vault.rglob("*") if path.is_file() and ".obsidian" not in path.parts]
    all_stems = {path.stem for path in all_files}
    notes = [parse_note(path, vault, issues) for path in governed_markdown(vault)]
    check_vault_index_hygiene(vault, all_files, issues)
    check_cognition_filenames(notes, issues)
    check_frameworks(vault, notes, issues)

    for note in notes:
        note_type = note.properties.get("type")
        if note_type not in ALLOWED_TYPES:
            issues.append(Issue("type.invalid", note.relative, f"不允许的 type：{note_type}。"))
            continue
        if note_type == "cognition":
            check_cognition(note, all_stems, issues)
        elif note_type == "source":
            check_source(note, issues)
        elif note_type == "overview":
            require(note, "updated", issues)
        check_internal_links(note, all_stems, issues)

    check_mastery(vault, notes, issues)

    counts = Counter()
    for note in notes:
        if note.properties.get("type") == "source":
            if note.relative.startswith("20-资料来源/"):
                counts["inbox_sources"] += 1
            if note.relative.startswith("99-归档/已处理来源/"):
                counts["archived_sources"] += 1
        if note.properties.get("type") == "cognition":
            status = note.properties.get("status")
            if status in {"current", "candidate"}:
                counts[status] += 1
            if status in {"superseded", "rejected"}:
                counts["history"] += 1

    check_map(vault, counts, issues)
    check_infrastructure(vault, issues)

    if issues:
        print(f"Vault 审计失败：发现 {len(issues)} 个问题。")
        for issue in sorted(issues, key=lambda item: (item.path, item.code, item.message)):
            print(f"[{issue.code}] {issue.path}: {issue.message}")
        return 1

    print("Vault 审计通过。")
    print(
        "来源："
        f"待处理 {counts['inbox_sources']}，已归档 {counts['archived_sources']}；"
        f"认知：当前 {counts['current']}，待确认 {counts['candidate']}，历史 {counts['history']}。"
    )
    print("Properties、来源链接、目录状态、正文空壳、框架归属、掌握记录、地图计数、Base、认知图和 Obsidian 配置均符合最小认知契约。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
