# Reviewer0（审稿人 0 号）

**在「审稿人 2 号」挑刺之前，让本地「审稿人 0 号」先把你的论文与研报拷打一遍。**

*Let Reviewer 0 roast your draft before Reviewer 2 does.*

*零 API Key、本地优先、100% 确定性的学术论文与金融/商业报告全自动审阅台。*

> **🌍 English Documentation: [README_EN.md](README_EN.md)** — Zero-API-key, local-first deterministic auditor for academic manuscripts & financial reports (`pip install reviewer0` · 27 deterministic rules · 4 read-only MCP tools rated **A** on Glama).

[![PyPI](https://img.shields.io/pypi/v/reviewer0)](https://pypi.org/project/reviewer0/)
[![CI](https://github.com/Chen7514/Reviewer0/actions/workflows/ci.yml/badge.svg)](https://github.com/Chen7514/Reviewer0/actions/workflows/ci.yml)
[![Glama MCP](https://glama.ai/mcp/servers/Chen7514/Reviewer0/badges/score.svg)](https://glama.ai/mcp/servers/Chen7514/Reviewer0)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Zero API Key](https://img.shields.io/badge/LLM_API_Key-None-brightgreen)
![MCP Ready](https://img.shields.io/badge/MCP-stdio_read--only-informational)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-chen7514-reviewer0-575cfc64/badge.svg)](https://www.tensorblock.co/mcp/servers/github-chen7514-reviewer0-575cfc64)


[简体中文](README.md) · [English](README_EN.md) · [架构蓝图](PROJECT_BLUEPRINT.md) · [示例样本](examples/README.md) · [更新日志](CHANGELOG.md)

---

Reviewer0（命令 `reviewer0`，短别名 `r0`）支持拖入 `.docx`、`.md`、`.txt`、`.tex` 或 `.pdf`（可选依赖 `pip install "reviewer0[pdf]"`）文稿及可选的 `.csv` / `.tsv` / `.xlsx` / `.json` / `.bib` 源数据表，数秒内精准揪出拼写检查和熬夜肉眼最容易漏掉的致命翻车点：**合计行算错、正文与表格或原始 CSV 数字打架、涨跌方向/正负号写反、百分比差 100 倍、单位换算事故（`bps` vs `%`、`万元` vs `亿元`）、断链图表与缺失引文、Word 残留蓝字/红字/荧光高亮/未接受修订、以及非标准学术三线表。**

无需任何大模型 API Key，不烧 Token，未发表论文与机密研报**不出本机**。每一条报错都基于 `Decimal` 精确算术与 Word 底层 OOXML 解析，有据可查、可复现。

<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/demo.gif" alt="Reviewer0 8 秒演示：本地工作台、审阅报告、三方对账 Diff、深色模式与中英文切换" width="92%" />
</p>

<details>
<summary><b>查看静态截图（浅色模式、深色模式与本地拖拽工作台）</b></summary>
<br />
<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/report_preview.png" alt="Reviewer0 单文件交互式 HTML 审阅报告（浅色模式）" width="90%" />
</p>
<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/report_preview_dark.png" alt="Reviewer0 单文件交互式 HTML 审阅报告（深色模式）" width="90%" />
</p>
<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/workbench_ui.png" alt="Reviewer0 本地拖拽工作台（仅监听本机回环地址）" width="90%" />
</p>
</details>

---

## 为什么做 Reviewer0？（与现有工具对比）

现有开源工具大多各自只覆盖一小块，要么需要手工填 Excel 单元格坐标，要么把未发表稿件上传给付费大模型：

| 核心能力 | 纯引文核验工具（仅查 DOI） | 手工数字核对脚本 | LLM Prompt 技能包 | **Reviewer0** |
|---|:---:|:---:|:---:|:---:|
| 解析 `.docx`（含底层颜色/底纹/修订/批注）与 `.md` | 偏弱（多为 PDF） | 不支持 | 多为纯文本 | **支持** |
| 自动校验表内合计、占比、`p` 值星号、`coef / SE` | 不支持 | 需手写坐标 | 容易幻觉算错 | **支持（确定性）** |
| **三方自动对账**：正文 ↔ 表格 ↔ CSV/XLSX/JSON | 不支持 | 需手工映射 | 算术不可靠 | **支持（全自动）** |
| 捕获正负号写反、100× 百分比、`bps`/`%`、`万元`/`亿元` | 不支持 | 不支持 | 不稳定 | **支持** |
| 图表断链/跳号、引文双向配对与文献去重 | 部分 | 不支持 | 支持 | **支持** |
| 可选零 Key 查 CrossRef / arXiv / OpenAlex + SQLite 缓存 | 支持 | 不支持 | 需 Key | **支持** |
| **零 API Key、完全离线可用（隐私稿件不出本机）** | 常需 LLM | 支持 | 不支持 | **支持** |
| CLI + 本地拖拽网页 + 原生只读 MCP Server | 极少 | 不支持 | 仅 Prompt | **支持** |
| 原生中英文双语（`表/图/合计/占比/百分点/张三等`） | 较弱 | 较弱 | 一般 | **支持** |

### 等等——现在直接让 AI 审查不就行了吗？

1. **AI 写代码没有淘汰 `pytest` 和 `ruff`，反而让它们更重要。** 用大模型辅助写论文和研报越普遍，越容易出现数字张冠李戴、正负号反转与捏造引文。Reviewer0 就是文稿领域的确定性 linter / 质检门禁。
2. **全量穷举 vs. 概率注意力。** `< 1 秒`、**0 Token** 扫完每个单元格、每条引文与每条规则，跑 100 次结果完全一致，不偷懒、无幻觉。
3. **看见聊天框看不见的底层雷区，且稿件不出本机。** 原生解析 Word OOXML，抓出未接受修订（`<w:ins>`/`<w:del>`）、残留红蓝草稿字、荧光高亮与三线表边框；未发表论文与机密研报 **100% 本地离线处理**。
4. **不是替代 AI，而是和 AI 配合。** 让大模型负责创新性、论证逻辑与文笔润色；让 Reviewer0（或通过 `r0 mcp` 让 AI Agent 自己调用）在交稿前 1 秒清零全部数值、引用与格式硬伤。

---

## 3 行命令快速上手

一行命令直接从 PyPI 安装（运行时仅安装 `python-docx` 与 `openpyxl` 两个轻量纯 Python 包，零 `pandas`/`numpy`/`torch` 臃肿依赖）：

```bash
pip install reviewer0
r0 demo --out-dir ./reviewer0_demo
r0 audit your_paper.docx --data results.csv --out report.html
```

也可以免安装直接体验：`uvx --from reviewer0 r0 demo`（运行 `r0 lang zh` 可全局切换为简体中文）。

或者直接启动**本机拖拽工作台**（浏览器拖入 Word + CSV 即可体检，仅绑定本机回环地址）：

```bash
r0 ui
```

### `r0 demo` 真实抓错演示（`examples/sample_report.docx` + `sample_metrics.csv`）

运行 `r0 audit examples/sample_report.docx --data examples/sample_metrics.csv --out report.html`，当场判决 **`REJECTED BY REVIEWER 0`（0/100 分）**，命中 **14 处问题（覆盖 12 条规则：9 `CRITICAL`、4 `WARNING`、1 `INFO`）**：

| 严重度 | 规则编号 | 命中的真实缺陷 |
|---|---|---|
| `CRITICAL` | `MATH-001` | 表 2 `Revenue` 的 `Total` 行写着 `230`，但明细相加只有 `215`（差 `+15`）。 |
| `CRITICAL` | `MATH-003` | 单元格 `0.082**` 标了两颗星，与表注（`* p<0.10, ** p<0.05, *** p<0.01`）矛盾。 |
| `CRITICAL` | `RECON-001` | 正文写 RF 的 RMSE 为 `0.121`，但表 1 里写的是 `0.159`。 |
| `CRITICAL` | `RECON-003` | 正文把 RF 准确率写成 `0.852%`，与表 1 的 `85.2%` 相差 100 倍。 |
| `CRITICAL` | `RECON-005` | 表 1 的 `(RF, RMSE)` 为 `0.159`，与外部 `sample_metrics.csv`（`0.121`）冲突。 |
| `CRITICAL` | `RECON-007` | 正文把 `North` 利差写成 `2.5%`，但表 2 声明单位为 `bps`（`2.5`，量级差 100 倍）。 |
| `CRITICAL` | `CITE-001` | 正文 P5 引用了 `Table 4`，但全文根本没有表 4。 |
| `CRITICAL` | `CITE-003` | 正文引用了 `[3]`，但末尾参考文献只有 2 条。 |
| `CRITICAL` | `STYLE-003` | 第 P6 段残留占位符 `TBD`。 |
| `WARNING` | `CITE-003` | 文献 `#2`（`Lee, K., 2022`）列在参考文献中但正文从未引用。 |
| `WARNING` | `STYLE-001` | 第 P6 段残留黄色荧光高亮与红色草稿批注文字（`#C00000`，共 2 条）。 |
| `WARNING` | `STYLE-002` | 学术模式下揪出表 1 违反三线表规范（多余竖线边框与 `#D9E2F3` 蓝色底纹）。 |
| `INFO` | `CITE-005` | 文献构成汇总：英文 2 篇（100%）、中文 0 篇（0%），近 5 年占比 2/2。 |

---

## 4 大引擎、27 条确定性审阅规则

通过 `--profile auto|academic|business|general` 自动匹配检查强度。学术专属约束（如 `STYLE-002` 三线表检查）仅在 `academic` 或 `auto` 识别出论文特征（摘要、参考文献、回归表注等）时开启，避免误伤正常的商业报告。

### 引擎 1 · 表内算术与统计自洽（`MATH-001` ~ `MATH-008`）
- `MATH-001`：多面板分块验算 `Total` / `Subtotal` / `合计` / `小计` 行与列（内置 `Decimal` 舍入容差）。
- `MATH-002`：占比/权重列加总 ≠ `100%`（或 `1.0`），自动豁免累计列、增速列和多选题问卷表。
- `MATH-003`：`p` 值与显著性星号矛盾（自动解析表注中的自定义星号图例）。
- `MATH-004`：同比/环比/增幅及百分点（`pp` / `百分点`）衍生列重算校验。
- `MATH-005`：不可能的统计边界（`Min > Median/Mean/Max`、负 `SD`/`RMSE`/`MAE`、`|r| > 1`、`R² > 1`、`Adj R² > R²`、`p ∉ [0, 1]`）。
- `MATH-006`：同列小数位数不统一提示（自动忽略样本量、年份、序号等整数列）。
- `MATH-007`：回归表 `|coef / SE|` 与报告的 `t` 值及星号核对（自动豁免表注声明括号内为 `t` 值或 `p` 值的表格）。
- `MATH-008`：置信区间（CI）上下界倒置或越界（如 `[0.8, 0.2]` 或概率/相关性区间越界）。

### 引擎 2 · 正文 ↔ 表格 ↔ 源数据三方对账（`RECON-001` ~ `RECON-008`）
- `RECON-001`：正文引述数值与对应表格（`Table X` / `表 X` / `如上表`）冲突检测；自动屏蔽年份、日期、引文号及 `沪深300` 等实体标签内嵌数字。
- `RECON-002`：正负号写反与涨跌动词方向反转（`上升`/`增长` vs `下降`/`降低`），豁免否定句（如 `未下降` / `did not increase`）。
- `RECON-003`：百分比 100 倍量级错误（`0.852%` vs `85.2%`），同时放行合法小数-百分比换算（`0.852 ↔ 85.2%`）。
- `RECON-004`：样本量 `N` 前后一致性核对（隔离总样本、训练集、测试集、验证集、子样本与公司数/观测值口径），并与原始数据集行数比对。
- `RECON-005`：文档表格与外部 `.csv`/`.tsv`/`.xlsx`/`.json` 自动行列对齐核对，并支持基于原始列数据自动重算描述性统计表（均值、标准差、最小、中位数、最大、`N`）。
- `RECON-006`：精准区分“合法粗略四舍五入”（`12.34% → 12.3%` 放行）与“错位进位/截断”（`12.36% → 12.3%` 报 `WARNING`）。
- `RECON-007`：单位/量级转换事故（`bps` vs `%`、`万元` vs `亿元`、`M` vs `B`），放行正确换算（如 `12500万元 → 1.25亿元`）。
- `RECON-008`：摘要（Abstract）与正文单值核心指标漂移检测。

### 引擎 3 · 交叉引用与参考文献完整性（`CITE-001` ~ `CITE-006`）
- `CITE-001`：断链图表引用检测（支持附录编号如 `Table A1` / `表 A1`）。
- `CITE-002`：图表编号跳号、重复编号与从未被正文引用的孤儿图表检测。
- `CITE-003`：数字引文（`[1]`、`[2-5]`）与中英作者-年份引文（`Smith (2024)`、`张三等（2023）`）双向配对；自动剥离“基于/参考”等中文前置介词，并屏蔽代码块、公式与数组下标 `arr[1]`。
- `CITE-004`：**可选**零 Key 联网文献核验（`--verify-citations`），对接 CrossRef / arXiv / OpenAlex 免费公共接口，内置本地 SQLite 缓存与断网优雅降级。
- `CITE-005`：缺失年份/残缺文献体检，输出中英文占比与近 5 年文献占比统计。
- `CITE-006`：重复 DOI 或归一化（标题 + 年份）重复文献检测。

### 引擎 4 · 交稿前排版与文档卫生（`STYLE-001` ~ `STYLE-005`）
- `STYLE-001`：深挖 Word OOXML，抓出残留红/蓝草稿字（豁免标题、超链接与统一主题色）、荧光高亮、底纹、未接受修订（`<w:ins>`/`<w:del>`）和未删批注。
- `STYLE-002`：学术三线表违规检测（多余竖线边框、底纹；仅 `academic` 模式启用）。
- `STYLE-003`：残留占位符（`TBD`、`TODO`、`FIXME`、`待补充`、`[此处插图]`）及 Word 域报错（`错误!未找到引用源`）。
- `STYLE-004`：标题层级跳级（`H1 → H3`）与重复章节编号（两个 `2.1`）。
- `STYLE-005`：未闭合括号及中文句内误用英文逗号/句号（豁免列表项、URL、小数与代码）。

---

## 可复现评测基准（60 份中英双语样本）

项目内置确定性合成评测套件（`python -m benchmarks.evaluate`，`seed=42`），包含 **45 份埋雷故障文档**（覆盖全部 **24 条离线规则**）和 **15 份高难度干净对照文档**（多面板合计、多选题豁免、括号 `t` 值豁免、否定句、合法舍入、训练/测试集 `N` 拆分、中文 `12500万元 → 1.25亿元` 换算、商业蓝底表头自动豁免等）：

| 指标 | 实测结果 | 发布门槛 |
|---|---:|---:|
| **Precision（精确率）** | **100.00%**（49 TP / 0 FP） | ≥ 92.0% |
| **Recall（召回率）** | **100.00%**（49 TP / 0 FN） | ≥ 90.0% |
| **F1 分数** | **100.00%** | — |
| **干净对照误报率（Clean FPR）** | **0.00%**（0 / 15） | ≤ 5.0% |

*透明说明*：上述指标来自本仓库可复现的**合成** 60 份埋雷评测集（完整明细见 `benchmarks/latest_results.json`），覆盖 24 条离线规则；真实世界论文与研报格式更复杂，欢迎提交脱敏复现片段一起扩充回归集。可选联网规则 `CITE-004` 通过模拟 HTTP、SQLite 缓存与断网降级测试单独覆盖（`tests/test_citations.py`）。

---

## CLI 与退出码

```bash
r0 audit <文档> \
  [--data <数据1.csv> <数据2.xlsx> ...] \
  [--profile auto|academic|business|general] \
  [--lang auto|en|zh] \
  [--verify-citations] \
  [--out report.html] \
  [--json report.json | -] \
  [--md checklist.md] \
  [--sarif report.sarif] \
  [--disable RULE_ID ...] \
  [--strict] \
  [--no-color]
```

支持通过 `.reviewer0.toml`、`reviewer0.toml` 或 `pyproject.toml [tool.reviewer0]` 配置项目级规则开关，也可在 Markdown/LaTeX 中使用 `<!-- r0-ignore: RULE-ID -->` 或 `% r0-ignore: RULE-ID` 局部豁免。

- `0`：通过（或仅含 `INFO` / 非严格模式 `WARNING`）
- `1`：开启 `--strict` 时发现 `WARNING`
- `2`：发现 `CRITICAL` 致命问题
- `3`：输入或运行错误

其他命令：`r0 ui [--port 8765] [--no-open]`（启动本机拖拽界面，自动跟随中文浏览器并内置「一键试玩示例」）、`r0 mcp`（启动原生 stdio MCP Server）、`r0 demo [--out-dir ./reviewer0_demo] [--lang auto|en|zh] [--no-color]`（一键生成样本与全套报告）、`r0 rules [--engine math|reconcile|citations|hygiene] [--lang en|zh] [--json]`（查看 27 条中英双语规则清单）、`r0 lang [auto|en|zh]`（查看或持久化切换全局默认语言，也支持 `REVIEWER0_LANG` 环境变量）。

*全局中英切换*：执行 `r0 lang zh` 后，CLI 帮助、终端报告、Markdown 清单、HTML 报告、Web UI 与 MCP 默认全部切换为简体中文；在 `r0 ui` 中点击右上角 `中文 / EN` 会**实时同步内嵌报告**并自动保存到全局配置。

---

## 原生 MCP Server 接入

支持 Claude Code、Cursor、Codex 等任意 MCP 客户端在交付文档前自动调用确定性自检，全部 4 个工具均为**只读**（`readOnlyHint: true`、`destructiveHint: false`）：

- `audit_document(doc_path, data_paths?, profile?, verify_citations?, strict?, lang?, disabled_rules?)`
- `reconcile_table_with_data(doc_path, data_path, profile?, lang?)`
- `check_citations(doc_path, verify_online?, profile?, lang?)`
- `list_rules()`

```json
{
  "mcpServers": {
    "reviewer0": {
      "command": "r0",
      "args": ["mcp"]
    }
  }
}
```

## 隐私与安全承诺

- **默认完全本地运行**：文档解析、算术校验、三方对账、OOXML 样式体检与 HTML 报告生成均在本地完成，不调用任何付费大模型接口。
- **零外链报告**：导出的 HTML 为单文件离线网页（无外部 CDN），可直接发给合作者审阅。
- **本机回环限制**：`r0 ui` 仅监听本机回环地址，限制 25 MB 上传上限并在自动清理的临时目录中处理文件。
- **联网严格可选**：仅当主动传入 `--verify-citations`（或 MCP `verify_online: true`）时才会向 CrossRef/arXiv/OpenAlex 查询 DOI/标题（不发送正文内容），结果缓存至 `~/.cache/reviewer0/citations.sqlite`。

## 路线图

- **v0.2.0（当前）**：新增原生 `.tex`/`.bib` 解析器（零新增运行时依赖）、可选 `.pdf` 解析器（`pip install "reviewer0[pdf]"`）、27 条规则（新增 `MATH-008` 与 `RECON-008`）、`.reviewer0.toml` / `r0-ignore` 配置豁免与 SARIF 2.1.0 输出。
- **v0.3.0（规划中）**：GB/T 7714 与 APA 自动修复建议、PDF 复杂版面启发式增强及真实脱敏论文回归语料库。

## 许可证

[MIT](LICENSE)
