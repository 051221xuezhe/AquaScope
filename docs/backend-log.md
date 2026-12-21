# AquaScope 后端工程日志（组员 A）

[工程实施清单](backend-plan.md) 跟踪待办和验收条件。本日志按时间追加实际操作、改动原因、验证结果和遗留问题。日期采用北京时间（UTC+8）。

## 2026-12-21 · 初始化仓库与开发环境

**起点**　`main` 分支，基线提交 [`03b42b0`](https://github.com/shenmu-rua/AquaScope/commit/03b42b04b7b45ab120b2533773e1dc3c7b42886e)。以下记录根据本次操作输出和本地文件时间回填。

### 01　建立个人 Fork 和本地仓库

- 从 [小组仓库](https://github.com/shenmu-rua/AquaScope) 创建 [个人 Fork](https://github.com/yiling10-creature/AquaScope)，克隆到本机桌面的 `AquaScope` 目录。
- 将 `origin` 指向个人 Fork，`upstream` 指向小组仓库，供后续同步。
- 首次克隆因本机 GitHub 代理不可用而失败。直连验证成功后，仅为本仓库设置空的 `http.https://github.com/.proxy`，保留全局配置。
- 克隆完成时，本地 `main`、`origin/main` 与上游 `main` 指向同一提交，工作区干净。

### 02　建立独立环境并验证基线

系统默认 Python 来自 Anaconda。为避免依赖混用，使用 uv 管理的 CPython 3.12.16 创建项目内 `.venv`，关闭系统包继承。前端复用本机 Node.js 22.23.4 和 npm 10.9.9，依赖只安装在 `frontend/node_modules`。

| 验证项 | 执行方式 | 当时的结果 |
|---|---|---|
| 后端依赖 | `uv pip sync` 按 [锁文件](../requirements-lock.txt) 同步，执行 `uv pip check` 并比对 `uv pip freeze` | 18 个包版本全部一致，兼容性检查通过 |
| 后端回归 | `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` | 17 项通过，0 项失败 |
| 前端安装与构建 | `npm.cmd --prefix frontend ci --ignore-scripts --no-audit --no-fund`，再运行 `npm.cmd --prefix frontend run build` | 类型检查与生产构建通过 |
| 权重完整性 | 用项目解释器运行两次 [restore.py](../models/routed-parts/restore.py) | joint-07、joint-11、joint-13 首次还原，复查均通过 SHA-256 校验 |
| 接口连通性 | 临时启动 Uvicorn，访问 `/api/health`、`/api/datasets/fmpd` 和 `/docs`，检查后停止服务 | 均返回 200。索引含 293 条图像记录，健康检查返回 `model_loaded=false` |

**改动范围**　仅生成本地虚拟环境、前端依赖、构建产物和还原权重。已确认这些文件受 Git 忽略规则覆盖。源码和依赖锁文件保持原样。

**验证边界**　基线 [后端入口](../backend/main.py) 固定返回 `model_loaded=false`，尚未实现 `POST /api/predict`。上述检查没有运行真实推理，也没有验证 GPU 环境。

### 03　梳理任务与接口风险

对照三份任务单和[模型说明](../models/routed-parts/README.md)，将 A 的工作拆为 7 个阶段，预算合计 20 小时。新增 [后端工程实施清单](backend-plan.md)，列出交付物、验收条件和联调记录模板。

| 待确认事项 | 发现的问题 | 联调前需要的结论 |
|---|---|---|
| 检测分数 | P2 候选阈值为 0.75，任务单要求按检测分数 ≥ 0.50 计数 | 与组长明确两者是否为同一阶段的分数，以及 API 返回哪个分数 |
| 干扰物 | 复核会排除干扰物，接口要求展示并单独计数 | 确认推理函数能否返回干扰框、分数及去重结果 |
| 物种分类 | 现有复核模型不提供物种名称 | 确认分类模型、标签表和分类置信度来源 |
| 坐标 | 后端需输出校正方向后的原图坐标 | 确认推理函数返回的坐标系及缩放、填充信息 |

### 04　建立变更记录

- 新增 `docs/backend-log.md`，回填本次开发准备过程。在 `docs/backend-plan.md` 增加日志入口。
- 本次仅改动两份 Markdown 文档，未提交或推送。记录中的 `03b42b0` 是开发起点。
- **下一步**　先为 B、C 准备混合目标、无框和模型未就绪三份 JSON 样例。等待组长确认真实推理接口期间，可使用替代推理函数编写无显卡测试。

## 2026-12-21 · A 后端独立开发与无显卡验收

**分支**　`feat/backend-prediction`，从 `03b42b0` 建立。复跑原测试 17 项通过。组长原入口、原依赖清单、模型和训练代码均保持不变。

### 05　接口约定和共享样例 · 2272622

- 新增 [响应校验](../backend/schemas.py) 和 [三份共享样例](api/README.md)，覆盖混合框、空结果和模型未就绪。测试逐字段比对实际响应和样例。
- 保留任务单的 0.50 检测分数边界。只处理推理函数返回的框，不调整 P2 候选阈值，不自行推断分类名称。

### 06　服务与测试 · 87ad825

- 新增 [服务入口](../backend/service.py)、[图片处理](../backend/images.py)、[推理调用与坐标还原](../backend/prediction.py)。复用原健康信息和数据索引函数。加载器由应用工厂接收，替代推理仅存在于测试。
- 依赖单独放在 `backend/`，沿用根目录锁文件的 18 个版本，新增 python-multipart 和 python-dotenv。配置示例在 `backend/.env.example`。实际启动命令和就绪判断见 [接口文档](api/README.md)。
- 新增 [13 项无显卡测试](../tests/test_prediction_api.py)，覆盖方向、边缘框、缩放和填充逆变换、过滤边界、错误响应、单次加载与日志脱敏。单图解码保护上限暂定 4000 万像素，真实样图联调时核对。
- 在项目环境与独立干净环境分别执行 `python -B -m unittest discover -s tests`，两次均为 30 项通过、0 失败。独立环境按 A 的锁文件离线安装，20 个依赖通过 `uv pip check`。
- 启动临时本机服务实测健康检查、数据索引和 Swagger 均为 200。未绑定加载函数时，合法图片返回 503，损坏图片返回 400。两次响应的请求编号均能定位日志，未记录测试文件名或内容。验证后已停止服务。

**待交接**　组长提供可直接调用的加载函数、预测函数、标签表、输出约定及真实样图后再绑定。尚未验证真实模型恢复、脚本与网页计数一致性。未发送样例、推送分支或发起合并请求。

## 2026-12-21 · 接入组长提供的单图接口

- `ece784e` 隔离推理异常，避免在 HTTP 响应中公开内部路径。`f5a044c` 保留可配置加载入口。
- 同步上游 `51e3c85`。A 提交 `361fbbf` 默认加载 `backend.cascade:Cascade`，用原方法处理单图。保持上游源文件不变。文件上限 32 MiB、2400 万像素，长宽比上限 1000。
- 新增当前级联的[混合框](api/examples/predict-cascade.json)和[空结果](api/examples/predict-cascade-empty.json)样例，沿用[503](api/examples/predict-unavailable.json)。上游下限 0.75、物种字段为空，任务单 0.50 边界另由替代函数验证。
- 无 Torch 的 A 测试 24 项通过，项目回归 44 项通过。缺权重时收到 503，恢复后两张合成图与直接调用输出一致。命令及限制见[后端测试记录](api/tests.md)。
- 待与 B 核对真实显微图，与 C 完成现场故障演示。按本人要求不制作 PPT。

## 2026-12-21 · CUDA 双路复核与模型复用

- `6d696ea` 按要求在 A 调用层新增 [CUDA 并行调度](../backend/parallel_cascade.py)。同进程复用三模型和两条 CUDA 流，检测完成后分流，双路完成后合并。组长的 `backend/cascade.py` 和 `backend/main.py` 未改。
- `AQUASCOPE_PARALLEL=0` 可切回原函数。显存不足时串行重试复核，不重新加载模型。退出服务时回收线程池。
- 25 项无 Torch 接口测试和项目 49 项回归通过。五张合成图与原函数输出一致，加载一次。四张混合图的两条流时间区间有重叠。启动 `backend.service` 后，两次本地 HTTP 请求均为 200。详见[验证记录](api/tests.md)。

## 后续记录模板

每完成一项可独立验收的工作，在本模板上方追加一条记录。注明实际运行过的检查，未验证项保留待测状态。避免写入密钥、原始图片和本机私有路径。

```markdown
## YYYY-MM-DD · 工作主题

- 关联阶段与版本：清单阶段、分支、提交号或未提交
- 目的：本次要解决的问题
- 改动：文件路径、关键行为变化、对 B/C 或配置的影响
- 验证：运行命令、通过数、失败数、未覆盖场景
- 问题与处理：复现条件、解决方法、复测结果
- 下一步：待确认事项、负责人和验收条件
```
