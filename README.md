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
| training/、models/、experiments/ | 训练代码、权重和实验记录的预留目录 |
| tests/ | 基础测试 |
| docs/ | 数据说明和论文图版对照 |

## 课程目标

先按原图隔离训练、验证、测试数据，再进行目标裁剪。使用三个及以上的独立分类网络进行比较，报告 Macro-F1、检测精度、单图计数误差和干扰物误检。将一个可辨认的群体统计为一个群体，内部细胞数量未知时留空。训练环境与 API 环境分开维护。

详见[数据使用说明](docs/data.md)。
