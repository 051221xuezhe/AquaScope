# A 后端接口验证记录

2026-12-21，Windows，Python 3.12.16。A 的代码提交 `361fbbf`，组长的推理版本 `51e3c85`。

| 环境 | 命令 | 结果 |
|---|---|---|
| 仅安装 backend/requirements-lock.txt，无 Torch | `python -B -m unittest discover -s tests -p test_prediction_api.py` | 24 项通过 |
| 项目 .venv，含推理依赖 | `python -B -m unittest discover -s tests` | 共 44 项通过，含前述 24 项 |

两套环境的 `uv pip check` 均通过。[A 的用例](../../tests/test_prediction_api.py)覆盖上传格式与大小、方向校正、坐标还原、单次加载、错误响应和日志脱敏。替代函数验证 0.49 过滤、0.50 保留。模拟级联输出另验 0.75 边界、空分类、复核器、剔除框、重复框和计数一致性。

## 本机真实模型接入

通过 HTTPX 的 ASGI 接口调用 A 服务。以不存在的目录启动时，健康检查报告 `model_loaded=false`，合法 PNG 返回 503，请求编号 `0812eeb767ce45cca1b4e3ab637c0be4`。使用默认目录重新启动后，三模型加载成功，设备为 CUDA。

| 内存生成的 PNG | HTTP | 目标数 | 干扰物数 | 与直接调用 Cascade.predict 对比 |
|---|---:|---:|---:|---|
| 420 × 320 纯色图 | 200 | 0 | 0 | 完整 JSON 一致 |
| 420 × 320 椭圆图案 | 200 | 12 | 0 | 完整 JSON 一致 |

合成图仅验证后端能传递空结果和非空结果。真实显微图、网页与演示机联调待完成。启动及按编号排障见[交接说明](handoff.md)。
