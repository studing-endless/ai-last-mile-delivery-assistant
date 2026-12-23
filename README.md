# AI配送方案复核助手

发车前，配送规划员需要判断新路线是否值得采用。**这个工具帮助规划员发现异常、核对原因、记录最终选择。**

[在线体验](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/) · [产品介绍](https://studing-endless.github.io/ai-last-mile-delivery-assistant/) · [服务端演示](https://ai-last-mile-assistant.streamlit.app/)

## 一分钟了解产品

情景 B 的两套方案配送同一批包裹，但新方案**少开 18 分 43 秒，反而晚收工 3 分 44.7 秒**。原因是 BP 站提前到达，额外等待 22 分 27.7 秒。

1. 从任务列表找到异常。
2. 查看用时对比、等待站点和时段风险。
3. 选择方案、填写理由，审核并保存交接报告，再回看或导出。

在线演示使用来自 3 条历史路线的 4 个复核情景。C 缺少资料，不能确认方案。所有决定均为模拟操作，不会发车。

## AI 如何参与

本地 DeepSeek 选择只读工具和分析意图。系统依据当前数据生成事实、条件建议及未知项，不把模型自由生成的事实直接写入报告。人工确认前，AI 不会保存或批准方案。

公开网页仅提供固定查询，不调用付费模型；本地可启用实时问答。[真实模型的历史测试](product/final-validation.md) · [最新改进与验收](product/10-evidence-closure.md)

## 产品设计与验证

| 阶段 | 材料 |
|---|---|
| 发现问题 | [原产品审计](product/00-current-product-audit.md) · [行业与竞品调研](product/01-product-research.md) |
| 确定需求 | [需求取舍](product/02-product-requirements.md) · [交互原型](product/03-prototype/README.md) · [PRD](product/04-prd.md) |
| 开发与测试 | [实现说明](product/05-development.md) · [功能验收](product/06-acceptance.md) |
| 迭代和复盘 | [早期模型测试](product/07-evaluation.md) · [真实测试录屏](https://studing-endless.github.io/ai-last-mile-delivery-assistant/#video) · [最新改进](product/10-evidence-closure.md) |

路线规划和模拟代码用于准备区分两套方案的证据，访客不会实时求解。尚未开展真实用户实验或验证实际物流效率。历史阶段的截图和实录标明所属版本，仅供复盘，不作为当前界面说明。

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
