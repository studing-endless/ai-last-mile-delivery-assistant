# AI配送方案复核助手

**送同一批包裹，为什么开车时间短了，收工却更晚？** 发车前，配送规划员要判断新方案是否值得采用。情景 B 的新路线少开 18 分 43 秒，却在 BP 站多等了 22 分 27.7 秒。其他用时不变，预计晚收工 3 分 44.7 秒。规划员可以保留原方案，也可以说明理由后选择新方案。

**[立即体验复核工作台](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/)** · [产品官网](https://studing-endless.github.io/ai-last-mile-delivery-assistant/) · [Streamlit 复核工作台](https://ai-last-mile-assistant.streamlit.app/) · [按角色阅读](product/09-review.md)

**[观看本地 DeepSeek 实录](https://studing-endless.github.io/ai-last-mile-delivery-assistant/#video)** · [复验结果与失败记录](product/final-validation.md#冻结前复验) · [产品开发过程](#产品从哪里来)

无需登录或安装。试着打开 B → 查看主要等待站点 → 选择方案并说明理由 → 回看并导出。截图编号见操作图解。决定只保留在当前浏览器会话，不触发发车。请勿输入私人信息。

[![四个复核情景来自三条历史路线](product/screens/queue.png)](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/)

[看图学操作](product/04-prd.md) · [运行与排错](product/05-development.md) · [逐项验收](product/06-acceptance.md)

**看证据，再决定。** 4 个情景来自 3 条路线。N 和 B 用同一条历史路线比较不同建议。R 能逐件核对哪些包裹可能错过允许配送时段。C 只有风险数量，缺少明细，不能提交。所有决定仅用于模拟。

## AI 如何参与复核

[服务端工作台](https://ai-last-mile-assistant.streamlit.app/)使用同一批任务。公网付费 AI 暂未开放。视频展示本地真实请求，页面里由程序提供排序和数字，演示决定不派车。浏览器静态版只做固定查询，不模拟实时对话。

- **查原因**　模型选择只读工具，程序补齐同版本时间与窗口证据。可以继续问等待来源、哪些改善假设需要验证。
- **核风险**　R 可逐件检查。C 缺明细，助手应说明已知与未知。方案资格由程序校验，只有人可以填写理由并确认。
- **写报告**　本地模型起草意见，程序附上数据。网页固定查询只生成说明。草稿需人工核对；可在选择页明确勾选，将审核后的报告与决定及证据共同导出。未勾选的草稿不会保存。首次测试出现过编造凭证、错误选择来源及任务排序失误。[真实测试与修复记录](product/final-validation.md)

## 产品从哪里来

| 过程 | 材料 |
|---|---|
| 发现问题 | [审计](product/00-current-product-audit.md)发现 11 次旧规划集中在同一路线，驳回没有记录最后选谁。[行业与竞品](product/01-product-research.md) |
| 选择范围 | [需求优先级](product/02-product-requirements.md) · [交互原型](product/03-prototype/README.md) · [产品需求文档](product/04-prd.md) |
| 实现与验证 | [开发记录](product/05-development.md) · [测试](product/06-acceptance.md) · [早期 DeepSeek 评估](product/07-evaluation.md) |
| 迭代与局限 | [页面及证据改进](product/09-review.md) · [体验计划](product/09-usability.md)。尚无真实用户效率实验 |

以上阶段材料按当时版本归档。4 个情景来自 3 条历史路线，R 是调序回放。路线规划与时程模拟代码用于准备分析证据，不对访客实时求解。

## 此分支产品改进
- **可信的 AI 辅助：** DeepSeek 选择证据和分析意图；事实、条件建议、未知项由程序生成并定位当前证据。模型自由文本不进入正式草稿，仍须人工核对。公开网页不调用付费模型。
- **异常闭环：** 受阻项可导出当次缺失证据清单；本地工作台可导入实际找回并人工注明来源的结构化证据，通过校验后生成可待复核的新版本。C 的实际资料仍然缺失，不预先补齐。
- **结果交接：** 同一比例尺对比用时，标出主要等待站点的到达—服务时序；人工审核的交接稿可随决定归档和导出。
- [改进验收与边界](product/10-evidence-closure.md)。此前真实 DeepSeek 结果仍保留，模拟回归不等于真实模型表现。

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
