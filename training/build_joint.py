"""Create the standalone notebook for the split and quota-limited training run."""
from build_notebooks import notebook, module

LAUNCH = """#@title 运行联合训练，退出时同步云盘并释放本次会话
if START_TRAINING:
    from pathlib import Path
    from google.colab import drive, runtime
    import threading, torch, sys
    if not torch.cuda.is_available() or not any(g in torch.cuda.get_device_name(0) for g in ('L4','A100')):
        raise RuntimeError('请先在 Colab 中切换至 L4 或 A100。')
    try:
        drive.mount('/content/drive')
        sys.path.insert(0,'/content')
        import train_joint as tj
        summary=tj.run(Path('/content/drive/MyDrive/AquaScope'),minutes=12)
        for name,result in summary.items():
            print(name,result['best'],flush=True)
    finally:
        try:
            drive.flush_and_unmount()
        finally:
            threading.Timer(15,runtime.unassign).start()
else:
    print('未启动训练。')
"""


if __name__=='__main__':
    notebook('07_AquaScope_joint_v3.ipynb',[
        ('markdown',"""# AquaScope 07 · 三来源联合训练
使用已校验的 Drive 目录 `AquaScope/data/joint-v3`。先选 L4 或 A100，再勾选运行。训练和验证使用原图分组后的固定划分，测试集与负样本检查集均不参与选优。分类在 160 像素裁剪上比较三个网络，检测区分目标与干扰物。每轮开始前检查 12 分钟预算，连续两轮无明显提升则早停。运行结束后卸载云盘并释放运行时，请在独立会话中运行。

权重和验证记录保存在 `AquaScope/runs/joint-03`。已有完成标记的模型会跳过，其余模型从最近保存的断点恢复。"""),
        ('code','START_TRAINING = False #@param {type:"boolean"}'),
        module('train_joint.py'),
        ('code',LAUNCH)
    ])
