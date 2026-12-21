# AquaScope

水生浮游植物显微图像识别与计数课程项目。当前版本仅处理静态图片，目标是将独立目标、群体、非目标干扰和待复核项分别统计。

## Windows 快速启动

安装 [uv](https://docs.astral.sh/uv/) 和 Git 后，在 PowerShell 运行以下命令。已有仓库可直接在根目录运行最后一行。

```powershell
git clone https://github.com/shenmu-rua/AquaScope.git
cd AquaScope
.\start-aquascope.cmd
```

首次启动会创建 Python 3.12 虚拟环境、还原三个模型并联网安装 CPU 推理依赖。已有完整环境会直接复用。也可双击启动脚本。Windows x64 上使用支持 CUDA 12.6 的 NVIDIA 显卡时，运行 `.\start-aquascope.cmd cu126` 安装 GPU 版本并启动。两种方式都只监听本机，按 Ctrl+C 停止。

## 单图预测

打开[健康检查](http://127.0.0.1:8000/api/health)，确认 `model_loaded` 为 `true`。在 [API 文档](http://127.0.0.1:8000/docs) 展开 `POST /api/predict`，点击 **Try it out**，选择图片并点击 **Execute**。也可将下方的 `sample.jpg` 换成自己的图片，在另一个 PowerShell 窗口运行。

```powershell
curl.exe -F "file=@sample.jpg" http://127.0.0.1:8000/api/predict
```

```mermaid
flowchart TD
    A[原始显微镜图片] --> B[joint-07 P2 检测]
    B --> C{目标候选框面积占原图比例}
    C -->|小于 1%| D[joint-13 复核]
    C -->|大于等于 1%| E[joint-11 复核]
    D --> F[小目标去重]
    F --> G[合并最终结果]
    E --> G
```

输入支持静态 PNG、JPEG、WebP 或 BMP，上限为 32 MiB 和 2400 万像素。坐标以校正 EXIF 方向后的原图为准。P2 检测阈值为 0.75。面积小于原图 1% 的目标候选框由 joint-13 复核并去重，面积大于或等于 1% 的由 joint-11 复核。

- `boxes` 包含最终目标框与 P2 直接检测到的干扰框，分别计入 `target_count` 和 `non_target_count`。每框的 `score` 为 P2 分数，`verifier` 标出目标复核模型。
- `rejected_boxes` 和 `duplicate_boxes` 分别记录被过滤与去重的候选框，均不计入上述两项。两个复核器只做干扰判别，`class_name`、`class_score` 均为 null。

## Python 调用和离线导出

在仓库根目录中使用已安装依赖的 Python。多张图片可以复用同一个模型实例。[推理代码](backend/cascade.py) 不依赖训练脚本、Colab 或原始数据集。

```python
from PIL import Image, ImageOps
from backend.cascade import Cascade

model = Cascade()
with Image.open("sample.jpg") as image:
    result = model.predict(ImageOps.exif_transpose(image))
print(result["target_count"], result["boxes"])
```

运行 `.\.venv\Scripts\python.exe -m backend.cascade sample.jpg`，可在 `experiments/local-routed/` 获得 JSON 和带框图片。绿色为保留目标，蓝色为干扰，橙色为过滤框，紫色为重复框。

## 手动安装与测试

使用 Python 3.12。在空环境运行以下命令即可启动，Linux 或 macOS 将 `.venv\Scripts\python.exe` 换成 `.venv/bin/python`。Windows 也可直接运行 `.\start-aquascope.cmd setup` 完成安装和还原。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe models/routed-parts/restore.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

仓库包含全部 62 个权重分块。还原需额外预留约 244 MiB，无需 Git LFS。模型加载时会核对 SHA-256。缺少权重或校验失败时预测返回 503，健康检查仍可用。详见[权重路径和故障排查](models/routed-parts/README.md)。`requirements-lock.txt` 仅锁定基础 API 依赖，单独安装它无法预测。

## 本地图片检测与复核

前端基于 Vue 3、TypeScript 和 Vite，默认使用 [本机 5173 端口](http://127.0.0.1:5173/)。上传单张静态图后调用 `POST /api/predict`，展示目标数、干扰数、阈值与 EXIF 校正后的原图尺寸；可在图上绘框补充"待复核"标记，并确认或删除。手动标记不改变两类自动计数。重新检出时先运行 `npm.cmd --prefix frontend ci` 安装依赖。

```powershell
npm.cmd --prefix frontend run dev
```

前端提供 PNG、JPEG、WebP、BMP；FMPD 原图为 TIFF，需先导出受支持的预览图。开发与预览模式都把 `/api` 代理到后端，可用 `AQUASCOPE_API_BASE` 覆盖。

## 质量与复现（成员 C）

三类环境用一条命令区分：普通测试、CPU 演示、显卡演示。脚本只停止自己启动的进程，端口冲突会打印占用 PID 与换端口示例。

```powershell
scripts\setup.ps1 -Mode test      # 只装接口依赖与前端依赖，不还原权重
scripts\setup.ps1 -Mode demo      # CPU 推理：装 requirements.txt 并还原权重
scripts\setup.ps1 -Mode demo -Cuda  # 显卡演示：装 requirements-cu126.txt

scripts\start.ps1 -Mode demo -Detach   # 启动前后端，就绪后打印页面地址
scripts\start.ps1 -Status              # 查看端口与模型状态
scripts\start.ps1 -Stop                # 停止本脚本启动的进程

scripts\ci.ps1                         # 与 GitHub Actions 对齐的四项检查
scripts\acceptance.ps1 -WithBrowser    # 六张样图 + 八张负样本 + 页面计数核对
npm.cmd --prefix frontend run e2e       # 浏览器端到端（固定响应，不需要后端）
```

| 文档 | 内容 |
|---|---|
| [演示清单](docs/演示清单.md) | 演示步骤、核对点、版本信息 |
| [验收记录](docs/验收记录.md) | 本轮六样图/八负样本数据与问题交接 |
| [发布演练](docs/发布演练.md) | 干净检出、安装、启停、复跑记录 |
| [已知问题与恢复步骤](docs/已知问题与恢复步骤.md) | 按现象排查与恢复 |
| [接口与样例](docs/api/README.md) | A 的接口契约与固定响应 |
| [答辩讲稿](docs/C-答辩讲稿.md) / [答辩页](docs/答辩/C-测试与实验分析.pptx) | 成员 C 的答辩材料 |

前端组件测试 26 项、端到端 14 项，后端接口测试 26 项；CI 中任一失败会标出具体步骤。测试与验收都不需要显卡，真实识别需要权重。

## 项目结构

| 路径 | 内容 |
|---|---|
| frontend/ | 检测、计数与人工复核工作台 |
| backend/ | FastAPI 接口 |
| data/manifests/ | FMPD 原图划分与逐图筛选结果 |
| data/raw/、data/processed/ | 原始图像和处理结果，本地保存 |
| annotations/review/ | 待复核的形态预标注 |
| scripts/ | 数据核查和候选图片配对脚本 |
| training/ | Colab 数据准备、模型训练和评估脚本 |
| models/ | 本地 joint-07、11、13 推理权重和旧版 joint-03 自检权重 |
| experiments/ | 本地实验记录 |
| tests/ | 基础测试 |
| docs/ | 数据说明和论文图版对照 |

## 在 Colab 准备训练

用 CPU 打开 [01 数据准备](training/01_AquaScope_prepare.ipynb)，将 FMPD 下载到 Colab 临时磁盘，校验、裁剪后保存到个人 Google Drive。完成后可断开 CPU 运行时。

[02 A100 训练](training/02_AquaScope_A100.ipynb) 默认关闭训练和测试。两份笔记本均内置所需脚本，无须上传仓库。详见[数据划分、开关和断点说明](training/README.md)。

当前使用 [07 联合训练](training/07_AquaScope_joint_v3.ipynb) 和 Drive 上的 joint-v3 缓存。训练、验证、测试分别有 2,379、333、333 张，另有 8 张负样本。分组及重复检查见[数据核查记录](docs/dataset-audit.md)。[04 海水数据准备与 EMDS-7 核查](training/04_AquaScope_extend.ipynb) 与 [05 第二版联合训练](training/05_AquaScope_combined_A100.ipynb) 保留用于复现旧版划分。

## 课程目标

先按原图隔离训练、验证、测试数据，再进行目标裁剪。使用三个及以上的独立分类网络进行比较，报告 Macro-F1、检测精度、单图计数误差和干扰物误检。将一个可辨认的群体统计为一个群体，内部细胞数量未知时留空。训练环境与 API 环境分开维护。

详见[数据使用说明](docs/data.md)。
