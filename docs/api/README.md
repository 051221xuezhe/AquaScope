# AquaScope 单图预测接口（A）

**接入版本**　[A 服务](../../backend/service.py) 默认调用组长的 [Cascade.predict](../../backend/cascade.py)（上游 `51e3c85`）。启动、示例与错误码见下文。另见[交接说明](handoff.md)和[后端测试记录](tests.md)。

**与任务单的差异**　实际阈值为 `0.75`，两个物种分类字段均为 `null`。A 保留组长返回的最终结果。按任务单使用 `0.50` 和物种分类仍需上游提供相应候选框及分类信息。

## 本地启动与检查

在仓库根目录用 PowerShell 执行。已有 Python 3.12 虚拟环境时跳过第一行。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r backend/requirements-lock.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_prediction_api.py
```

以上命令即可完成无显卡接口测试。真实识别还需按[项目说明](../../README.md)安装推理依赖并还原权重。以下以 Windows 和 CUDA 12.6 为例，已安装和还原时直接执行最后一行。

```powershell
uv pip install --python .venv/Scripts/python.exe --torch-backend cu126 -r requirements-cu126.txt
.\.venv\Scripts\python.exe models/routed-parts/restore.py
.\.venv\Scripts\python.exe -m backend.service
```

后端默认监听 `127.0.0.1:8000`。按 Ctrl+C 停止。可将 [配置示例](../../backend/.env.example) 复制到 `backend/.env` 并修改。进程环境变量优先，修改后重新启动。

| 变量 | 默认值 | 作用 |
|---|---|---|
| `AQUASCOPE_MODEL_DIR` | `models` | 交给模型加载函数的权重目录，相对路径从仓库根目录解析 |
| `AQUASCOPE_PORT` | `8000` | `python -m backend.service` 使用的端口 |
| `AQUASCOPE_LOADER` | `backend.cascade:Cascade` | 可信的本地 Python 加载函数或类，格式为 `包.模块:入口名`。显式设为空字符串可停用推理。 |
| `AQUASCOPE_PREDICT_METHOD` | `predict` | 返回对象的公开单图方法名。使用其他可调用入口时可留空。 |

上游 `backend.main:app` 也提供预测接口。要使用 A 的配置、请求编号和日志，启动 `backend.service` 即可，同一端口只启动一个服务。[A 依赖](../../backend/requirements.txt)沿用原锁文件并增加配置读取依赖。原锁文件更新后，在根目录执行以下命令重新生成 A 的锁文件并回归测试。

```powershell
uv pip compile --python .venv/Scripts/python.exe backend/requirements.txt --no-header --no-annotate -o backend/requirements-lock.txt
```

## B、C 共用样例

这三份文件仅包含响应体。模拟网络请求时另设表中的 HTTP 状态，避免把模型失败显示成空结果。

| 场景 | HTTP | JSON | 期望行为 |
|---|---:|---|---|
| 目标和干扰物同图 | 200 | [predict-cascade.json](examples/predict-cascade.json) | 640 × 480，目标 2 个、干扰物 1 个。左框贴左边缘，右框贴右下角 |
| 正常识别，无框 | 200 | [predict-cascade-empty.json](examples/predict-cascade-empty.json) | 清空旧框，两个计数为零 |
| 模型未就绪 | 503 | [predict-unavailable.json](examples/predict-unavailable.json) | 展示错误原因，允许重试 |

## 请求与响应

`POST /api/predict` 使用 `multipart/form-data`。字段 `file` 必须包含一张静态 PNG、JPEG、WebP 或 BMP。浏览器使用 FormData 时让浏览器生成带 boundary 的 Content-Type。服务按实际文件内容解码，不依赖文件名后缀。上传内容不存入项目目录。

```powershell
# 将路径替换为本机样图，-i 显示状态码和 X-Request-ID
curl.exe -i -F "file=@sample.png" http://127.0.0.1:8000/api/predict
```

| HTTP 200 字段 | 类型 | 含义 |
|---|---|---|
| `width`、`height` | 正整数 | EXIF 方向校正后的原图尺寸 |
| `threshold` | 数值 | 当前模型的检测分数下限为 0.75，包含边界 |
| `boxes` | 数组 | 最终保留框，无框时为 `[]` |
| `boxes[].id` | 正整数 | 本次响应内唯一，从 1 开始，换图后不复用旧标记 |
| `boxes[].xyxy` | 四个数值 | 左、上、右、下像素边界，原点在左上角。右、下边界可等于图片宽、高。B 按实际图像显示区域缩放并处理留白 |
| `boxes[].label` | 字符串 | `target` 或 `non-target` |
| `boxes[].score` | 数值 | 0 到 1 之间的检测置信度 |
| `boxes[].class_name`、`boxes[].class_score` | 字符串和数值，或均为 null | 当前模型对两类框都返回 null，没有物种结论 |
| `boxes[].verifier` | 字符串或 null | 目标框的复核模型为 joint-13 或 joint-11，干扰物为 null |
| `rejected_boxes`、`duplicate_boxes` | 坐标数组 | 分别存放被复核剔除和去重的框，均不计入两类总数 |
| `target_count`、`non_target_count` | 非负整数 | 两类保留框各自的数量。手动待复核标记不改变计数，不推算群体内细胞数 |

### 失败与排障

错误体为 `{"detail":"原因"}`。每次请求均返回 `X-Request-ID`，按该值在启动终端查询同一行中的 `duration_ms`、`status` 和 `error_type`。排障时只需提供请求编号，不要附图片内容或私有路径。

| HTTP | 触发条件 |
|---|---|
| 400 | 空文件、已损坏的受支持图片、长宽比超过 1000 或请求解析失败 |
| 413 | 文件超过 32 MiB 或超过 2400 万像素 |
| 415 | 不支持的图片格式或多帧图片 |
| 422 | 缺少文件、上传字段错误或同时提供多个文件 |
| 503 | 图片合法，但推理函数尚未绑定或模型初始化失败 |
| 500 | 推理异常或输出不符合接口约定 |

## C 的就绪检查

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

- HTTP 200 且 `status="ok"` 表示服务可以访问，`GET /api/datasets/fmpd` 可独立使用。
- 只有 `model_loaded=true` 才能开始真实识别验收。为 false 时检查启动日志。检查依赖、模型目录和权重，修正后重启。
- 无显卡测试通过应用工厂注入替代函数。正常启动不读取固定样例。接口结构见运行时的 `/docs`。

## A 与组长的交接点

[应用工厂](../../backend/service.py) 在启动时通过 [适配器](../../backend/model_adapter.py) 加载指定入口。仅在本机配置可信模块，页面请求不能指定模块路径。测试直接注入 `create_app(loader=...)` 时优先使用注入的加载函数。

默认启动时，每进程初始化一次 `Cascade(权重目录)`。每次请求调用 `predict(PIL RGB 图像)`，服务检查原图尺寸、坐标、标签、编号和计数，保留组长已完成的分流、复核和去重结果。

测试另保留任务单的原始检测输入 `InferenceResult`。这条路径还原缩放与填充、过滤低于 0.50 的框并计数，对应[任务单混合样例](examples/predict-success.json)及[空样例](examples/predict-empty.json)。这两个样例只用于该输入格式的回归测试。
