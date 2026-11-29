"""Print compact, read-only source and audit context for one new-hero batch.

No game module is imported and no behavior test or AI match is run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from check_new_hero_candidates import ROOT, assigned_literal
from excel_source_freshness import source_differences


XML_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
PENDING_WORKBOOKS = (
    "新武将待答问题表.xlsx",
    "新武将全部待答问题_请在此回答.xlsx",
    "新武将全部待答问题_更新版_20261123.xlsx",
    "新武将全部待答问题_完整版_20261123.xlsx",
    "新武将未答问题_请在此回答.xlsx",
)


def latest_answer_rows(codes: set[str]) -> dict[str, list[tuple[str, str, str, str]]]:
    """Show the newest user-filled answer next to its exact question text."""
    result: dict[str, list[tuple[str, str, str, str]]] = {code: [] for code in codes}
    paths = [path for path in (ROOT / "outputs").glob(
        "*/新武将全部待答问题_请在此回答_*.xlsx") if not path.name.startswith("~$")]
    if not paths:
        return result
    book = load_workbook(max(paths, key=lambda path: path.stat().st_mtime),
                         read_only=True, data_only=True)
    try:
        for sheet in book.worksheets:
            for row in sheet.iter_rows(values_only=True):
                identifier = str(row[0] or "").strip()
                if not re.fullmatch(r"R\d{3}-\d+", identifier):
                    continue
                code = f"excel_r{identifier[1:4]}"
                if code in codes:
                    result[code].append((identifier, str(row[2] or ""),
                                         str(row[3] or ""), str(row[5] or "")))
    finally:
        book.close()
    return result


def legacy_question_status(codes: set[str]) -> dict[str, list[tuple[str, str, str, str, str]]]:
    """Match the public roster gate, including older answer sheets outside the main archive."""
    asked: dict[str, tuple[str, str, str, str]] = {}
    answered: set[str] = set()
    current_pending: dict[str, tuple[str, str, str, str]] = {}
    for filename in PENDING_WORKBOOKS:
        path = ROOT / "docs" / filename
        if not path.exists():
            continue
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in book.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    label = str(row[0] or "").strip()
                    number = re.search(r"-(\d+)$", label)
                    if not number:
                        continue
                    for match in re.findall(r"R\d{3}", label):
                        code = f"excel_r{match[1:]}"
                        if code not in codes:
                            continue
                        identifier = f"{match}-{number.group(1)}"
                        detail = (
                            str(row[2] or "") if len(row) > 2 else "",
                            str(row[3] or "") if len(row) > 3 else "",
                            str(row[4] or "") if len(row) > 4 else "",
                            filename,
                        )
                        asked[identifier] = detail
                        if len(row) > 5 and str(row[5] or "").strip():
                            answered.add(identifier)
                        elif (filename == "新武将全部待答问题_完整版_20261123.xlsx"
                              and sheet.title == "待你回答"):
                            # The current main sheet is the authoritative list
                            # of new questions. An old answer can share its ID
                            # while referring to a different design decision.
                            current_pending[identifier] = detail
        finally:
            book.close()
    # The user answers newer questions in the generated workbook. An answer
    # there supersedes a same-ID blank in the archived 2026-11-23 sheet.
    latest_books = [path for path in (ROOT / "outputs").glob(
        "*/新武将全部待答问题_请在此回答_*.xlsx") if not path.name.startswith("~$")]
    if latest_books:
        path = max(latest_books, key=lambda item: item.stat().st_mtime)
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in book.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    identifier = str(row[0] or "").strip()
                    if not re.fullmatch(r"R\d{3}-\d+", identifier):
                        continue
                    code = f"excel_r{identifier[1:4]}"
                    if code not in codes:
                        continue
                    asked[identifier] = (
                        str(row[2] or ""), str(row[3] or ""), str(row[4] or ""),
                        str(path.relative_to(ROOT)),
                    )
                    if len(row) > 5 and str(row[5] or "").strip():
                        answered.add(identifier)
                        current_pending.pop(identifier, None)
                    else:
                        current_pending[identifier] = asked[identifier]
        finally:
            book.close()
    result: dict[str, list[tuple[str, str, str, str, str]]] = {code: [] for code in codes}
    for identifier in sorted((asked.keys() - answered) | current_pending.keys()):
        result[f"excel_r{identifier[1:4]}"].append(
            (identifier, *(current_pending.get(identifier) or asked[identifier])))
    return result


def saved_answers(codes: set[str]) -> dict[str, list[tuple[str, str, str, str]]]:
    """Read the relevant question, options, and saved answer without dumping the workbook."""
    wanted = {prefix: code for code in codes
              for prefix in (f"R{int(code.rsplit('r', 1)[1])}-",
                             f"R{int(code.rsplit('r', 1)[1]):03d}-")}
    answers: dict[str, list[tuple[str, str, str, str]]] = {code: [] for code in codes}
    workbook = ROOT / "docs/武将实现问题清单.xlsx"
    if not workbook.exists():
        return answers
    with zipfile.ZipFile(workbook) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.text or "" for node in entry.findall(".//x:t", XML_NS))
                      for entry in root.findall("x:si", XML_NS)]
        for name in archive.namelist():
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
                continue
            for row in ET.fromstring(archive.read(name)).findall(".//x:sheetData/x:row", XML_NS):
                cells: dict[str, str] = {}
                for cell in row.findall("x:c", XML_NS):
                    ref = cell.get("r", "")
                    column = re.match(r"[A-Z]+", ref)
                    if column is None or column.group() not in {"C", "D", "E", "F"}:
                        continue
                    value = cell.find("x:v", XML_NS)
                    inline = cell.find("x:is", XML_NS)
                    if value is not None:
                        text = shared[int(value.text)] if cell.get("t") == "s" else value.text or ""
                    else:
                        text = "".join(node.text or "" for node in inline.findall(".//x:t", XML_NS)) if inline is not None else ""
                    cells[column.group()] = text.strip()
                identifier = cells.get("C", "")
                for prefix, code in wanted.items():
                    if identifier.startswith(prefix):
                        answers[code].append((identifier, cells.get("D", ""), cells.get("E", ""), cells.get("F", "")))
                        break
    return answers


def report_excerpt(path: Path) -> None:
    if not path.is_dir():
        print(f"Report not found: {path}")
        return
    log = path / "regression_tests.log"
    fatal = path / "fatal_error.log"
    if log.exists():
        content = log.read_text(encoding="utf-8", errors="replace")
        result = re.search(r"Ran \d+ tests?[^\n]*\n\n(?:OK|FAILED[^\n]*)", content)
        print(f"Regression: {result.group().replace(chr(10), ' ') if result else 'see log'}")
        for line in content.splitlines():
            if line.startswith(("FAIL:", "ERROR:")):
                print(f"  {line}")
        if "FAILED" in content:
            lines = content.splitlines()
            for index, line in enumerate(lines):
                if line.startswith(("AssertionError:", "ImportError:", "NameError:", "TypeError:", "AttributeError:")):
                    print(f"  {lines[index - 1].strip() if index else ''} {line.strip()}")
    if fatal.exists():
        print("Fatal error tail:")
        for line in fatal.read_text(encoding="utf-8", errors="replace").splitlines()[-24:]:
            print(f"  {line}")
    summary = path / "summary.json"
    if summary.exists():
        data = json.loads(summary.read_text(encoding="utf-8"))
        for key in ("target_count", "match_count", "high_signal_count", "findings_count"):
            if key in data:
                print(f"{key}: {data[key]}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codes", nargs="+", help="Exact source codes such as excel_r354")
    parser.add_argument("--report", type=Path, help="Existing user-run report directory to summarize")
    parser.add_argument("--require-answered", action="store_true",
                        help="Exit nonzero if any older workbook has a material unanswered question")
    parser.add_argument("--require-live-match", action="store_true",
                        help="Exit nonzero if any generated source row differs from the live XLSX")
    args = parser.parse_args()
    specs = assigned_literal(ROOT / "src/wujiang/tactical/heroes/excel_roster_data.py", "EXCEL_HERO_SPECS")
    public = assigned_literal(ROOT / "src/wujiang/tactical/heroes/excel_roster.py", "IMPLEMENTED_EXCEL_HERO_CODES")
    by_code = {entry["code"]: entry for entry in specs}
    live_book = load_workbook(ROOT / "data/武将yoo.xlsx", read_only=True, data_only=True)
    try:
        live_rows = {code: tuple(live_book.active.cell(int(by_code[code]["source_row"]), column).value
                                 for column in range(1, 13))
                     for code in args.codes if code in by_code}
    finally:
        live_book.close()
    archive = json.loads((ROOT / "docs/武将设计思想.json").read_text(encoding="utf-8-sig"))
    designs = {entry["code"]: entry for entry in archive["heroes"]}
    answers = saved_answers(set(args.codes))
    newest_answers = latest_answer_rows(set(args.codes))
    older_pending = legacy_question_status(set(args.codes))
    for code, design in designs.items():
        items = design.get("questionnaire_items")
        if code in answers and isinstance(items, list):
            current_ids = {item["id"] for item in items if isinstance(item, dict) and "id" in item}
            if current_ids:
                answers[code] = [entry for entry in answers[code] if entry[0] in current_ids]
    drift_codes: list[str] = []
    for code in args.codes:
        spec = by_code.get(code)
        if spec is None:
            print(f"{code}: unknown source code")
            continue
        print(f"{code} | row {spec['source_row']} | {spec['name']} | {'PUBLIC' if code in public else 'UNIMPLEMENTED'}")
        drift = source_differences(spec, live_rows[code])
        if drift:
            drift_codes.append(code)
            print(f"  LIVE SOURCE DRIFT: {', '.join(drift)}")
            for column in drift:
                if column in {"K", "L"}:
                    print(f"    live {column}: {live_rows[code][ord(column) - ord('A')] or ''}")
        else:
            print("  live source: MATCH")
        print(f"  level {spec['level']} {spec['attribute']} {spec['race']} {spec['role']} | "
              f"攻{spec['attack']} 守{spec['defense']} 速{spec['speed']} 范{spec['range']} 魔{spec['mana']}")
        print(f"  skills: {spec['raw_skill_text']}")
        print(f"  traits: {spec['raw_trait_text']}")
        print(f"  saved questions: {len(answers[code])}")
        for identifier, question, options, answer in answers[code]:
            print(f"    {identifier}: {question} | {options} | answer={answer or '(none)'}")
        print(f"  latest answer rows: {len(newest_answers[code])}")
        for identifier, source, question, answer in newest_answers[code]:
            print(f"    {identifier}: {question} | source={source} | answer={answer or '(none)'}")
        print(f"  older unanswered questions: {len(older_pending[code])}")
        for identifier, source, question, options, filename in older_pending[code]:
            print(f"    {identifier} in {filename}: source={source} | question={question} | options={options}")
        print(f"  design: {designs[code].get('review_status', 'present') if code in designs else 'missing'}")
    print(f"Public Excel: {len(public)}/{len(by_code)}; remaining: {len(by_code) - len(public)}")
    if args.report:
        report_excerpt(args.report if args.report.is_absolute() else ROOT / args.report)
    if args.require_answered and any(older_pending.values()):
        raise SystemExit(2)
    if args.require_live_match and drift_codes:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
