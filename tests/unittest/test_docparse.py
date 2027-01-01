"""DO-907 分档路由与页级证据锚的单元测试（纯逻辑，不依赖 mineru 包）。"""

from __future__ import annotations

import pytest

from scripts.docparse import (
    Anchor,
    Locator,
    TierDecision,
    anchor_citation,
    build_locator,
    build_parse_command,
    classify_tier,
    content_range_anchors,
    parse_locator,
    to_page_locator,
)


class TestClassifyTier:
    """分档口径：Office/原生 → flash；PDF/图片默认 → standard；论文/公式 → standard；含表中文批量 → basic。"""

    @pytest.mark.parametrize(
        "path",
        [
            "report.docx",
            "slides.pptx",
            "book.xlsx",
            "old.doc",
            "old.ppt",
            "old.xls",
            "note.rtf",
            "text.odt",
            "sheet.ods",
            "slide.odp",
            "chinese.wps",
            "sheet.et",
            "slide.dps",
            "page.pages",
            "sheet.numbers",
            "deck.key",
            "index.html",
            "index.htm",
            "index.shtml",
            "archive.mhtml",
            "archive.mht",
            "table.csv",
            "table.tsv",
            "book.epub",
            "doc.ofd",
            "paper.tex",
            "paper.latex",
        ],
    )
    def test_native_formats_use_flash(self, path: str) -> None:
        decision = classify_tier(path)
        assert decision.tier == "flash"
        assert decision.forced is False

    @pytest.mark.parametrize("path", ["paper.pdf", "scan.png", "scan.jpg", "scan.tiff", "scan.jp2", "scan.webp"])
    def test_pdf_and_image_default_to_standard(self, path: str) -> None:
        assert classify_tier(path).tier == "standard"

    @pytest.mark.parametrize("hint", ["paper", "formula", "Paper", " FORMULA "])
    def test_paper_hint_selects_standard(self, hint: str) -> None:
        assert classify_tier("paper.pdf", hint=hint).tier == "standard"

    @pytest.mark.parametrize("hint", ["table", "chinese-table"])
    def test_table_hint_selects_basic(self, hint: str) -> None:
        assert classify_tier("batch.pdf", hint=hint).tier == "basic"

    def test_chinese_hint_needs_batch_for_basic(self) -> None:
        assert classify_tier("doc.pdf", hint="chinese", batch=False).tier == "standard"
        assert classify_tier("doc.pdf", hint="chinese", batch=True).tier == "basic"

    def test_pdf_never_routes_to_flash_unless_forced(self) -> None:
        assert classify_tier("paper.pdf").tier != "flash"
        forced = classify_tier("paper.pdf", force="flash")
        assert forced.tier == "flash"
        assert forced.forced is True

    def test_force_tier_passthrough(self) -> None:
        assert classify_tier("paper.pdf", force="advanced").tier == "advanced"
        assert classify_tier("paper.pdf", force="advanced").forced is True

    def test_native_ignores_non_flash_force(self) -> None:
        decision = classify_tier("report.docx", force="standard")
        assert decision.tier == "flash"
        assert decision.forced is False

    def test_uppercase_extension_normalized(self) -> None:
        assert classify_tier("REPORT.DOCX").tier == "flash"
        assert classify_tier("PAPER.PDF").tier == "standard"

    def test_unknown_extension_conservative_standard(self) -> None:
        assert classify_tier("file.unknown").tier == "standard"

    def test_reason_is_human_readable(self) -> None:
        assert classify_tier("paper.pdf", hint="paper").reason
        assert isinstance(classify_tier("paper.pdf"), TierDecision)


class TestLocator:
    def test_parse_full_locator(self) -> None:
        loc = parse_locator("doc:9ea6208/tier:flash/page:5/block:15")
        assert loc == Locator(doc_id="9ea6208", tier="flash", page="5", block=15)

    def test_parse_page_only(self) -> None:
        loc = parse_locator("doc:9ea6208/tier:flash/page:5")
        assert loc.doc_id == "9ea6208"
        assert loc.page == "5"
        assert loc.block is None

    def test_parse_bare_doc_id(self) -> None:
        loc = parse_locator("doc:9ea6208")
        assert loc.doc_id == "9ea6208"
        assert loc.tier is None and loc.page is None and loc.block is None

    def test_parse_page_range_and_reverse(self) -> None:
        assert parse_locator("doc:9ea6208/tier:flash/page:5-7").page == "5-7"
        assert parse_locator("doc:9ea6208/tier:flash/page:r1").page == "r1"
        assert parse_locator("doc:9ea6208/tier:flash/page:all").page == "all"

    def test_parse_page_without_tier_is_lenient(self) -> None:
        # 页号可省略 tier（Doclib 自行按默认档解析）；解析层保持宽松。
        assert parse_locator("doc:9ea6208/page:5") == Locator(doc_id="9ea6208", page="5")

    @pytest.mark.parametrize(
        "locator",
        [
            "",
            "tier:flash/page:5",  # 缺 doc
            "doc:9ea6208/block:notanumber",
            "doc:9ea6208/tier:super",
            "doc:9ea6208/unknown:1",
            "doc:",
        ],
    )
    def test_invalid_locators_raise(self, locator: str) -> None:
        with pytest.raises(ValueError):
            parse_locator(locator)

    def test_build_locator_round_trip(self) -> None:
        locator = build_locator(doc_id="9ea6208", tier="flash", page=5, block=3)
        assert locator == "doc:9ea6208/tier:flash/page:5/block:3"
        assert parse_locator(locator) == Locator(doc_id="9ea6208", tier="flash", page="5", block=3)

    def test_to_page_locator_drops_block(self) -> None:
        assert to_page_locator("doc:9ea6208/tier:flash/page:5/block:15") == "doc:9ea6208/tier:flash/page:5"
        # 已经是页级则幂等
        assert to_page_locator("doc:9ea6208/tier:flash/page:5") == "doc:9ea6208/tier:flash/page:5"


class TestAnchor:
    def test_anchor_citation_page_level(self) -> None:
        anchor = anchor_citation("doc:9ea6208/tier:flash/page:5/block:15", doc_title="Attention Is All You Need")
        assert isinstance(anchor, Anchor)
        assert anchor.locator == "doc:9ea6208/tier:flash/page:5"
        assert anchor.page == "5"
        assert anchor.read_command == 'mineru read "doc:9ea6208/tier:flash/page:5" --json'
        assert anchor.citation == "[《Attention Is All You Need》 第 5 页](doc:9ea6208/tier:flash/page:5)"

    def test_anchor_without_title(self) -> None:
        anchor = anchor_citation("doc:9ea6208/tier:flash/page:5")
        assert anchor.citation == "[文档 第 5 页](doc:9ea6208/tier:flash/page:5)"

    def test_anchor_without_page(self) -> None:
        anchor = anchor_citation("doc:9ea6208/tier:flash", doc_title="文档")
        assert anchor.page is None
        assert anchor.citation == "[《文档》](doc:9ea6208/tier:flash)"

    def test_content_range_anchors_uses_start(self) -> None:
        anchors = content_range_anchors(
            [
                {"page_range": "5-6", "start": "doc:9ea6208/tier:flash/page:5", "end": "doc:9ea6208/tier:flash/page:6/block:2"},
            ],
            doc_title="中文AI教材",
        )
        assert len(anchors) == 1
        assert anchors[0].locator == "doc:9ea6208/tier:flash/page:5"

    def test_content_range_anchors_falls_back_to_end_and_skips_empty(self) -> None:
        anchors = content_range_anchors(
            [
                {"page_range": "1", "end": "doc:9ea6208/tier:flash/page:1"},
                {"page_range": "2"},  # 无 start/end，应跳过
            ]
        )
        assert len(anchors) == 1
        assert anchors[0].locator == "doc:9ea6208/tier:flash/page:1"


class TestParseCommand:
    def test_build_parse_command(self) -> None:
        cmd = build_parse_command("paper.pdf", "out.md", tier="standard", format="markdown")
        assert cmd == [
            "mineru-kit",
            "parse",
            "paper.pdf",
            "-o",
            "out.md",
            "-f",
            "markdown",
            "--tier",
            "standard",
            "--ocr-mode",
            "auto",
        ]

    def test_build_parse_command_with_pages(self) -> None:
        cmd = build_parse_command("paper.pdf", "out.md", tier="basic", pages="1-3", ocr_mode="ocr")
        assert "-p" in cmd and "1-3" in cmd
        assert "--ocr-mode" in cmd and "ocr" in cmd

    @pytest.mark.parametrize(
        ("format", "expected_suffix"),
        [("markdown", ".md"), ("middle_json", ".json"), ("zip", ".zip")],
    )
    def test_batch_output_path(self, format: str, expected_suffix: str) -> None:
        from pathlib import Path

        from scripts.docparse import _batch_output_path

        assert _batch_output_path(Path("out"), "paper", format) == Path("out") / f"paper{expected_suffix}"
