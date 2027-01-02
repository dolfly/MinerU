# FORKING：dolfly/MinerU 分叉口径

本仓是 [opendatalab/MinerU](https://github.com/opendatalab/MinerU) 的 fork，按《研发规范 L1》的
fork 上游口径（R-B/R-G 族）维护。上游默认分支为 `master`。

## 分支模型

| 分支 | 职责 | 规则 |
| --- | --- | --- |
| `master` | 镜像分支 | 只收上游同步，**不含自有改动**（R-B1）。不直推。 |
| `main` | 集成分支 | 自有改动与发版（R-B2）。功能分支经 PR 合入，不直推。 |
| `DO-<卡号>-<代号>-<slug>` | 功能分支 | 单卡单分支，示例 `DO-907-GO-mineru-tier-anchor`。 |

- 合并方法：**merge commit（双父）**，不 squash（R-C4）。
- 门禁：CI 全绿 + `mergeable` 才合（R-C2）；PR 作者不自合（R-C3）。
- 默认分支保护：无（Free 限额），用第一父链直推审计替代（R-C1）：

```bash
git fetch && git rev-list --first-parent origin/main
# 除初始化提交外应全是 merge commit；出现非 merge commit = 直推 = 违规。
```

## 上游同步

```bash
git fetch upstream
# master@<上游sha> → master，方式 merge
git checkout master && git merge --ff-only <上游sha>   # 或 merge commit
```

- 对齐 sha 记录位置：本卡评论 / `docs/UPSTREAM.md`（R-B5）。
- 同步是独立动作，不与功能改动混在一个 PR。

## 版本号规则（R-B3）

- 自有版本形态：`mineru-<上游版本>-fix.<N>`；首个自有版本 `mineru-4.5.8-fix.1`。
- N 每次自有发版递增；不复用、不覆盖既有 tag（R-A3）。
- 镜像 tag 与 release tag 同值；不使用浮动 `latest`（R-B4）。

## 分档口径（DO-907 落地）

封装在 `scripts/docparse.py`（纯逻辑可单测，实际解析经 `mineru-kit`）：

- Office / OpenDocument / iWork / HTML / CSV / EPUB / OFD / RTF / LaTeX 源文件 → `flash`。
- PDF / 图片：论文 / 公式 → `standard`；含表中文批量 → `basic`；默认 → `standard`。
- 任何 PDF / 图片都不路由到 `flash`（`--force-tier flash` 仅预览）。
- 证据锚：块级 locator → 页级 locator + `mineru read "<locator>" --json` 回跳；块级不承诺。
- **standard 档只走 `scripts/docparse.py`**：封装层用 `mineru-kit parse` 本地子进程，不发任何第三方云请求。
  不要绕过封装直接 `mineru parse --tier standard`——Doclib server 在 `parse_server.local.mode=disabled`
  时会把 standard 档路由到 `https://mineru.net/api`（无凭据时失败关闭、不外发，但边界不清）。部署口径：
  启用本地 parse server，或统一约定「standard 档一律经 `scripts/docparse.py`」。

## R-G6 集成线首建流水线体检（七项）

> 建 `main` 的同一次动作（本 PR）逐项结论。证据以 `.github/workflows/fork-ci.yml` 与上游既有 workflow 为准。

1. **测试与 lint** —— **已补齐**。上游 `cli.yml` 的 `changes`/`lint`/`cli-test` 被
   `if: github.repository == 'opendatalab/MinerU'` 门控，在 fork 上是 no-op；本 PR 新增
   `fork-ci.yml`（`if: github.repository != 'opendatalab/MinerU'`）在 fork 上跑 ruff +
   `scripts/docparse.py` 单测。
2. **镜像构建（Dockerfile / buildx）** —— **不适用**。仓库有 `docker/global/Dockerfile` 等，但无镜像发布
   workflow；本阶段按项目口径走 PyPI `mineru` 包，不出镜像。
3. **release 产物（触发与资产上传）** —— **已补齐**。新增 `fork-release.yml`：`mineru-*-fix.*` tag 触发
   （R-G5），build `mineru` 核心 wheel + sdist 并 `upload-artifact`，再挂 GitHub Release 资产
   （无第三方凭据的默认发布形态）；对上游全程 no-op（R-G2）。
4. **触发 ref 认不认自有 tag 形态** —— **已补齐**。上游 `python-package.yml` 只认 `*released`（上游形态
   `mineru-4.5.8-released`），不匹配自有 `mineru-4.5.8-fix.1`；`fork-ci.yml` 显式列出
   `tags: ["mineru-*-fix.*"]`（R-G5）。
5. **发布目标与凭据在 fork 上是否成立** —— **部分待定（需 dolfly 裁决）**。上游 `publish` 依赖 PyPI trusted
   publishing（`environment: pypi`）+ `secrets.RELEASE_TOKEN`，在 fork 上均不存在。`fork-release.yml` 已把
   **GitHub Release 资产（wheel+sdist）作为无凭据默认发布形态**落地；`publish-pypi` job 为 opt-in
   （`secrets.PYPI_TOKEN` 未配则 no-op）。是否另发 PyPI（自建项目 + token）或 ghcr 镜像仍需 dolfly 定目标与凭据
   （L3 对外发布 + R1 凭据只走 secrets）。
6. **架构是否与部署机一致** —— **不适用**。PyPI 纯 Python 包无架构概念；若后续出镜像，按 L2
   `linux/amd64`（= 部署机）单架构构建（R-G4）。
7. **有无浮动 tag 覆盖上游语义 / 上游 workflow 是否空跑** —— **已补齐**。上游无浮动 tag；上游
   `cli.yml`/`python-package.yml` 已带 owner 门控（符合 R-G2，不会误跑），正因如此 fork 上此前无任何实际
   执行的 CI，`fork-ci.yml` 补上实际执行的 lint + 单测。

## 发布步骤（fork-release.yml；PyPI 凭据到位后另启用 publish-pypi）

1. `git tag mineru-4.5.8-fix.1`（或后续递增 N）并推送 tag。
2. CI 跑 `fork-ci.yml`（lint + 单测）+ `fork-release.yml`（build wheel+sdist → GitHub Release 资产）。
3. 核对产物：GitHub Release 挂 `mineru-4.5.8-*.whl` + sdist，tag `mineru-4.5.8-fix.1` 唯一（R-A1/R-A3）；
   若启用 PyPI，另核对该索引上的包版本与 digest。
4. 回滚点：上一稳定 tag `mineru-4.5.8-fix.(N-1)` + 对应 commit，回滚即改引旧 tag（R-E2）。

## 本地自测命令

```bash
# 纯逻辑单测（不依赖 mineru 包）
python -m pytest -o addopts='' -q tests/unittest/test_docparse.py \
  || (mkdir -p build/selfcheck && cp tests/unittest/test_docparse.py build/selfcheck/ \
      && python -m pytest -o addopts='' -q build/selfcheck/test_docparse.py)

# 分档路由 / 证据锚冒烟
python scripts/docparse.py route paper.pdf --hint paper
python scripts/docparse.py anchor "doc:<id>/tier:flash/page:5/block:15" --doc-title "论文标题"
```
