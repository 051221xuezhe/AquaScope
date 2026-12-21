# AquaScope 单图预测接口（A）

**联调状态**　服务复用 [原后端](../../backend/main.py) 的健康信息和 FMPD 索引函数，新增入口为 [backend.service](../../backend/service.py)。当前尚未绑定组长的真实推理函数。默认服务下，合法图片得到 503，损坏或格式不支持的文件仍可验证。成功响应样例仅供 B、C 编写测试。

## 本地启动与检查

在仓库根目录用 PowerShell 执行。已有 Python 3.12 虚拟环境时跳过第一行。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r backend/requirements-lock.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m backend.service
```

后端默认监听 `127.0.0.1:8000`。按 Ctrl+C 停止。可将 [配置示例](../../backend/.env.example) 复制到 `backend/.env` 并修改。进程环境变量优先，修改后重新启动。

| 变量 | 默认值 | 作用 |
|---|---|---|
| `AQUASCOPE_MODEL_DIR` | `models` | 交给模型加载函数的权重目录，相对路径从仓库根目录解析 |
| `AQUASCOPE_PORT` | `8000` | `python -m backend.service` 使用的端口 |

原来的 `backend.main:app` 仍提供原有两个接口。C 的预测联调和无显卡测试使用上面的 A 入口与锁文件。[依赖输入](../../backend/requirements.txt) 引用原锁文件，新增上传解析和配置读取依赖。原锁文件更新后，在根目录执行以下命令重新生成 A 的锁文件并回归测试。

```powershell
uv pip compile --python .venv/Scripts/python.exe backend/requirements.txt --no-header --no-annotate -o backend/requirements-lock.txt
```

## B、C 共用样例

这三份文件仅包含响应体。模拟网络请求时另设表中的 HTTP 状态，避免把模型失败显示成空结果。

| 场景 | HTTP | JSON | 期望行为 |
|---|---:|---|---|
| 目标和干扰物同图 | 200 | [predict-success.json](examples/predict-success.json) | 640 × 480，目标 1 个、干扰物 1 个。左框贴左边缘，右框贴右下角 |
| 正常识别，无框 | 200 | [predict-empty.json](examples/predict-empty.json) | 清空旧框，两个计数为零 |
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
| `threshold` | 数值 | 任务单规定的检测分数下限 0.50，包含边界。按原始分数比较，不先四舍五入 |
| `boxes` | 数组 | 最终保留框，无框时为 `[]` |
| `boxes[].id` | 正整数 | 本次响应内唯一，从 1 开始，换图后不复用旧标记 |
| `boxes[].xyxy` | 四个数值 | 左、上、右、下像素边界，原点在左上角。右、下边界可等于图片宽、高。B 按实际图像显示区域缩放并处理留白 |
| `boxes[].label` | 字符串 | `target` 或 `non-target` |
| `boxes[].score` | 数值 | 0 到 1 之间的检测置信度 |
| `boxes[].class_name`、`boxes[].class_score` | 字符串和数值，或均为 null | 目标框具有分类名称和 0 到 1 的分类分数。干扰框的两项均为 null |
| `target_count`、`non_target_count` | 非负整数 | 两类保留框各自的数量。手动待复核标记不改变计数，不推算群体内细胞数 |

### 失败与排障

错误体为 `{"detail":"原因"}`。每次请求均返回 `X-Request-ID`，按该值在启动终端查询同一行中的 `duration_ms`、`status` 和 `error_type`。排障时只需提供请求编号，不要附图片内容或私有路径。

| HTTP | 触发条件 |
|---|---|
| 400 | 空文件、已损坏的受支持图片或请求解析失败 |
| 413 | 本服务设置的解码保护上限为 4000 万像素 |
| 415 | 不支持的图片格式或多帧图片 |
| 422 | 缺少文件、上传字段错误或同时提供多个文件 |
| 503 | 图片合法，但推理函数尚未绑定或模型初始化失败 |
| 500 | 推理异常或输出不符合接口约定 |

## C 的就绪检查

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

- HTTP 200 且 `status="ok"` 表示服务可以访问，`GET /api/datasets/fmpd` 可独立使用。
- 只有 `model_loaded=true` 才能开始真实识别验收。为 false 时检查启动日志。当前版本会显示 `loader_unavailable`，单独还原权重无法使其变为 true。
- 无显卡测试通过应用工厂注入替代函数。正常启动不读取固定样例。接口结构见运行时的 `/docs`。

## A 与组长的交接点

[应用工厂](../../backend/service.py) 的 `create_app(loader=...)` 接收加载函数，每个服务进程启动时调用一次。加载函数接收权重目录并返回可调用的单图预测函数。拿到组长入口后在 A 侧封装必要的输入输出转换，绑定到服务入口，直接调用组长的实现。

[预测结果结构](../../backend/prediction.py) 接收已校正方向的 RGB 图片对应的结果。组长负责模型预处理、检测、分流、复核和去重。若返回原图坐标，缩放系数默认为 1，填充默认为 0。若模型坐标经过缩放和填充，提供两轴缩放比例及左、上填充像素，后端按 `(模型坐标 - 填充) / 缩放比例` 还原一次。

真实联调前需确认最终检测分数与 P2 候选阈值 0.75 的关系、干扰物输出、目标物种标签和分类分数来源。接口的 0.50 过滤仅作用于推理函数已返回的框。未确认时不改模型参数，不将被去重的框计为干扰物，不编造物种名称。
