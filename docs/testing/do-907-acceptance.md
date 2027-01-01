# DO-907 验收测试报告（TO 独立验证）

> 测试方：TO（rd_test 环节）｜ 开发方：GO（PR #1，`DO-907-GO-mineru-tier-anchor`）
> 测试代码：`tests/acceptance/test_do907_acceptance.py`（25 例，TO 独立编写，与开发自测 `tests/unittest/test_docparse.py` 的 69 例互为交叉验证，随 fork-ci.yml 的 unit job 运行）
> 铁律执行：全程只读获取开发分支代码，未修改任何开发实现文件。

## 结论：**通过**

三条验收标准均实测达标。

## 验收标准 ↔ 测试对照

| # | 验收标准 | 测试设计 | 结果 |
| --- | --- | --- | --- |
| 1 | 一篇带公式的论文，公式文本准确率可抽样核对（≥10 个公式） | **交叉验证**：不用开发自测的 arXiv《Attention Is All You Need》，改用另一篇 arXiv:1502.03167《Batch Normalization》（Ioffe & Szegedy），按交付路径 `docparse.py parse --hint paper` 跑 `standard` 档前 8 页，抽 ≥10 个公式对照原文 | ✅ 产出 22 个独立公式块 + 102 处行内公式，抽样 14 个全部与原文一致 |
| 2 | 一张调研卡能按页引锚，链接可回跳 | 对本机 Doclib 真实文档（`doc:9ea6208`，97 页 PDF）跑 `anchor` 子命令，把块级 locator 收敛成页级锚，再**原样执行**其产出的回跳命令 | ✅ 页级锚 + 回跳闭环命中目标页 |
| 3 | 落在本地/自托管，不上第三方云（A1/A3 边界） | 静态审查 + 运行时日志取证 + 自动化回归守卫 | ✅ 见下「A1/A3 边界核查」，附 1 条环境级风险提示 |

## AC1 证据（公式准确率，独立交叉验证）

环境：本机 Quadro P4000（WebGPU/Vulkan + llama.cpp，MinerU 4.5.8），`standard` 档，arXiv:1502.03167 前 8 页，耗时约 12 分钟（含模型加载 133s）。产出 Markdown 92,921 字节。

抽样核对（原文 → 抽取结果，均一致）：

| # | 原文公式 | 抽取（LaTeX） | 判定 |
| --- | --- | --- | --- |
| 1 | SGD 目标 Θ = arg min_Θ (1/N)Σℓ(xᵢ,Θ) | `\Theta = \arg \min _ {\Theta} \frac {1}{N} \sum_ {i = 1} ^ {N} \ell (\mathrm{x} _ {i}, \Theta)` | ✅ |
| 2 | 特征归一化 x̂⁽ᵏ⁾ = (x⁽ᵏ⁾−E[x⁽ᵏ⁾])/√Var[x⁽ᵏ⁾] | `\widehat {\mathrm{x}} ^ {(k)} = \frac {x ^ {(k)} - \mathrm{E} [ x ^ {(k)} ]}{\sqrt {\operatorname{Var} [ x ^ {(k)} ]}}` | ✅ |
| 3 | 缩放平移 y⁽ᵏ⁾ = γ⁽ᵏ⁾x̂⁽ᵏ⁾ + β⁽ᵏ⁾ | `y ^ {(k)} = \gamma^ {(k)} \widehat {x} ^ {(k)} + \beta^ {(k)}` | ✅ |
| 4 | Algorithm 1 步骤1 μ_B ← (1/m)Σxᵢ | `\mu_{\mathcal{B}} \leftarrow \frac{1}{m} \sum_{i=1}^{m} x_i` | ✅ |
| 5 | Algorithm 1 步骤2 σ²_B ← (1/m)Σ(xᵢ−μ_B)² | `\sigma_{\mathcal{B}}^2 \leftarrow \frac{1}{m} \sum_{i=1}^{m} (x_i - \mu_{\mathcal{B}})^2` | ✅ |
| 6 | Algorithm 1 步骤3 x̂ᵢ ← (xᵢ−μ_B)/√(σ²_B+ε) | `\widehat{x}_i \leftarrow \frac{x_i - \mu_{\mathcal{B}}}{\sqrt{\sigma_{\mathcal{B}}^2 + \epsilon}}` | ✅ |
| 7 | Algorithm 1 步骤4 yᵢ ← γx̂ᵢ+β ≡ BN_{γ,β}(xᵢ) | `y_i \leftarrow \gamma \widehat{x}_i + \beta \equiv \text{BN}_{\gamma,\beta}(x_i)` | ✅ |
| 8 | 反传 ∂ℓ/∂σ²_B 链式全式 | `\frac {\partial \ell}{\partial \sigma_ {\mathcal {B}} ^ {2}} = \sum … (\sigma_ {\mathcal {B}} ^ {2} + \epsilon) ^ {- 3 / 2}` | ✅ 与原文逐项一致 |
| 9 | 反传 ∂ℓ/∂μ_B（两项和） | 全式抽取，含 `\frac {\sum_ {i = 1} ^ {m} - 2 (x _ {i} - \mu_ {\mathcal {B}})}{m}` | ✅ |
| 10 | 反传 ∂ℓ/∂xᵢ（三项和） | 全式抽取 | ✅ |
| 11 | ∂ℓ/∂γ = Σ(∂ℓ/∂yᵢ)·x̂ᵢ | `\frac {\partial \ell}{\partial \gamma} = \sum_ {i = 1} ^ {m} \frac {\partial \ell}{\partial y _ {i}} \cdot \widehat {x} _ {i}` | ✅ |
| 12 | ∂ℓ/∂β = Σ(∂ℓ/∂yᵢ) | `\frac {\partial \ell}{\partial \beta} = \sum_ {i = 1} ^ {m} \frac {\partial \ell}{\partial y _ {i}}` | ✅ |
| 13 | 推理期归一化 x̂ = (x−E[x])/√(Var[x]+ε) | `\widehat {x} = \frac {x - \operatorname{E} [ x ]}{\sqrt {\operatorname{Var} [ x ] + \epsilon}}` | ✅ |
| 14 | 尺度不变性 BN(Wu) = BN((aW)u) 及梯度恒等式 | 两行 `\begin{array}` 完整抽取 | ✅ |

数量：22 个 display 块 + 102 处 inline = 124 处公式，远超 ≥10 的验收下限；抽样 14 个全部保真。开发方在 Attention 论文上的自测（47 行内 + 14 独立）与本结果互证，两篇不同论文结论一致。

## AC2 证据（页级引锚 + 回跳闭环）

真实 Doclib 文档 `doc:9ea6208`（97 页 PDF，本机 `mineru server`）：

```
$ python scripts/docparse.py anchor "doc:9ea6208/tier:flash/page:5/block:15" --json
→ locator:      doc:9ea6208/tier:flash/page:5        （块级收敛为页级）
→ read_command: mineru read "doc:9ea6208/tier:flash/page:5" --json

$ mineru read "doc:9ea6208/tier:flash/page:5" --json   # 原样执行回跳命令
→ 200，content 含 "<!-- page 5 of 97 -->"，命中第 5 页（708 字符）
```

`mineru search` → locator → `anchor` → `read` 的调研卡典型链路亦走通。自动化层另覆盖 rN / 范围 / 逗号 / all 页选择器的锚点保留（见测试 `TestAnchorCommandContract`）。

## AC3 证据（A1/A3 边界）

- 胶水层 `scripts/docparse.py` 无任何网络引用（grep `http://|https://|requests|urllib|httpx|socket` 为空）；构造的解析命令永不携带 `--remote/--remote-url/--api-key`（已固化为自动化守卫 `TestNoThirdPartyCloud`）。
- 实测解析全程本地：日志显示 llama.cpp 引擎 + WebGPU/Vulkan（ONNX）本地推理，无远程调用；`mineru-kit parse` 默认本地，`--remote` 为显式可选项且封装层不传递。
- `fork-ci.yml` 不引用任何 secrets。

**环境级风险提示（不属本 PR 缺陷，不阻断）**：本机 Doclib server 配置 `parse_server.local.mode=disabled`，其 parse 路由把 `standard` 档默认指向 `https://mineru.net/api`（无凭据时实测报错 `no_engine`，失败关闭不外发）。交付路径（`docparse.py` → `mineru-kit` 子进程，本地进程内推理）不受影响；但使用方若改用 `mineru parse`（doclib server 路径）解析 standard 档，存在被路由到第三方云的边界风险。建议 rd_deploy/后续卡统一口径：启用 `parse_server.local.mode` 或在文档中明示「standard 只走 docparse.py 封装」。

## 自动化测试清单（TO 独立，25 例全绿）

- `TestParseCommandContract`（4）：PATH 注入 `mineru-kit` 替身，验证论文→standard 真实下发 argv、失败退出码透传（exit 3 原样返回 + FAILED 输出）、批量混合输入各自路由且输出不互相覆盖、dry-run 不执行。
- `TestRouteCommandContract`（6）：route 的 JSON 契约、裸输出形态、**任何 hint 组合下 PDF 永不路由 flash**（原卡口径反面用例）、`--force-tier flash` 必带 `forced=true` 预览标记、非法 hint 被 CLI 拒绝。
- `TestAnchorCommandContract`（9）：anchor JSON 契约、r1/3-5/2,4,6/all 页选择器原样保留、块级无条件收敛、非法 locator exit 2。
- `TestAnchorsCommandContract`（3）：TO 自造 fixture（含 start 缺失回退 end、非 dict 条目）提取页级锚、空 ranges、坏 JSON exit 2。
- `TestNoThirdPartyCloud`（3）：命令无远程开关、源码无网络调用特征、错误路径不泄 traceback。

运行（与 CI 一致）：`mkdir -p build/selfcheck && cp tests/unittest/test_docparse.py tests/acceptance/test_do907_acceptance.py build/selfcheck/ && python -m pytest -o addopts='' -q build/selfcheck/` → 本机实测 94 passed（69 开发自测 + 25 验收）。

## 回归风险

- 改动为纯新增（脚本 + 测试 + 文档 + fork CI），未触碰上游 MinerU 任何代码；上游同步不受影响。
- `fork-ci.yml` 带 `github.repository != 'opendatalab/MinerU'` 门控，上游空跑安全。
- 遗留（GO 交付已声明，属 rd_deploy）：fork 侧发布目标与凭据（PyPI trusted publishing / RELEASE_TOKEN）待 dolfly 定，本卡不发布、不阻塞。
