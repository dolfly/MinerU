#!/usr/bin/env python3
"""DO-907：MinerU 分档路由与页级证据锚封装。

把 MinerU 的「四档 + locator」能力收敛成两处落地的最小胶水层：

1. 分档路由（``classify_tier`` / ``route`` 子命令）
   - Office / OpenDocument / iWork / HTML / CSV / EPUB / OFD / RTF / LaTeX 源文件
     → ``flash``（原生格式唯一档位）。
   - PDF / 图片：论文 / 公式 → ``standard``；含表中文批量 → ``basic``；默认 → ``standard``。
   - 任何 PDF / 图片都不路由到 ``flash``（``--force-tier flash`` 仅作预览，
     路由层不主动选择）。

2. 论文 standard 接入（``parse`` 子命令）
   论文 / 公式走 ``standard``，输出 Markdown 且公式保留 LaTeX（``$...$`` / ``$$...$$``）。

3. 页级证据锚（``anchor`` / ``anchors`` 子命令）
   把 MinerU 的块级 locator 收敛成「页号 + 页级 locator」的可引用锚点，
   产出可回跳的 ``mineru read "<locator>" --json`` 命令；块级不承诺。

纯逻辑函数（``classify_tier`` / ``parse_locator`` / ``build_locator`` /
``anchor_citation`` / ``content_range_anchors``）不依赖 mineru 包，可独立单测；
实际解析经 subprocess 调用 ``mineru-kit`` / ``mineru``，属于薄封装，可在测试中注入替身。

用法示例::

    python scripts/docparse.py route paper.pdf --hint paper
    python scripts/docparse.py parse paper.pdf -o out.md --hint paper
    python scripts/docparse.py anchor "doc:9ea6208/tier:flash/page:5/block:15"
    python scripts/docparse.py anchors parse_result.json --doc-title "Attention Is All You Need"
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

# ── 档位与扩展名口径（与 mineru/filetypes.py 保持一致，脚本独立运行不 import mineru） ──

TIERS: tuple[str, ...] = ("flash", "basic", "standard", "advanced")

PDF_EXTENSIONS: frozenset[str] = frozenset({"pdf"})
IMAGE_EXTENSIONS: frozenset[str] = frozenset({"png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff", "jp2"})

# 原生/Office 格式：MinerU 只用 flash 档解析整篇。
FLASH_ONLY_EXTENSIONS: frozenset[str] = frozenset(
    {
        # Office（含 WPS 与 OpenDocument）
        "doc",
        "docx",
        "ppt",
        "pptx",
        "xls",
        "xlsx",
        "rtf",
        "wps",
        "et",
        "dps",
        "odt",
        "ods",
        "odp",
        # iWork 单文件
        "pages",
        "numbers",
        "key",
        # 网页 / 电子书 / 文本表格
        "html",
        "htm",
        "shtml",
        "mhtml",
        "mht",
        "csv",
        "tsv",
        "epub",
        "ofd",
        # LaTeX 源文件
        "tex",
        "latex",
    }
)

# 显式 hint → 档位映射。hint 由调用方给出（如调研卡标注「论文/公式」或「含表中文」）。
STANDARD_HINTS: frozenset[str] = frozenset({"paper", "formula"})
BASIC_HINTS: frozenset[str] = frozenset({"table", "chinese-table"})
BATCH_CHINESE_HINT: str = "chinese"


@dataclass(frozen=True)
class TierDecision:
    """路由结论：选了哪档 + 为什么。"""

    tier: str
    reason: str
    forced: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"tier": self.tier, "reason": self.reason, "forced": self.forced}


def normalize_extension(path_or_ext: str | Path) -> str:
    """优先取路径后缀，无后缀时按裸扩展名归一化（小写、去掉前导点）。"""
    text = str(path_or_ext)
    suffix = Path(text).suffix
    if suffix:
        return suffix.lower().lstrip(".")
    return text.lower().lstrip(".")


def _is_native_extension(ext: str) -> bool:
    return ext in FLASH_ONLY_EXTENSIONS


def _is_pdf_or_image(ext: str) -> bool:
    return ext in PDF_EXTENSIONS or ext in IMAGE_EXTENSIONS


def classify_tier(
    path: str | Path,
    *,
    hint: str | None = None,
    batch: bool = False,
    force: str | None = None,
) -> TierDecision:
    """按 DO-907 分档口径决定解析档位。

    - 原生格式 → ``flash``（唯一档位，忽略其它显式档位请求）。
    - PDF / 图片：``hint`` ∈ {paper, formula} → ``standard``；
      ``hint`` ∈ {table, chinese-table}，或批量且 ``hint`` = chinese → ``basic``；
      默认 → ``standard``。
    - 任何 PDF / 图片都不主动选 ``flash``；``force="flash"`` 只用于显式预览。
    """
    ext = normalize_extension(path)
    normalized_hint = hint.strip().lower() if hint else None
    normalized_force = force.strip().lower() if force else None

    if _is_native_extension(ext):
        if normalized_force not in (None, "flash"):
            return TierDecision(
                "flash",
                f"原生格式 '{ext}' 仅支持 flash 档（忽略 --force-tier {normalized_force}）",
                forced=False,
            )
        return TierDecision("flash", f"Office/原生格式 '{ext}' 固定使用 flash")

    if _is_pdf_or_image(ext):
        if normalized_force is not None:
            if normalized_force == "flash":
                return TierDecision("flash", "显式 --force-tier flash（预览用；分档口径默认不主动选 flash）", forced=True)
            return TierDecision(normalized_force, f"显式 --force-tier {normalized_force}", forced=True)
        if normalized_hint in STANDARD_HINTS:
            return TierDecision("standard", f"论文/公式（hint={normalized_hint}）→ standard")
        if normalized_hint in BASIC_HINTS or (batch and normalized_hint == BATCH_CHINESE_HINT):
            return TierDecision("basic", f"含表中文批量（hint={normalized_hint}, batch={batch}）→ basic")
        return TierDecision("standard", f"PDF/图片默认 → standard（后缀 '{ext}'）")

    return TierDecision(
        "standard",
        f"未知后缀 '{ext}'：无法按口径路由，保守退回 standard（不会误用 flash）",
    )


# ── locator 解析与页级证据锚 ──


@dataclass(frozen=True)
class Locator:
    """MinerU Doclib locator 的结构化表示。

    locator 形态：``doc:<id>/tier:<tier>/page:<page>/block:<block>``，
    其中 ``tier`` / ``page`` / ``block`` 可省略；``page`` 支持 ``rN`` / 范围 / 逗号 / ``all``。
    """

    doc_id: str
    tier: str | None = None
    page: str | None = None
    block: int | None = None


def parse_locator(locator: str) -> Locator:
    """解析 Doclib locator 字符串；``doc:`` 段必填，其余段可选。"""
    parts = [part for part in str(locator).strip().split("/") if part]
    if not parts:
        raise ValueError("空 locator")

    doc_id: str | None = None
    tier: str | None = None
    page: str | None = None
    block: int | None = None

    for part in parts:
        key, sep, value = part.partition(":")
        if not sep or not value:
            raise ValueError(f"无效 locator 段：{part!r}")
        value = value.strip()
        if key == "doc":
            doc_id = value
        elif key == "tier":
            tier = value
        elif key == "page":
            page = value
        elif key == "block":
            try:
                block = int(value)
            except ValueError as exc:
                raise ValueError(f"无效 block 编号：{value!r}") from exc
        else:
            raise ValueError(f"未知 locator 键：{key!r}")

    if not doc_id:
        raise ValueError("locator 缺少 'doc:' 段")
    if tier is not None and tier not in TIERS:
        raise ValueError(f"未知档位：{tier!r}")
    return Locator(doc_id=doc_id, tier=tier, page=page, block=block)


def build_locator(
    *,
    doc_id: str,
    tier: str | None = None,
    page: str | int | None = None,
    block: int | None = None,
) -> str:
    """按 ``doc/tier/page/block`` 顺序拼回 locator 字符串。"""
    segments = [f"doc:{doc_id}"]
    if tier:
        segments.append(f"tier:{tier}")
    if page is not None:
        segments.append(f"page:{page}")
    if block is not None:
        segments.append(f"block:{block}")
    return "/".join(segments)


def to_page_locator(locator: str | Locator) -> str:
    """丢弃块级信息，得到页级 locator（块级不承诺）。"""
    loc = locator if isinstance(locator, Locator) else parse_locator(locator)
    return build_locator(doc_id=loc.doc_id, tier=loc.tier, page=loc.page)


def page_label(page: str | None, doc_title: str | None = None) -> str:
    """生成可读的页级引用标签。"""
    base = f"《{doc_title}》" if doc_title else "文档"
    if page is None:
        return base
    return f"{base} 第 {page} 页"


@dataclass(frozen=True)
class Anchor:
    """页级证据锚：可引用锚点 + 回跳命令 + Markdown 引用。"""

    locator: str
    page: str | None
    read_command: str
    citation: str
    doc_id: str
    tier: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "locator": self.locator,
            "page": self.page,
            "read_command": self.read_command,
            "citation": self.citation,
            "doc_id": self.doc_id,
            "tier": self.tier,
        }


def anchor_citation(locator: str | Locator, *, doc_title: str | None = None) -> Anchor:
    """把一个（块级或页级）locator 收敛成页级证据锚。

    产出：页级 locator、页号、``mineru read "<locator>" --json`` 回跳命令、
    Markdown 引用 ``[《标题》第 N 页](<locator>)``。
    """
    loc = locator if isinstance(locator, Locator) else parse_locator(locator)
    page_locator = build_locator(doc_id=loc.doc_id, tier=loc.tier, page=loc.page)
    citation = f"[{page_label(loc.page, doc_title)}]({page_locator})"
    read_command = f'mineru read "{page_locator}" --json'
    return Anchor(
        locator=page_locator,
        page=loc.page,
        read_command=read_command,
        citation=citation,
        doc_id=loc.doc_id,
        tier=loc.tier,
    )


def content_range_anchors(
    content_ranges: Iterable[dict[str, Any]],
    *,
    doc_title: str | None = None,
) -> list[Anchor]:
    """从 Doclib ``mineru parse --json`` 的 ``content.content_ranges`` 提取页级锚。

    每条 ``{page_range, start, end}`` 用 ``start`` locator（页级）作为该页的引用锚，
    避免引入块级承诺；``start`` 缺失时回退到 ``end``。
    """
    anchors: list[Anchor] = []
    for item in content_ranges:
        start = item.get("start") if isinstance(item, dict) else None
        end = item.get("end") if isinstance(item, dict) else None
        source = start or end
        if not source:
            continue
        anchors.append(anchor_citation(source, doc_title=doc_title))
    return anchors


# ── 薄封装：实际解析 ──


def build_parse_command(
    path: str | Path,
    output: str | Path,
    *,
    tier: str,
    format: str = "markdown",
    pages: str | None = None,
    ocr_mode: str = "auto",
) -> list[str]:
    """构造 ``mineru-kit parse`` 命令行（不执行），便于测试与 dry-run。"""
    cmd = ["mineru-kit", "parse", str(path), "-o", str(output), "-f", format, "--tier", tier]
    if pages:
        cmd += ["-p", pages]
    cmd += ["--ocr-mode", ocr_mode]
    return cmd


def run_parse_command(cmd: list[str]) -> int:
    """执行解析命令并透传退出码（不抛异常，由调用方判断）。"""
    return subprocess.run(cmd, check=False).returncode


# ── CLI ──


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _route_command(args: argparse.Namespace) -> int:
    decision = classify_tier(
        args.path,
        hint=args.hint,
        batch=args.batch,
        force=args.force_tier,
    )
    if args.json:
        _print_json(decision.to_dict())
    else:
        print(decision.tier)
    return 0


def _batch_output_path(output: Path, stem: str, format: str) -> Path:
    """批量时按输出格式给出目标文件（markdown/middle_json/zip）。"""
    suffix = {"markdown": ".md", "middle_json": ".json", "zip": ".zip"}[format]
    return output / f"{stem}{suffix}"


def _parse_command(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.inputs]
    is_batch = args.batch or len(paths) > 1
    results: list[dict[str, Any]] = []
    for path in paths:
        decision = classify_tier(path, hint=args.hint, batch=is_batch, force=args.force_tier)
        output = Path(args.output)
        if is_batch and not args.output_is_file:
            output = _batch_output_path(output, path.stem, args.format)
        cmd = build_parse_command(
            path,
            output,
            tier=decision.tier,
            format=args.format,
            pages=args.pages,
            ocr_mode=args.ocr_mode,
        )
        entry: dict[str, Any] = {"path": str(path), "tier": decision.tier, "reason": decision.reason, "command": cmd}
        if args.dry_run:
            entry["dry_run"] = True
        else:
            code = run_parse_command(cmd)
            entry["exit_code"] = code
            if code != 0:
                if args.json:
                    _print_json(entry)
                else:
                    print(f"FAILED ({code}): {' '.join(cmd)}", file=sys.stderr)
                return code
        results.append(entry)
    if args.json:
        _print_json({"results": results} if len(results) > 1 else results[0])
    else:
        for entry in results:
            print(f"{entry['path']}: tier={entry['tier']} ({entry['reason']})")
    return 0


def _anchor_command(args: argparse.Namespace) -> int:
    anchor = anchor_citation(args.locator, doc_title=args.doc_title)
    if args.json:
        _print_json(anchor.to_dict())
    else:
        print(anchor.locator)
        print(f"citation: {anchor.citation}")
        print(f"back:     {anchor.read_command}")
    return 0


def _anchors_command(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    content = payload.get("content", payload)
    content_ranges = content.get("content_ranges", []) if isinstance(content, dict) else []
    anchors = content_range_anchors(content_ranges, doc_title=args.doc_title)
    if args.json:
        _print_json({"anchors": [a.to_dict() for a in anchors]})
    else:
        for anchor in anchors:
            print(f"{anchor.citation}\t{anchor.read_command}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="MinerU 分档路由与页级证据锚封装（DO-907）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    route = sub.add_parser("route", help="按分档口径决定解析档位")
    route.add_argument("path")
    route.add_argument("--hint", choices=sorted(STANDARD_HINTS | BASIC_HINTS | {BATCH_CHINESE_HINT}), default=None)
    route.add_argument("--batch", action="store_true", help="批量场景（含表中文批量 → basic）")
    route.add_argument("--force-tier", choices=TIERS, default=None)
    route.add_argument("--json", action="store_true")
    route.set_defaults(func=_route_command)

    parse = sub.add_parser("parse", help="按路由档位解析为 Markdown（standard 保留 LaTeX 公式）")
    parse.add_argument("inputs", nargs="+")
    parse.add_argument("-o", "--output", required=True)
    parse.add_argument("--hint", choices=sorted(STANDARD_HINTS | BASIC_HINTS | {BATCH_CHINESE_HINT}), default=None)
    parse.add_argument("--batch", action="store_true")
    parse.add_argument("--force-tier", choices=TIERS, default=None)
    parse.add_argument("-f", "--format", choices=("markdown", "middle_json", "zip"), default="markdown")
    parse.add_argument("-p", "--pages", default=None)
    parse.add_argument("--ocr-mode", choices=("auto", "txt", "ocr"), default="auto")
    parse.add_argument("--output-is-file", action="store_true", help="批量时把 -o 当单文件而非目录")
    parse.add_argument("--dry-run", action="store_true", help="只打印命令，不执行")
    parse.add_argument("--json", action="store_true")
    parse.set_defaults(func=_parse_command)

    anchor = sub.add_parser("anchor", help="把 locator 收敛成页级证据锚 + 回跳命令")
    anchor.add_argument("locator")
    anchor.add_argument("--doc-title", default=None)
    anchor.add_argument("--json", action="store_true")
    anchor.set_defaults(func=_anchor_command)

    anchors = sub.add_parser("anchors", help="从 Doclib parse JSON 提取按页引锚")
    anchors.add_argument("json_file")
    anchors.add_argument("--doc-title", default=None)
    anchors.add_argument("--json", action="store_true")
    anchors.set_defaults(func=_anchors_command)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
