# AI配送方案复核助手

**少开 18 分 43 秒，为什么反而晚结束 3 分 44.7 秒？** 发车前，配送规划员要判断新方案是否值得采用。打开 B，查看时间差，再查到 BP 站多等了 22 分 27.7 秒。你可以保留历史方案，写下取舍并导出决定。

**[立即体验复核工作台](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/)** · [产品官网](https://studing-endless.github.io/ai-last-mile-delivery-assistant/) · [Streamlit 只读展示](https://ai-last-mile-assistant.streamlit.app/) · [页面改进与回放结果](product/09-review.md)

无需登录或安装。试着打开 B → 查看主要等待站点 → 选择方案并说明理由 → 回看并导出。决定只保留在当前浏览器会话，不触发发车。请勿输入私人信息。

[![四个复核情景来自三条历史路线](product/09-assets/queue.png)](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/)

**看证据，再决定。** 4 个情景来自 3 条路线。N 和 B 用同一条历史路线比较不同建议。R 有调序后的风险明细，C 只有汇总，不能凭理由绕过限制。所有决定仅用于模拟。

**AI 帮忙查，规划员做决定。** 本地助手能从当前任务查询等待和窗口证据。首次 14 轮真实问答有 12 轮选对主工具与来源。一次模型虚构凭证被挡住，另一次用户问包裹却只看到队列。修复后回放能呈现正确来源，尚待新题和体验者验证。网页只提供固定查询和标注过的历史问答。

## 从发现问题到验证方案

| 关键问题 | 实践与证据 |
|---|---|
| 为什么要重做？ | [审计](product/00-current-product-audit.md)发现 11 次规划都属于同一条路线，驳回也没有说明最终选了什么。[行业调研](product/01-product-research.md)帮助确定发车前复核的边界。 |
| 怎么让人做出决定？ | [需求取舍](product/02-product-requirements.md) → [原型](product/03-prototype/README.md) → [产品需求文档](product/04-prd.md) → [实现](product/05-development.md)。先找异常，再查原因，最后由人确认。 |
| AI 可靠吗？ | [测试](product/06-acceptance.md)发现已查到证据却没有给出回答。[独立评估](product/07-evaluation.md)保留失败。混合查询修复后，原响应的工具与来源检查从首次 12/14 到离线回放 14/14，不能据此推断新问题准确率。 |
| 还缺什么验证？ | [迭代复盘](product/08-release.md) · [新题](product/09-holdout.md) · [体验任务](product/09-usability.md)。尚未完成真实用户测试，未验证人工复核效率。 |

## 本地运行复核助手

公开工作台用固定快照和浏览器会话。下方命令可运行 Python 会话版；如需服务端校验、长期留存和真实模型查询，请使用本地持久版。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B review_app.py --mode demo --port 8771
```

打开 [本机演示](http://127.0.0.1:8771/)，选择 B 查看等待来源，选择保留历史方案、填写理由并确认，再从历史决策导出 JSON。尝试 R 可核对调序回放的 4 个风险包裹。C 只有 2 个新增风险的历史汇总，无法核对明细，不能提交。N 展示无新增风险的改善方案。

- **会话演示** 只保留本次体验决定。快捷检索读取快照，历史 GLM 示例单独标识，不发送模型请求。
- **本地持久版** 运行 `.\.venv\Scripts\python.exe -B review_app.py --port 8770`，打开 [本地工作台](http://127.0.0.1:8770/)。决策保存到独立 SQLite。可按 [.env.example](.env.example) 配置 DeepSeek 或 GLM，密钥仅放在本地 .env。真实提问可能收费。模型只能选取只读证据，人工决定由服务端验证并按版本保存一次。
- **如何核对结果** [P7 首次独立评估](product/07-evaluation.md) 中，14 轮真实问答均调到了必要工具，12 轮主工具与来源匹配。一次模型虚构凭证被应用挡住，另一次缺证查询只展示了队列。该评估未测量人员效率。以下 12 条历史路线的指标均属离线模拟。

## 原路线规划系统与在线作品集

1. **[产品官网 · 静态交互作品集](https://studing-endless.github.io/ai-last-mile-delivery-assistant/)** 在 GitHub Pages 展示真实离线案例、AI 历史证据和评估结果。
2. **[Streamlit 在线只读工作台](https://ai-last-mile-assistant.streamlit.app/)** 提供工作台界面，可查看已保存的配送方案和公开验收资料。
3. **[本地完整业务系统](#windows-安装与运行)** 在配置原始数据后支持路线规划、保存方案、人工审核和导出，可选接入智谱 GLM。

面向配送规划员、站点运营分析师和调度人员的决策支持原型。使用 Amazon 公开挑战赛的历史配送记录，对比单车历史路线与建议路线，判断行驶节省是否会被等待抵消，并识别需要复核的时间窗口风险。

[快速启动](#快速启动只读演示) · [系统架构](#技术栈与架构) · [产品官网截图](docs/demo.md#在线作品集) · [评估结果](#历史评估结果)

[![V3 产品官网首页，展示配送决策实验室品牌、配送网络示意和路线评估成果](docs/screenshots/portfolio-overview.jpg)](https://studing-endless.github.io/ai-last-mile-delivery-assistant/)

## 快速启动只读演示

在仓库根目录运行以下命令。演示使用仓库自带的 JSON 摘录。Amazon 原始数据、SQLite 与 API Key 均无需配置。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开 [本机演示页面](http://127.0.0.1:8501)。如果项目目录已有全部四个 Amazon 原始输入文件，入口会打开本地完整系统。要单独体验只读界面，可在新的仓库副本中启动。

## 核心功能（原 Streamlit 系统）

- **配送任务加载**。按 Amazon Route ID 读取路线、站点、历史顺序、包裹和有向行驶时间。交通矩阵按任务流式提取。
- **路线规划与对比**。OR-Tools 在 20 秒搜索预算内给出单车闭环建议。界面并排展示行驶、服务、等待和总作业时间，并突出总作业时间或窗口风险增加。
- **审查与留痕**。规划快照存入 SQLite，按路线及运行 ID 查阅。运营人员可批准或驳回，并导出 JSON 规划报告和 CSV 站点顺序。
- **AI 运营助手**。可选接入智谱 GLM，用自然语言查询已保存的指标、差值和审核状态。界面始终标注配送指标为离线模拟估计。

## 技术栈与架构

Python 3.13、ijson、OR-Tools、SQLite、Streamlit、Altair，以及通过 OpenAI Python SDK 兼容接口调用的智谱 GLM。算法、时程评估和审核分层处理。

[![本地完整系统架构：Amazon 数据经 Python 校验、OR-Tools 规划和时程模拟后进入 Streamlit 工作台；SQLite 保存规划及人工审核，GLM 工具只读查询](docs/assets/architecture.svg)](docs/assets/architecture.svg)

| 位置 | 内容 |
| --- | --- |
| `app.py`、`.streamlit/config.toml` | Web 入口和主题配置 |
| `demo_data/` | 当前 D1 三案例数据包，由主入口自动加载 |
| `src/` | 数据读取、规划、模拟、持久化、审核、导出和 AI 工具 |
| `tests/` | `unittest` 单元测试及 Streamlit AppTest |
| `evals/` | 冻结路线样本清单、路线与 AI 评估程序、公开评估摘要 |
| `docs/` | 演示步骤及真实截图 |
| `requirements.txt`、`.env.example` | 直接依赖版本及可选 AI 配置模板 |
| `m0_check.py`、`m0_package_check.py` | 早期数据核验脚本，日常运行使用 `app.py` |
| `data/raw/`、`outputs/` | 本地原始数据、SQLite、报告及评估轨迹，由用户准备或运行生成 |

## Streamlit 工作台导航与部署

在线只读模式加载与产品官网相同的 V3 HTML、CSS、JavaScript 和公开 JSON。Streamlit 通过组件嵌入本地文件，页面可独立于 GitHub Pages 加载。服务端读取或校验公开素材失败时，工作台回退到 D4 界面。

| V3 区域 | 展示内容 |
| --- | --- |
| 首页 | 目标用户、配送网络示意、6,112 条历史路线的索引规模及 12 条样本的成果 |
| 配送方案分析 | 效率改善、效率权衡、时间窗口风险三条预计算案例。B 的 `REJECTED` 来自原快照审核 |
| AI 证据链 | 历史真实调用摘录。可切换自主查询、多轮证据补查、拒绝代审批三个场景 |
| 项目评估 | 路线实验、AI 基线与独立验收各自的结果、失败和局限 |

![V3 官网 AI 证据链，展开两轮历史对话及等待时间补查证据](docs/screenshots/portfolio-ai.jpg)

在 [Streamlit Community Cloud](https://share.streamlit.io/) 使用 `main` 分支、`app.py` 入口及 **Python 3.13**，Secrets 留空。入口在原始数据不齐全时读取 `demo_data/` 和 `evals/portfolio_evidence.json`。AI 页面展示脱敏的历史验收资料。[官方部署步骤](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

## Windows 安装与运行

在项目根目录打开 PowerShell。已验证环境为 64 位 Windows、Python 3.13.6。安装 Python 3.13 x64 后，可直接使用虚拟环境解释器。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

如果 `py -3.13` 找不到已安装的解释器，可用 Python 3.13 的 `python.exe` 完整路径执行 `-m venv .venv`。

### 准备数据

项目使用 [AWS 开放数据登记页](https://registry.opendata.aws/amazon-last-mile-challenges/)发布的 **2021 Amazon Last Mile Routing Research Challenge Dataset** 训练集。训练集有 6,112 条 2018 年的历史路线，数据发布方对标识与地理信息做了匿名化处理。仓库仅提供代码、复现清单与展示材料。运行配送任务前，请用 [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) 下载四个输入文件，约需 2.3 GB 磁盘空间。公开存储桶支持匿名访问。

```powershell
$datasetPrefix = 's3://amazon-last-mile-challenges/almrrc2021/almrrc2021-data-training/model_build_inputs/'
New-Item -ItemType Directory -Force data/raw | Out-Null
aws s3 sync $datasetPrefix data/raw/ --no-sign-request --region us-west-2 --exclude '*' --include 'route_data.json' --include 'actual_sequences.json' --include 'package_data.json' --include 'travel_times.json'
```

`data/raw/` 下应直接包含 `route_data.json`（路线和站点）、`actual_sequences.json`（历史顺序）、`package_data.json`（包裹及服务约束）、`travel_times.json`（有向行驶时间）。如果已从官方来源取得这些文件，放到该目录即可。

**数据署名。** Copyright Amazon.com, Inc. or its affiliates. 许可范围和非商业性使用要求见下文的「许可证」。[数据发布方许可证文件](https://amazon-last-mile-challenges.s3.us-west-2.amazonaws.com/almrrc2021/License.txt)

引用：Merchán, D., Arora, J., Pachon, J., Konduri, K., Winkenbach, M., Parks, S., & Noszek, J. (2022). [2021 Amazon Last Mile Routing Research Challenge: Data Set](https://www.amazon.science/publications/2021-amazon-last-mile-routing-research-challenge-data-set). *Transportation Science*. [数据登记页](https://registry.opendata.aws/amazon-last-mile-challenges/)核查于 2026-11-10。

### 可选配置 AI

首次配置时，将 `.env.example` 复制为项目根目录的 `.env`，在本地填入自己的智谱密钥。已有 `.env` 时直接编辑现有文件。密钥通过进程环境变量或本地 `.env` 读取，进程环境变量优先。规划、审核、导出和自动化测试可以在缺少密钥时运行。

| 变量 | 用途 |
| --- | --- |
| `ZHIPU_API_KEY` | 智谱 API 密钥，模板留空 |
| `ZHIPU_MODEL` | 默认示例 `glm-4-flash-250414`，即历史真实评估使用的模型 |
| `ZHIPU_BASE_URL` | 兼容接口根地址，模板为 `https://open.bigmodel.cn/api/paas/v4` |

### 启动工作台

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开 `http://127.0.0.1:8501`。在「当前规划」保留默认路线 `RouteID_00143bdd-0a6b-49ec-bb35-36593d303e77`，点击「加载配送任务」和「生成建议路线」。首次读取可能需要等待。生成的快照会保存到 `outputs/planning_runs.sqlite3`，随后可在「历史规划记录」中审核或导出。完整演示步骤见 [演示说明](docs/demo.md)。

## AI Tool Calling 流程（原 GLM 工作台）

1. 在历史规划记录中选择一个运行，或在问题中给出明确的 `run_id`。查询路线列表时使用 Amazon Route ID。
2. GLM 按问题选择 `list_planning_runs`、`get_planning_run` 或 `compare_planning_run`。应用校验工具名与参数，在本机只读查询 SQLite，再把工具结果反馈给模型。
3. 应用按当前运行和指标校验证据。识别到具体时长缺少本轮证据时，可在额度内补查，再展示有依据的值；仍无法核实时说明原因。工具查询和证据补查有独立标记，批准或驳回由用户在工作台完成。

启用 AI 后，问题、对话上下文及工具返回的必要规划快照字段会发往配置的智谱接口。每轮最多 4 次工具调用、5 次请求，单次超时 20 秒，SDK 自动重试关闭。

## 历史评估结果

### 路线规划 · M6-4

| 固定 12 条 Amazon 历史路线的评估指标 | 结果 |
| --- | ---: |
| 求解成功 | 12/12 |
| 预计行驶时间减少 | 12/12 |
| 预计总作业时间减少 | 10/12 |
| 预计总作业时间增加 | 2/12 |
| 出现新增模拟时间窗口风险 | 3/12（5 个包裹、3 个站点） |
| 平均预计行驶时间减少 | 10.89% |
| 平均预计总作业时间减少 | 2.77% |

两项平均降幅均为全部 12 条路线的逐路线改善率的算术平均。各结果类别可能重叠，例如总作业时间减少的路线也可能出现新增窗口风险。这组探索性样本只反映离线模拟结果，实际运营收益与全局最优性超出评估范围。[路线评估口径](evals/results.md#m6-4--固定-12-条真实路线)

[官网的三个典型案例](https://studing-endless.github.io/ai-last-mile-delivery-assistant/#studio)展示了三种结果。A 的行驶和总作业时间均减少，B 的等待抵消了行驶节省并增加总作业时间，C 在总作业时间减少的同时新增了模拟窗口风险。

### AI 助手 · M6-3B 与 M6-5A

- 原始 12 题真实模型评估中，**6/12** 通过人工复核。
- 工程修复后的独立验收覆盖 **3 个场景、4 轮对话**。模型原答 **3/4** 轮数值正确，应用证据补查后最终展示 **4/4** 轮数值正确，**2/4** 轮最终回答正文明确标注离线模拟。

两组用例、分母和通过标准各自独立，数字仅描述对应评估。详见 [公开评估报告](evals/results.md)。

## 测试与复现

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
```

测试使用内置样本、临时 SQLite 和模拟模型响应，无需下载 Amazon 数据或配置 API。真实数据到界面的单路线复现按上文运行。若要单独重现冻结的 12 条路线实验，准备四个输入文件后使用新输出目录运行下列命令。评估按清单顺序执行，每条路线的搜索预算为 20 秒。同一版本下，按时间停止的求解也可能因机器与运行负载不同而产出不同的建议路线。

```powershell
.\.venv\Scripts\python.exe -B -m evals.evaluate_routes run --start 1 --limit 12 --output-dir outputs/reproduction/routes
.\.venv\Scripts\python.exe -B -m evals.summarize_routes outputs/reproduction/routes/results.json --output-dir outputs/reproduction/summary
```

批次中断后，使用相同的参数和输出目录并附加 `--resume`。选样依据在 [冻结清单](evals/route_sample_manifest.json)。历史 AI 用例 `evals/ai_cases.json` 绑定原验收 SQLite 中的固定运行 ID 和审核状态，用例、数据库与调用轨迹均保留在本地。公开版本可用单测复现 AI 证据校验与只读边界。持有本地验收材料的维护者可依照 [评估程序说明](evals/README.md)执行离线重评。

## 项目局限

- 当前模型针对单车、同一配送站闭环，每个投递点访问一次。目标为最小化预计行驶时间，搜索有时间上限，服务及时间窗口在求解后另行评估。
- 时程模拟使用历史输入中的行驶时间、计划服务与时间窗口。站点图以直线示意访问顺序。天气、实时交通和实际签收情况超出模型范围。
- 12 条样本的结果只描述本次样本。零有效时间窗分层缺少候选，选样按冻结规则从相邻分层补足。
- AI 仍可能漏查、误读指标或省略估计口径。证据校验覆盖已识别的时长指标，人工负责最终决策。工作台定位为本地单操作员演示。

## 许可证

- **项目代码。** 原创项目代码及随附的软件文档采用 MIT 许可证，版权归 `studing-endless`（2026 年）。第三方依赖适用各自的许可证。[MIT 许可文件](LICENSE)
- **Amazon 数据与派生展示。** Amazon 挑战赛数据由 AWS 开放数据登记页发布，按 CC BY-NC 4.0 提供，使用和分享须遵守署名、非商业性使用等条款。路线样本清单、离线模拟指标和截图包含来自该数据的派生内容，MIT 授权不覆盖这些内容。公开候选文件只包含复现所需的公开路线标识、选样元数据与展示材料。原始数据从官方来源单独获取。[AWS 数据登记页](https://registry.opendata.aws/amazon-last-mile-challenges/) · [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)
