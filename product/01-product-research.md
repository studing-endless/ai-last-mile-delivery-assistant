# 发车前，为什么还要复核路线？

配送规划员已经有两份送货顺序。假如换了顺序能少开 18 分钟，他还需要知道车到了能不能开始交付。商家约定的接收时段叫**时间窗口**。早到可能等，晚到则可能赶不上。

## 证据从哪里来

- **公开数据**。[Amazon 挑战赛](https://registry.opendata.aws/amazon-last-mile-challenges/)训练集有 6,112 条历史路线。[数据论文](https://www.amazon.science/publications/2021-amazon-last-mile-routing-research-challenge-data-set)说明数据来源与匿名处理。历史顺序来自记录，两套方案的耗时均按相同方法估算。
- **本项目观察**。[12 条固定样本](../evals/results.md)全部缩短了预计行驶时间，仍有 2 条预计总作业变长。3 条出现新增模拟风险。这两类可重叠。样本小，不能推算整个行业的异常率。
- **使用者假设**。我们推测规划员需要先找到异常，再向同事解释取舍。没有实际访谈，尚不清楚他们每天复核多少次、愿意等待多久。

## 同类产品怎样帮助人做决定

以下是调研时阅读公开资料所得，未在企业现场实测。厂商案例仅用于理解工作方式。

| 产品或案例 | 规划员能做什么 | 本项目采取的做法与边界 |
|---|---|---|
| [Route4Me 路线比较](https://support.route4me.com/compare-routes-side-by-side-routes-map/) | 并排比较路线，核对行驶、服务和等待 | 一张表对齐分项，在下方解释哪个站在等。没有实时车辆位置 |
| [Descartes 的 ArrowXL 案例](https://www.descartes.com/resources/knowledge-center/arrowxl-jp-home-optimises-last-mile-delivery-and-unlocks-capacity) | 发布计划前集中处理例外 | 把需要马上处理的风险放前面，把没法判断的任务分开。未照搬大件配送的工时规则 |
| [菜鸟运输优化](https://tech.cainiao.com/productv2/ProductIndex/320) | 综合门店接收时段、载重和司机工时 | 展示能核实的时段风险。样本不能证明车辆容量、排班或客户损失 |
| [Oracle 情景比较](https://docs.oracle.com/en/cloud/saas/transportation/27a/otmol/modeling_network/actions/scenario_output_compare.htm) | 对照不同规划情景的结果 | 每次决定绑定当时的方案和数据。一次只比较两套 |

因此优先解决三个问题：哪里异常、为什么、现在能做什么。具体取舍见[需求规划](02-product-requirements.md)。
