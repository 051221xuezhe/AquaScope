# 组员 A 后端交接

**适用分支**　`feat/backend-prediction`。原有入口与原始依赖文件保持不变。使用 [A 的启动说明](README.md) 和 [测试报告](tests.md)。

## B 需要的接口

前端通过相对路径 `/api/predict` 提交一个 `file` 字段，浏览器自行生成 multipart 边界。先读 HTTP 状态，再解析 JSON。失败时清空上次结果，并保留响应头 `X-Request-ID` 供排查。

| 预期 | 样例与验收点 |
|---|---|
| 正常显示 | [混合框](examples/predict-cascade.json) 含一张 640 × 480 图。左框起点 x=0，右框右下角为 (640,480)，应贴合实际图片边界。 |
| 正常空结果 | [无框](examples/predict-cascade-empty.json) 返回 200，两类计数为零。 |
| 模型未就绪 | [未就绪](examples/predict-unavailable.json) 需同时模拟 HTTP 503。此时只显示失败原因，不能显示为零目标。 |

服务端已处理 EXIF 方向，响应坐标使用校正后的原图尺寸。页面按实际显示尺寸缩放并加上图片留白偏移。每张图重新编号。复核标记仅属于页面状态。

## C 需要的命令

从项目根目录执行。新目录先执行 `uv venv --python 3.12 .venv`。以下命令仅安装接口测试依赖。需要真实推理时，在启动前按[启动说明](README.md#本地启动与检查)补齐推理依赖并还原权重。

```powershell
uv pip install --python .venv/Scripts/python.exe -r backend/requirements-lock.txt
uv pip check --python .venv/Scripts/python.exe
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_prediction_api.py -v
.\.venv\Scripts\python.exe -m backend.service
```

默认端口 8000。启动脚本如需自定义端口，向子进程传入 `AQUASCOPE_PORT`。进程环境变量优先于 `backend/.env`。另一终端执行以下检查。

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

普通服务检查等待 HTTP 200 和 `status=ok`。真实识别验收还须有 `model_loaded=true`。当前模型的 `threshold=0.75`，物种字段为 `null`。仅 `boxes` 参与计数。

## 运行架构

启动 `backend.service` 后三个模型常驻，CUDA 默认在同图两组均非空时并行复核。设置 `AQUASCOPE_PARALLEL=0` 后重启可恢复原串行路径。组长的 `backend.main:app` 入口保持原样。

```mermaid
flowchart LR
  B[网页] -->|一张图片| A[FastAPI 服务]
  A --> I[格式与方向校正]
  I --> P[预测调用接口]
  P --> D[joint-07 检测与面积分流]
  D --> S[joint-13 小框复核]
  D --> G[joint-11 大框复核]
  S --> U[小框去重]
  U --> M[按原顺序合并]
  G --> M
  T[测试替代函数] -. 仅测试注入 .-> P
  M --> V[响应字段校验]
  V -->|JSON| B
  A --> L[请求编号与日志]
  A --> H[健康检查与数据索引]
```

## 一次识别的请求顺序

```mermaid
sequenceDiagram
  participant B as 网页
  participant A as A 服务
  participant P as 预测函数
  B->>A: POST /api/predict
  A->>A: 分配请求编号并检查图片
  alt 文件无效
    A-->>B: 400、413、415 或 422
  else 推理未就绪
    A-->>B: 503 和 detail
  else 可推理
    A->>P: 校正方向后的 RGB 图
    P-->>A: 最终框、原图坐标和计数
    A->>A: 校验尺寸、框和计数
    A-->>B: 成功返回 200，异常返回 500
  end
  A->>A: 记录编号、耗时、状态码、错误类型
```

## 加载与恢复

```mermaid
stateDiagram-v2
  [*] --> 初始化
  初始化 --> 未就绪: 未绑定或加载失败
  初始化 --> 已就绪: 返回可调用预测函数
  未就绪 --> 退出: 修正配置并停止进程
  已就绪 --> 退出: 停止进程
  退出 --> 初始化: 重启并重新加载
  退出 --> [*]
```

同一服务进程在启动时尝试加载一次，后续请求复用。缺少权重时可将 `AQUASCOPE_MODEL_DIR` 改回正确位置并重启。显式留空 `AQUASCOPE_LOADER` 会禁用推理。删除这一配置行即可恢复默认入口，重启后生效。

## 故障演示与排查

在 Windows 的 PowerShell 中使用下列命令，向默认端口发送内容损坏的 PNG。无需真实图片或模型。

```powershell
'bad-png' | curl.exe -sS -i -F "file=@-;filename=bad.png;type=image/png" http://127.0.0.1:8000/api/predict
```

从响应头复制请求编号，在服务终端中查找同一编号。应看到 `status=400 error_type=InvalidImage`。日志中不应出现文件内容、本机目录或提交的原始文件名。

| 情况 | 排查方法 |
|---|---|
| 404 | 打开 /docs，确认启动的是 backend.service，且文档中有 /api/predict。 |
| 413 或 415 | 检查像素数、实际编码与帧数。TIFF 原图需先准备受支持的单帧预览图。 |
| 422 | 检查字段名是否为 file，确认只附一个文件。 |
| 503 | 对照启动日志和健康检查。区分未绑定加载器和真实权重加载失败。 |
| 500 | 按编号区分 PredictorError、ValidationError 等。核对预测输出的坐标、分类字段与标签，避免把内部报错传给页面。 |

## 联调边界

后端已用真实权重和合成图核对输出，并验证无效目录恢复流程。仍需与 B 用同一张真实显微图核对脚本、API 和页面，与 C 现场演示缺权重和恢复。A 负责定位、修复后端问题。
