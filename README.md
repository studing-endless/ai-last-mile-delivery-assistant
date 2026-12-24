# AI配送方案复核助手

一个面向配送规划人员的 AI 决策辅助产品。发车前，规划员需要判断新路线是否值得采用。即使开车时间缩短，司机也可能因为提前到达而增加等待，或者错过商家约定的配送时段。

**这个产品帮助规划员发现问题、查明原因，并选择合适的配送方案。**

[立即体验](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/) · [产品介绍](https://studing-endless.github.io/ai-last-mile-delivery-assistant/)

**第一次体验**　先打开 [B 的等待原因](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/#detail/B)，再看 [R 的包裹时间轴](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/#detail/R)。最后回到 B，选择原方案，填写理由，核对交接报告并确认。在历史记录中下载结果。

[![V1.1 工作台实拍，有时段风险的任务优先，资料不足单列](product/screens/v11-queue.jpg)](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/)

| 使用方式 | 能做什么 | 保存位置 |
|---|---|---|
| 公开工作台（推荐体验） | 查固定案例、回放试算、下载模板、人工选择并导出。不上传 Excel，不请求模型 | 浏览器当前会话 |
| 本地完整版 | 导入匿名 Excel、补资料、复核。配置 DeepSeek 后可自由问答；有计算数据时可试算 | 本机 SQLite 数据库 |
| [备用服务端](https://ai-last-mile-assistant.streamlit.app/) | 单页复核和导出，无 Excel 导入。实时分析需服务端配置，公网不提供付费对话 | 独立会话，不与前两者同步 |

## 产品如何解决问题？

以一条历史配送路线为例，两套方案配送同一批包裹。新方案预计少开 18 分 43 秒，却因为提前到达 BP 站、多等了约 22 分 28 秒，导致总耗时反而增加约 3 分 45 秒。

1. **发现问题：** 从任务列表找到预计总耗时增加、可能错过配送时段或缺少资料的任务。
2. **分析原因：** 对比原方案和新方案，查看具体的等待站点、时间及可能受影响的包裹。
3. **选择方案：** 根据数据决定是否采用新方案，填写理由，并保存审核后的交接报告。关键资料不足时，系统不允许确认不可靠的方案。

在 B 的例子中，如果目标是缩短总耗时，且没有其他已验证的收益，规划员可以选择保留原方案。V1.1 也能识别同一件包裹超出时段从 5 分钟变成 40 分钟的情况，即使新增风险数量仍为 0。这个对照来自人工构造测试。

## AI 发挥什么作用？

本地版本接入 DeepSeek，规划员可以直接提问，例如“为什么新方案更晚结束？”“哪些包裹可能赶不上约定时间？”或“帮我整理交接意见”。

- AI 理解问题，调用查询工具；系统依据实际数据提供分析、处理建议和报告草稿。
- 测试中曾发现模型选错处理顺序、给出缺少依据的判断。因此，将数字、风险及建议的依据交由程序核对和生成，不让模型随意编造事实。
- 最终方案由人确认，AI 不代替用户作决定。

公开网页可体验固定问题、历史试算示例及操作流程，不调用付费模型；本地配置 DeepSeek 和原始数据后可自由提问并重新计算。

### AI 试算（本地，需要对应任务的计算数据）

用户可以描述“晚出发20分钟”或“把某个站点后移几站”，由 DeepSeek 提取调整条件，程序重新计算等待、预计返站、总耗时和新增风险，比较当前与已有方案。除了新增件数，试算也会核对原有风险是否恶化、有多少风险仍存在，以及同站的服务时段是否有交集。试算结果不会覆盖原方案、新方案或历史决定，用户可以将候选写入交接草稿或导出，不会自动审批。试算限定晚出发0–120分钟、指定配送站点后移0–10站，每次最多6个候选；不是全局重新优化或实际调度。

完整导入的任务使用表内数据。预置路线需将四个原始 JSON 放在 data/raw（或以 `--raw-dir` 指定目录）；Streamlit 使用 DELIVERY_RAW_DIR 指定。仅有公开快照不能重新计算。非商业学习场景可运行 `python validation/fetch_trial_routes.py <临时目录>` 下载官方数据的前三条路线，包含现有 B/N 路线及两条用于独立验证的路线，原始文件不应提交至 GitHub。缺少匹配数据时系统会停止试算。


### 导入自己的配送数据（本地）

点击工作台的「导入路线」，下载自带合成示例的Excel模板，按四张表填写：带时区的出发时刻、站点和两套访问顺序、匿名包裹的服务秒数与可选时段、完整有方向的站点间行驶秒数矩阵。没有新方案时可以先复制原方案，再试算调整。最多150站、1000个包裹、2MB。导入不需要模型或额外地图API，只进行结构校验和重新计算；错误数据会拒绝，不产生任务。

导入后的任务与预置案例共用详情、人工确认和历史记录。导入只在 `review_app.py` 本地工作台启用，数据保存在本地SQLite，可重启继续复核。公开网页仅提供模板下载，不上传文件；请使用匿名编号，不填写地址、电话或客户信息。只有主动点击AI分析或试算时，匿名数据摘要才会发送给DeepSeek。产品不自动获取行驶时长，也不验证业务数据来源真实性。没有密钥仍能导入、比较并保存决定。[导入及浏览器验证记录](product/12-local-data-import-validation.md)。

## 已完成什么？

3 条历史路线构成 4 个独立复核情景。N 和 B 共用一条原路线，新方案不同。

| 场景 | 验证内容 |
|---|---|
| N：正常优化 | 新方案预计更省时，可核对数据后采用 |
| B：总耗时增加 | 找出等待原因，可保留原方案并记录理由 |
| R：新增配送风险 | 在模拟调序场景中定位可能错过约定时段的包裹 |
| C：资料不足 | 提示补充资料，禁止在关键依据不足时确认 |

V1.1 通过 145 项 Python 测试及两组 JavaScript 回归。N、B、R 使用匹配的 Amazon 数据按保存的站序重新模拟。C 仍缺少当次站序和风险明细。详见 [V1.1 验收记录](product/06-acceptance.md#v11)。

此前的真实浏览器试算在3条历史路线上完成7个问题：5个计算问题正确，2个越界请求均被拦截，其中1个提示分类错误，随后已修复并离线回放。以上是模拟复核功能证据，并非真实企业使用后的效率或成本收益。[真实验证记录](product/11-ai-trial-validation.md)。

## 产品设计过程

| 阶段 | 做了什么 |
|---|---|
| 问题调研 | 比较历史配送数据，参考[同类产品](product/01-product-research.md)，梳理[原有流程的问题](product/00-current-product-audit.md) |
| 需求和设计 | 确定[优先解决的问题](product/02-product-requirements.md)，完成[交互原型](product/03-prototype/README.md)和[产品需求文档](product/04-prd.md) |
| 开发与测试 | [实现说明](product/05-development.md) · [功能测试记录](product/06-acceptance.md) |
| 评估与迭代 | [早期模型测试](product/07-evaluation.md) · [真实问答测试](product/final-validation.md) · [测试录屏](https://studing-endless.github.io/ai-last-mile-delivery-assistant/#video) · [补齐证据](product/10-evidence-closure.md) · [AI 试算](product/11-ai-trial-validation.md) · [Excel 导入](product/12-local-data-import-validation.md) · [页面走查](product/13-ui-copy-review.md) · [可视化](product/14-visual-workbench.md) · [最新改进与验收](product/06-acceptance.md#v11) |

本项目使用历史数据模拟，不会实时规划路线或实际派车。尚未开展真实用户访谈、使用效率实验或企业运营验证。历史截图和录屏保留当时的版本和问题，当前界面以在线体验为准。

## 本地运行

使用 Python 3.13，在项目根目录执行。可将 .env.example 复制为 .env 并填写自己的 DeepSeek 密钥。无需密钥也能复核。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe review_app.py
```

[本地工作台](http://127.0.0.1:8770/) 用 SQLite 单文件数据库保存人工决定。运行 python -m unittest discover -s tests 可离线测试，python -m product.build_review_demo 从审查过的快照生成静态工作台。

Streamlit 服务端配置见[开发说明](product/05-development.md)。请勿输入隐私，启用前使用单独的低余额账户并检查用量。

## 许可证

- **项目代码。** 原创项目代码及随附的软件文档采用 MIT 许可证，版权归 `studing-endless`（2026 年）。第三方依赖适用各自的许可证。[MIT 许可文件](LICENSE)
- **Amazon 数据与派生展示。** Amazon 挑战赛数据由 AWS 开放数据登记页发布，按 CC BY-NC 4.0 提供，使用和分享须遵守署名、非商业性使用等条款。路线样本清单、离线模拟指标和截图包含来自该数据的派生内容，MIT 授权不覆盖这些内容。公开文件只包含复现所需的公开路线标识、选样元数据与展示材料。原始数据从官方来源单独获取。[AWS 数据登记页](https://registry.opendata.aws/amazon-last-mile-challenges/) · [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)
