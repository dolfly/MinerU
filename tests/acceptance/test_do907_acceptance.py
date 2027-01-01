"""DO-907 验收测试（TO 独立编写，与开发自测 tests/unittest/test_docparse.py 互为交叉验证）。

覆盖原卡三条验收标准在「命令行契约」层的可自动化部分：

1. 论文/公式 → standard：``parse`` 子命令真实构造并执行 ``mineru-kit parse`` 命令
   （用 PATH 注入的替身可执行文件验证 argv 与退出码透传，不依赖模型）。
2. 页级证据锚 + 回跳：``anchor``/``anchors`` 子命令的 JSON 契约、
   范围页/倒序页（rN）保留、块级收敛为页级、缺失 start 回退 end。
3. 不上第三方云（A1/A3 边界）：回归守卫——构造的解析命令永不携带
   ``--remote`` / ``--remote-url`` / ``--api-key``，脚本本体不做网络调用。

运行方式（与 fork-ci.yml 一致，隔离 repo 级 conftest 的重依赖）::

    mkdir -p build/selfcheck && cp tests/acceptance/test_do907_acceptance.py build/selfcheck/
    python -m pytest -o addopts='' -q build/selfcheck/test_do907_acceptance.py
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = (
    Path(__file__).resolve().parents[2]
    if (Path(__file__).resolve().parents[2] / "scripts").is_dir()
    else Path(__file__).resolve().parent.parent.parent
)
sys.path.insert(0, str(REPO_ROOT))

from scripts.docparse import build_parse_command  # noqa: E402


# ── 工具：PATH 注入的 mineru-kit 替身 ──


def _make_fake_mineru_kit(dir_path: Path, *, exit_code: int = 0) -> Path:
    """生成记录 argv 的 mineru-kit 替身，返回 argv 记录文件路径。"""
    record = dir_path / "argv.json"
    script = dir_path / ("mineru-kit.exe" if os.name == "nt" else "mineru-kit")
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"open({str(record)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return record


def _run_cli(argv: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """以子进程方式跑 docparse CLI（贴近真实调用，覆盖 argparse 层）。"""
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "docparse.py"), *argv],
        capture_output=True,
        text=True,
        env=full_env,
        check=False,
    )


# ── AC1 契约层：论文 → standard，命令真实下发且退出码透传 ──


class TestParseCommandContract:
    def test_paper_routes_standard_and_executes(self, tmp_path: Path) -> None:
        record = _make_fake_mineru_kit(tmp_path)
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        proc = _run_cli(
            ["parse", "paper.pdf", "-o", str(tmp_path / "out.md"), "--hint", "paper", "--json"],
            env=env,
        )
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload["tier"] == "standard"
        assert payload["exit_code"] == 0
        argv = json.loads(record.read_text(encoding="utf-8"))
        # 真实下发到 mineru-kit 的 argv：standard 档 + markdown + ocr auto
        assert argv[:2] == ["parse", "paper.pdf"]
        assert "--tier" in argv and argv[argv.index("--tier") + 1] == "standard"
        assert "-f" in argv and argv[argv.index("-f") + 1] == "markdown"

    def test_failure_exit_code_propagates(self, tmp_path: Path) -> None:
        _make_fake_mineru_kit(tmp_path, exit_code=3)
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        proc = _run_cli(["parse", "paper.pdf", "-o", "out.md", "--hint", "paper"], env=env)
        assert proc.returncode == 3
        assert "FAILED (3)" in proc.stderr

    def test_batch_routes_each_input_by_its_own_rule(self, tmp_path: Path) -> None:
        _make_fake_mineru_kit(tmp_path)
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        proc = _run_cli(
            ["parse", "paper.pdf", "slides.pptx", "-o", str(tmp_path), "--json"],
            env=env,
        )
        assert proc.returncode == 0, proc.stderr
        results = json.loads(proc.stdout)["results"]
        by_path = {r["path"]: r for r in results}
        # PDF 默认 standard；Office 原生固定 flash —— 同批混跑各自路由
        assert by_path["paper.pdf"]["tier"] == "standard"
        assert by_path["slides.pptx"]["tier"] == "flash"
        # 批量目录输出：按 stem 派生目标文件，互不覆盖（command = [mineru-kit, parse, input, -o, output, ...]）
        out_pdf = by_path["paper.pdf"]["command"][4]
        out_pptx = by_path["slides.pptx"]["command"][4]
        assert out_pdf != out_pptx
        assert out_pdf.endswith("paper.md") and out_pptx.endswith("slides.md")

    def test_dry_run_does_not_execute(self, tmp_path: Path) -> None:
        record = _make_fake_mineru_kit(tmp_path)
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        proc = _run_cli(["parse", "paper.pdf", "-o", "out.md", "--dry-run", "--json"], env=env)
        assert proc.returncode == 0
        assert json.loads(proc.stdout)["dry_run"] is True
        assert not record.exists(), "dry-run 不应真正执行 mineru-kit"


# ── AC1 边界：任何 PDF 不路由 flash（原卡口径的反面用例） ──


class TestRouteCommandContract:
    def test_route_json_contract(self) -> None:
        proc = _run_cli(["route", "paper.pdf", "--hint", "paper", "--json"])
        assert proc.returncode == 0
        payload = json.loads(proc.stdout)
        assert payload == {
            "tier": "standard",
            "reason": "论文/公式（hint=paper）→ standard",
            "forced": False,
        }

    def test_route_plain_output_is_bare_tier(self) -> None:
        proc = _run_cli(["route", "report.docx"])
        assert proc.returncode == 0
        assert proc.stdout.strip() == "flash"

    @pytest.mark.parametrize("hint_args", [[], ["--hint", "paper"], ["--hint", "table"], ["--hint", "chinese", "--batch"]])
    def test_pdf_never_routes_flash(self, hint_args: list[str]) -> None:
        proc = _run_cli(["route", "doc.pdf", *hint_args, "--json"])
        assert json.loads(proc.stdout)["tier"] != "flash"

    def test_force_flash_is_marked_forced_preview(self) -> None:
        proc = _run_cli(["route", "doc.pdf", "--force-tier", "flash", "--json"])
        payload = json.loads(proc.stdout)
        assert payload["tier"] == "flash"
        assert payload["forced"] is True, "显式预览 flash 必须带 forced 标记，区别于路由层主动选择"

    def test_invalid_hint_rejected_by_cli(self) -> None:
        proc = _run_cli(["route", "doc.pdf", "--hint", "nonsense"])
        assert proc.returncode != 0


# ── AC2 契约层：页级证据锚 + 回跳命令 ──


class TestAnchorCommandContract:
    def test_anchor_json_contract(self) -> None:
        proc = _run_cli(["anchor", "doc:9ea6208/tier:flash/page:5/block:15", "--doc-title", "AI教材", "--json"])
        assert proc.returncode == 0
        payload = json.loads(proc.stdout)
        assert payload["locator"] == "doc:9ea6208/tier:flash/page:5"
        assert payload["page"] == "5"
        assert payload["read_command"] == 'mineru read "doc:9ea6208/tier:flash/page:5" --json'
        assert payload["citation"] == "[《AI教材》 第 5 页](doc:9ea6208/tier:flash/page:5)"

    @pytest.mark.parametrize("page", ["r1", "3-5", "2,4,6", "all"])
    def test_anchor_preserves_special_page_selectors(self, page: str) -> None:
        """倒序页 rN / 范围 / 逗号 / all：页级锚必须原样保留，回跳才命中同一选择。"""
        proc = _run_cli(["anchor", f"doc:abc/tier:standard/page:{page}/block:2", "--json"])
        assert proc.returncode == 0
        payload = json.loads(proc.stdout)
        assert payload["page"] == page
        assert f"page:{page}" in payload["locator"]
        assert payload["read_command"].endswith('" --json')

    def test_anchor_drops_block_unconditionally(self) -> None:
        proc = _run_cli(["anchor", "doc:abc/page:9/block:3", "--json"])
        payload = json.loads(proc.stdout)
        assert "block" not in payload["locator"]

    def test_anchor_invalid_locator_exit_2(self) -> None:
        proc = _run_cli(["anchor", "tier:flash/page:5"])
        assert proc.returncode == 2
        assert "error" in proc.stderr.lower()


class TestAnchorsCommandContract:
    def _write_fixture(self, tmp_path: Path) -> Path:
        """TO 自造 Doclib parse JSON fixture（与开发自测用例不同的形态）。"""
        fixture = tmp_path / "parse_result.json"
        fixture.write_text(
            json.dumps(
                {
                    "content": {
                        "content_ranges": [
                            {"page_range": "3", "start": "doc:abc/tier:standard/page:3/block:0"},
                            {"page_range": "4-5", "end": "doc:abc/tier:standard/page:5/block:7"},
                            {"page_range": "6"},
                            "not-a-dict",
                        ]
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return fixture

    def test_anchors_extracts_page_level(self, tmp_path: Path) -> None:
        fixture = self._write_fixture(tmp_path)
        proc = _run_cli(["anchors", str(fixture), "--doc-title", "论文", "--json"])
        assert proc.returncode == 0
        anchors = json.loads(proc.stdout)["anchors"]
        assert [a["locator"] for a in anchors] == [
            "doc:abc/tier:standard/page:3",  # start 收敛掉 block:0
            "doc:abc/tier:standard/page:5",  # start 缺失回退 end，同样去块级
        ]
        for anchor in anchors:
            assert anchor["read_command"].startswith('mineru read "')
            assert anchor["citation"].startswith("[《论文》 第 ")

    def test_anchors_empty_ranges_yields_empty_list(self, tmp_path: Path) -> None:
        fixture = tmp_path / "empty.json"
        fixture.write_text(json.dumps({"content": {}}), encoding="utf-8")
        proc = _run_cli(["anchors", str(fixture), "--json"])
        assert proc.returncode == 0
        assert json.loads(proc.stdout)["anchors"] == []

    def test_anchors_malformed_json_exit_2(self, tmp_path: Path) -> None:
        fixture = tmp_path / "bad.json"
        fixture.write_text("{not json", encoding="utf-8")
        proc = _run_cli(["anchors", str(fixture)])
        assert proc.returncode == 2


# ── AC3 回归守卫：不上第三方云 ──


class TestNoThirdPartyCloud:
    def test_parse_command_never_carries_remote_flags(self) -> None:
        """构造的 mineru-kit 命令任何档位/参数组合都不得携带远程解析开关。"""
        for tier in ("flash", "basic", "standard", "advanced"):
            cmd = build_parse_command("doc.pdf", "out.md", tier=tier, format="zip", pages="1-3", ocr_mode="ocr")
            for forbidden in ("--remote", "--remote-url", "--api-key"):
                assert forbidden not in cmd

    def test_wrapper_source_has_no_network_calls(self) -> None:
        """胶水层本体不得发起网络请求（静态守卫：无 http/requests/socket 引用）。"""
        source = (REPO_ROOT / "scripts" / "docparse.py").read_text(encoding="utf-8")
        for forbidden in ("http://", "https://", "requests.", "urllib", "httpx", "socket."):
            assert forbidden not in source, f"docparse.py 不应包含网络调用特征 {forbidden!r}"

    def test_cli_error_does_not_leak_traceback(self) -> None:
        proc = _run_cli(["anchor", "doc:"])
        assert proc.returncode == 2
        assert "Traceback" not in proc.stderr
