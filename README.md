# AquaScope

水生浮游植物显微图像识别与计数课程项目。当前版本仅处理静态图片，目标是将独立目标、群体、非目标干扰和待复核项分别统计。

## 本地启动

在项目根目录打开 PowerShell。后端使用 Python 3.12，开发依赖安装到本地 `.venv`。首次检出可运行以下命令创建环境。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-lock.txt
```

运行测试和本地 API。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

[API 文档](http://127.0.0.1:8000/docs)中可查看健康状态和淡水数据标注索引。当前没有加载识别模型。索引中的 293 张图片是数据集记录，原始图像需另行获取。

## 本地图片预览

在项目根目录另开一个 PowerShell 窗口。前端基于 Vue 3、TypeScript 和 Vite，默认使用 [本机 5173 端口](http://127.0.0.1:5173/)。初始化后可直接启动，重新检出时先运行 `npm.cmd --prefix frontend ci` 安装依赖。

```powershell
npm.cmd --prefix frontend run dev
```

前端当前提供 PNG、JPEG、WebP、BMP 预览。FMPD 原图为 TIFF，浏览器预览暂未支持该格式。图片预览独立于后端运行。

## 项目结构

| 路径 | 内容 |
|---|---|
| frontend/ | 静态图像预览工作台 |
| backend/ | FastAPI 接口 |
| data/manifests/ | FMPD 原图划分与逐图筛选结果 |
| data/raw/、data/processed/ | 原始图像和处理结果，本地保存 |
| annotations/review/ | 待复核的形态预标注 |
| scripts/ | 海水与淡水候选图片配对脚本 |
| training/ | Colab 数据准备、A100 训练和评估脚本 |
| models/、experiments/ | 本地权重和实验记录的预留目录 |
| tests/ | 基础测试 |
| docs/ | 数据说明和论文图版对照 |

## 在 Colab 准备训练

用 CPU 打开 [01 数据准备](training/01_AquaScope_prepare.ipynb)，将 FMPD 下载到 Colab 临时磁盘，校验、裁剪后保存到个人 Google Drive。完成后可断开 CPU 运行时。

[02 A100 训练](training/02_AquaScope_A100.ipynb) 默认关闭训练和测试。两份笔记本均内置所需脚本，无须上传仓库。详见[数据划分、开关和断点说明](training/README.md)。

当前使用 [07 联合训练](training/07_AquaScope_joint_v3.ipynb) 和 Drive 上的 joint-v3 缓存。训练、验证、测试分别有 2,379、333、333 张，另有 8 张负样本。分组及重复检查见[数据核查记录](docs/dataset-audit.md)。[04 海水数据准备与 EMDS-7 核查](training/04_AquaScope_extend.ipynb) 与 [05 第二版联合训练](training/05_AquaScope_combined_A100.ipynb) 保留用于复现旧版划分。

## 课程目标

先按原图隔离训练、验证、测试数据，再进行目标裁剪。使用三个及以上的独立分类网络进行比较，报告 Macro-F1、检测精度、单图计数误差和干扰物误检。将一个可辨认的群体统计为一个群体，内部细胞数量未知时留空。训练环境与 API 环境分开维护。

详见[数据使用说明](docs/data.md)。
