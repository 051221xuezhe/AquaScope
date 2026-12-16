"""Build standalone, reviewable Colab notebooks. No repository access needed on Colab."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE.parent / "data/manifests/FMPD-image-split.csv"


def notebook(name, cells):
    content = []
    for i, (kind, body) in enumerate(cells):
        cell = {"cell_type": kind, "metadata": {"id": f"aquascope-{i}"},
                "source": body.strip().splitlines(keepends=True)}
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
        content.append(cell)
    doc = {"nbformat": 4, "nbformat_minor": 0, "cells": content,
           "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3"},
                        "colab": {"name": name, "provenance": []}}}
    (HERE / name).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def module(name):
    src = (HERE / name).read_text(encoding="utf-8")
    return ("code", f"#@title 写入 {name}（可展开查看源码）\n"
            f"from pathlib import Path\nPath('/content/{name}').write_text(r'''{src}''', encoding='utf-8')")


def build_prepare():
    csv_text = MANIFEST.read_text(encoding="utf-8-sig")
    notebook("01_AquaScope_prepare.ipynb", [
        ("markdown", """# AquaScope 01 · 准备淡水数据集
使用 **CPU**，依次运行全部单元。Zenodo 原包只下载到 Colab 临时磁盘。最后授权挂载个人 Drive，校验后保存一个数据包和统计表。此笔记本没有训练代码。

[FMPD v1](https://zenodo.org/records/11126643) 仅用于非商业学术研究，请按发布页引用 [Figueroa 等](https://doi.org/10.1016/j.heliyon.2024.e25367) 和 [Rivas-Villar 等](https://doi.org/10.1016/j.cmpb.2020.105923)，请勿公开分发裁剪包。"""),
        module("fmpd.py"),
        ("code", """#@title 写入项目原图划分清单
from pathlib import Path
work = Path('/content/aquascope')
work.mkdir(exist_ok=True)
manifest = work / 'split.csv'
manifest.write_text('''""" + csv_text + "''', encoding='utf-8')"),
        ("code", """#@title 下载、核对、裁剪与打包（中断时在同一运行时重跑本单元）
import os, sys, json
if os.environ.get("COLAB_GPU") == "1" or Path('/dev/nvidia0').exists():
    raise RuntimeError("请先将运行时切换为 CPU，避免占用 GPU。")
sys.path.insert(0, '/content')
import fmpd
report = fmpd.prepare(work, manifest)
print(json.dumps(report, indent=2))"""),
        ("code", """#@title 将数据集保存到 Google Drive，完成后可断开 CPU 运行时
from google.colab import drive
drive.mount('/content/drive')
folder = Path('/content/drive/MyDrive/AquaScope/data')
fmpd.publish(work, folder, report)
print('准备完成。需要训练时再打开 02。')"""),
    ])


def build_train(combined=False):
    name = "05_AquaScope_combined_A100.ipynb" if combined else "02_AquaScope_A100.ipynb"
    cells = [
        ("markdown", """# AquaScope 02 · A100 训练
**默认关闭。** 先用 01 准备数据。只有决定训练时，才切换到 A100、勾选 START_TRAINING 并运行全部单元。未勾选不会挂载 Drive、下载权重或训练。

默认顺序为 ResNet-18、MobileNet V3 Large、EfficientNet-B0、Faster R-CNN。分类按验证集 Macro-F1 选优，检测按验证集 AP50 选优。输出位于个人 Drive 的 AquaScope/runs。相同 RUN 和配置从上一轮续训，修改配置或数据后请更换 RUN。测试仅在锁定配置后勾选。

仅供 [FMPD 非商业学术研究](https://zenodo.org/records/11126643)，请按原页要求引用两篇研究。"""),
        ("code", """#@title 实验配置（两个开关默认关闭）
START_TRAINING = False #@param {type:"boolean"}
EVALUATE_TEST = False #@param {type:"boolean"}
RUN = "baseline-01" #@param {type:"string"}
MODELS = ["resnet18", "mobilenet_v3_large", "efficientnet_b0", "fasterrcnn"]
EPOCHS = 20 #@param {type:"integer"}
DET_EPOCHS = 15 #@param {type:"integer"}
BATCH = 128 #@param {type:"integer"}
DET_BATCH = 4 #@param {type:"integer"}
print('已启用训练' if START_TRAINING else '训练关闭。')"""),
        module("fmpd.py"), module("pmid_pack.py"), module("metrics.py"), module("train.py"),
        ("code", """#@title 检查设备并按配置执行
if START_TRAINING:
    import torch, subprocess, sys
    if not torch.cuda.is_available() or 'A100' not in torch.cuda.get_device_name(0):
        raise RuntimeError('没有分配到 A100，已停止。')
    from google.colab import drive
    drive.mount('/content/drive')
    cmd = [sys.executable, '-u', '/content/train.py', '--start-training',
           '--run', RUN, '--models', *MODELS, '--epochs', str(EPOCHS),
           '--det-epochs', str(DET_EPOCHS), '--batch', str(BATCH),
           '--det-batch', str(DET_BATCH)]
    if EVALUATE_TEST:
        cmd.append('--evaluate-test')
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as job:
        try:
            for line in job.stdout:
                print(line, end='', flush=True)
        except KeyboardInterrupt:
            job.terminate()
            raise
    if job.returncode:
        raise RuntimeError('执行失败，请查看上方日志。')
else:
    print('未启动训练。')"""),
    ]
    if combined:
        cells.insert(-1, module("emds_pack.py"))
        cells[0] = ("markdown", cells[0][1].replace("02 ·", "05 · 淡水和海水联合").replace(
            "先用 01 准备数据。", "训练集共 2,931 张，包括 171 张 FMPD、1,770 张 PMID2019 和 990 张 EMDS-7。需在 Drive 的 AquaScope/data 下保留三份数据包和配套报告。EMDS-7 中 877 张含 unknown，未知框不作为正样本。验证和测试仅覆盖 FMPD。"))
        cells[1] = ("code", cells[1][1].replace("baseline-01","joint-02"))
        cells[-1] = ("code", cells[-1][1].replace("'--start-training',", "'--start-training', '--include-pmid', '--include-emds',"))
    notebook(name,cells)


if __name__ == "__main__":
    build_prepare()
    build_train()
    build_train(combined=True)
