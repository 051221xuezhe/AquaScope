# AquaScope · Colab 操作说明

## 已有云端数据时如何选择

| 入口 | 用途 |
|---|---|
| 02 | 单独复现淡水基线 |
| 03 | 审核 PMID2019 的 VOC 标注 |
| 04 | 按 03 输出的 priority_multiclass.csv 打包海水样本，另行核查 EMDS-7 |
| 05 | 联合训练，默认关闭，独立的 joint-02 实验目录 |
| 06 | 单独复查 EMDS-7，输出逐图清单，不加入训练 |
| 07 | 使用 joint-v3 原图分组划分与 CPU 预处理缓存，按预算训练，独立的 joint-03 实验目录 |

### 当前训练使用 07

[07 独立笔记本](07_AquaScope_joint_v3.ipynb) 使用 `AquaScope/data/joint-v3` 下的索引、裁剪缓存、整图缓存和预训练权重。支持独立的 Colab L4 或 A100 会话。确认要启动或恢复时勾选 `START_TRAINING`。结束后会同步并卸载 Drive，调用 Colab 释放当前运行时。输出位于 `AquaScope/runs/joint-03`，每个模型分目录保存最佳权重、最近断点、验证历史和完成标记。已完成的模型会跳过。

### joint-03 验证结果

2026-12-16 在 Colab L4 上完成。三种分类模型各训练 8 轮。检测器在第 2 轮保存断点，随后恢复训练至第 5 轮。Drive 中的 `summary.json` 汇总各模型的最佳轮次，权重位于模型目录中的 `best.pt`。四份最佳权重已保存至本地 `models/joint-03/<模型名>/best.pt`，SHA-256 均与云端一致，详见同目录下的 `manifest.json`。

| 分类模型 | 最佳轮次 | 验证 Macro-F1 | 验证准确率 |
|---|---:|---:|---:|
| ResNet-18 | 8 | 0.7953 | 89.52% |
| MobileNetV3 Large | 8 | 0.8368 | 90.49% |
| EfficientNet-B0 | 7 | 0.8474 | 90.57% |

Faster R-CNN MobileNetV3 FPN 在第 5 轮取得最佳验证 AP50 0.8296。置信度阈值 0.5 时，精确率 82.34%，召回率 77.62%，计数平均绝对误差 0.640 个目标/图。验证集包含 333 张图片和 1,241 个标注框，61 个分类标签中有 60 个在验证集有真值，缺少 EMDS-7/G027。分类准确率基于真值裁剪，不能代表整图端到端识别准确率。EMDS-7 的未知框未计入正样本，可能影响误检和计数指标。

分类输入为 160 × 160 的真实标注裁剪，验证 Macro-F1 只在验证集有真值的类别上求平均。Faster R-CNN 使用 MobileNetV3 骨干，整图长边缓存上限 1,024，训练时短边 640、长边上限 960。检测器区分目标和干扰物，预测前景目标的 AP50 用于选优，置信度 0.5 用于计数。分类最多 8 轮，检测最多 5 轮，最近两轮相比此前最好成绩提升不超过 0.001 时早停。预算检查在每轮开始前进行，实际运行时长还包含当轮计算及云盘同步。测试集和负样本检查集不用于调参。

实际训练划分、海水包校验值和 EMDS-7 类别分布见[数据核查记录](../docs/dataset-audit.md)。

### joint-03 独立测试结果

在 Colab CPU 上用验证集选定的权重运行 [评估脚本](evaluate_joint.py)。[完整报告](https://drive.google.com/file/d/1U7-fBmpW68ftWsP3BVdFieGCsADHBHjh/view)含混淆矩阵和逐图计数。分类使用 1,307 个真值框裁剪，Macro-F1 按有样本的 60 类计算，缺少 EMDS-7/G027。整图端到端分类准确率尚未评估。

| 分类模型 | Macro-F1 | 准确率 |
|---|---:|---:|
| ResNet-18 | 0.8687 | 87.15% |
| MobileNetV3 Large | 0.8781 | 87.76% |
| EfficientNet-B0 | 0.8852 | 88.91% |

Faster R-CNN MobileNetV3 FPN 按 IoU ≥ 0.5 匹配。除 AP50 外，指标使用置信度阈值 0.5。

| 数据集 | 图数 | AP50 | 精确率 | 召回率 | 计数 MAE |
|---|---:|---:|---:|---:|---:|
| 测试集总计 | 333 | 0.8095 | 82.72% | 75.11% | 0.652 |
| FMPD | 57 | 0.5377 | 71.30% | 51.51% | 2.088 |
| PMID2019 | 177 | 0.9715 | 95.65% | 95.39% | 0.175 |
| EMDS-7 | 99 | 0.7991 | 73.73% | 73.44% | 0.677 |

测试集 924 个目标，匹配 694 个，漏检 230 个，误检 145 个，其中 31 个误检框与标注干扰物重合（IoU ≥ 0.5）。205 张计数正确。另有 8 张纯负样本，其中 6 张产生共 10 个误检框。当前每个目标框计一次，尚不能自动区分个体与群体，不推断群体内细胞数。

04 使用个人云盘 AquaScope 下指向 [PMID2019 官方目录](https://github.com/joanconquerlee/PMID2019)的 Annotations、ImageSets 和 JPEGImages 快捷方式，只复制入选的图像及 XML 至 Colab 临时磁盘。数据保存在 AquaScope/data 的 `pmid1770-v1.zip`、`pmid1770.json` 和 `pmid1770.csv` 中。保留原始图像和 XML、224 像素裁剪以及原始分组。已有包时无需再次运行 04。

联合训练加载三个经过 SHA-256 校验的数据包。新版 05 同时使用 `emds990-v1.zip` 和 `emds990-v1.json`，训练清单见 `joint-v2.csv`。EMDS-7 从 1,052 张多目标图中排除优先清单的 62 张，其余 990 张全部加入训练。保留原始 XML，unknown 框不计入训练标签。PMID2019 的类别按实际入选的标签排序，从检测类别 6 开始，保留独立的图像 ID 和标注 ID。海水样本全部参与训练，原始划分仅用于追溯。不得再用这些图片评估 PMID2019 官方测试性能。FMPD 的三个留出集合保持不变，分类 Macro-F1 只对淡水五类取平均，误判成其他来源的类别仍计错。需要独立验证海水性能时应另选未参与训练、且无近重复的新视野。

## 01 只准备数据

在 [Colab](https://colab.research.google.com/) 上传 [01_AquaScope_prepare.ipynb](01_AquaScope_prepare.ipynb)，使用 CPU 运行全部单元。原包只进入云端临时磁盘。最后一步授权挂载个人 Google Drive。看到“Drive 数据包已校验”后可断开运行时。已有完整数据包时，直接使用 02，不用重复准备。

- 个人 Drive 的 `AquaScope/data/fmpd-v1.zip` 含原始 TIFF、官方 COCO 标注、`index.json` 和 224 × 224 PNG 裁剪。裁剪保留长宽比，空白部分填充接近 ImageNet 均值的颜色。`index.json` 的 box 为左上、右下坐标，右下边界不含在框内。
- 同目录的 `summary.json` 含原始包 MD5、成品 SHA-256、字节数和分类统计。原包约 2.1 GB，Drive 另需为后续权重和断点留出空间，建议共预留 6 GB 以上。
- 下载中断时，在同一 CPU 会话重跑下载单元可续传。保存失败只需重跑最后一个单元。重新生成会更新相同名称的包。若已有训练断点，请保留原包，重打包后校验值可能变化。

### 样本划分

沿用 [FMPD-image-split.csv](../data/manifests/FMPD-image-split.csv)，先按原图隔离，再从每个原始标注框生成一个样本。保留全部原图。203 张小目标候选图用于配对筛选，不作为此基线的过滤条件。

| 集合 | 折 | 原图 | 浮游植物框 | 干扰物框 | 裁剪总数 |
|---|---|---:|---:|---:|---:|
| 训练 | 1–3 | 171 | 863 | 945 | 1,808 |
| 验证 | 4 | 57 | 277 | 316 | 593 |
| 测试 | 5 | 57 | 299 | 383 | 682 |
| 负样本检查 | 单列 | 8 | 0 | 79 | 79 |

官方类别顺序为 Other-phytoplankton、Non-phytoplankton、Woronichinia、Spiroides、Dinobryon。检测标签 1–5 对应此顺序，0 为背景。分类标签使用 0–4。仅使用原始类别，不使用 AI 形态预标注、海水候选框或未标注区域作为分类样本。已有检查覆盖原图 ID、文件名、图像像素完全重复、标注框边界和逐图计数。近重复和同一玻片的不同视野仍需另行核查。

[官方 FMPD v1](https://zenodo.org/records/11126643) 限非商业学术研究，请勿公开分发裁剪数据。成果需引用 [Figueroa 等，Heliyon](https://doi.org/10.1016/j.heliyon.2024.e25367) 与 [Rivas-Villar 等，Computer Methods and Programs in Biomedicine](https://doi.org/10.1016/j.cmpb.2020.105923)。

## 02 待决定训练后再使用

打开 [02_AquaScope_A100.ipynb](02_AquaScope_A100.ipynb)。保持默认选项时不会访问数据包或启动训练。需要训练时选择 A100，勾选 `START_TRAINING`，再运行全部单元。未获分配 A100 时脚本会停止。使用 Colab 预装配套的 PyTorch、TorchVision 和 Pillow，独立于后端环境。运行时先把数据包复制到 Colab 临时磁盘，校验并解包，避免对 Drive 上大量小文件重复读取。

| 基线 | 默认配置 | 验证选优 |
|---|---|---|
| ResNet-18、MobileNet V3 Large、EfficientNet-B0 | 分别微调 ImageNet 权重，20 轮，批量 128，BF16，类别频数平方根倒数加权 | 五类 Macro-F1 |
| Faster R-CNN ResNet-50 FPN V2 | 微调 COCO 权重，15 轮，批量 4，FP32 并允许 TF32，短边 1,024、长边上限 1,536 | 四种目标合并的 AP50 |

- 分类基于真值裁剪，检测基于整图，二者独立评估。每个目标框计一次，干扰物不计入目标数。此版本无法区分独立个体和群体，也不推断群体内细胞数。
- AP50 对目标预测做跨类别 NMS，按 IoU ≥ 0.5 一对一匹配，以全点插值积分。计数和误检使用 0.5 置信度阈值。`distractor_fp` 统计与已标注干扰物 IoU ≥ 0.5 的误检框。负样本检查单独报告，不参与选优。
- 输出在 `MyDrive/AquaScope/runs/<RUN>/<模型名>/`。每轮写入最佳权重 `best.pt`（有提升时）、断点 `last.pt` 和 `validation.json`。同配置重跑会继续未完成的轮次。若只训练部分网络，编辑 `MODELS` 列表。显存不足时降低对应批量并更换 RUN。
- 实验方案确定后，使用相同 RUN 和相同参数，同时勾选训练与 `EVALUATE_TEST`。已完成的轮次会跳过，使用最佳权重生成 `test.json`。在此之前请保留测试集。
- 两份笔记本已嵌入 Python 源码和所需清单。修改源码后在项目根目录运行 `python training/build_notebooks.py` 重新生成并上传。离线测试命令见项目 README，测试无需模型权重或显卡。
