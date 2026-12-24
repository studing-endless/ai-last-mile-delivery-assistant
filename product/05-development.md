# 开发说明｜从页面追到数据

先打开[工作台](https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/)查看 B。页面上的数字来自已保存的模拟结果。无需重新规划或调用模型。

| 要查什么 | 入口与处理 |
|---|---|
| 时间如何得到 | [路线规划](../src/route_optimizer.py)只优化行驶。再用[时程模拟](../src/schedule_evaluator.py)按顺序计算到达、等待、服务和返回。正式页面读取结果，不实时求解 |
| 窗口证据 | [统一窗口比较](../src/window_review.py)读取各站服务开始时刻、包裹窗口和冲突标记。预置案例及示例用 `python -m product.rebuild_window_review` 从匹配原始路线复算，Excel 和试算共用比较函数 |
| 资格和版本 | [复核规则](../src/review_service.py)分别检查两套方案，计算差异，以 revision 标识证据版本。输入变化后重新复核 |
| 公开演示 | [页面](review_app/workbench.js)负责展示和确认。[会话适配](review_app/session.js)用浏览器临时存储保存选择和理由。不可作为可信审计日志 |
| 本地持久版 | [本机入口](../review_app.py)只接受本机访问。读取 /api/state，向 /api/decisions 提交任务、版本、方案、理由。版本冲突返回 409，选项或理由错误返回 422。决定及当时证据写入 SQLite 单文件数据库 |
| 导入与校验 | [Excel 读取](../src/import_delivery.py)只在本机工作台启用。检查两套顺序、包裹、时区和双向行驶数据，通过后生成复核任务 |
| 试算 | [识别调整条件](../src/trial_ai.py)与[重新计算时程](../src/what_if.py)分开。页面回放读[已核验示例](review_app/trial_examples_v11.json)，不调用模型 |
| 页面与交接 | 修改工作台源文件后运行 `python -m product.build_review_demo`。先检查是否缺资料，再按风险和用时排列。只归档人工核对的报告 |
| 模型 | [分析程序](../src/advisor.py)调用 DeepSeek，使用[只读查询](../src/review_ai.py)。服务端补齐时间与窗口数据，按规则提供排序。旧评估使用的 answer 函数不代表当前 consult 的表现 |
| Streamlit | [独立服务端页面](../app.py)用当前会话保存决定，独立于本地数据库。支持下载决定，配置模型后可另存报告 |

## 复现公开页面

按[安装说明](../README.md)准备 Python。在仓库根目录运行以下命令。

~~~powershell
.\.venv\Scripts\python.exe -m product.build_review_demo
.\.venv\Scripts\python.exe -m unittest discover -s tests
~~~

生成器读取 [固定快照](review_app/snapshot.json)，把页面、样式和数据写入 docs/review/index.html。静态版用预先算好的资格，不调用本机接口。不要直接双击模板文件。测试通过后核对生成结果与发布版本，避免手改两套数据。

## 配置和排查

本地仅需在根目录 .env 设置 DEEPSEEK_API_KEY。模型固定为 deepseek-flash。公开服务不提供付费对话。Streamlit 从服务端环境或 Secrets 取密钥，禁止写入静态资源。本地补证请求使用 /api/evidence；仅能补入原汇总对应的六类字段，通过规则校验后保存为新版本。限流仅适用于 Streamlit，单进程每日 40 轮、每会话 6 轮，全局间隔 3 秒、会话间隔 8 秒。重启会影响计数。每轮最多两次模型请求，每次超时设置 20 秒，不自动重试。

遇到数字不同，先核对任务、版本、单位和来源。遇到模型不可用，回详情看证据。不要把旧版模型测试脚本当作免费回归测试。
