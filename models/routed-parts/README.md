# AquaScope 检测与复核权重

在项目根目录使用 Python 3.11 或更高版本运行一次以下命令。普通 Git 克隆已包含全部分块，无需 Git LFS 或训练环境。

```powershell
python models/routed-parts/restore.py
```

脚本读取同目录的 `manifest.json`，顺序拼接每组分块，核对 SHA-256 后生成以下文件。已有相同权重会跳过，已有不同权重时会停止。请预留约 244 MiB 存放还原后的文件。

| 文件 | 用途 |
| --- | --- |
| `models/joint-07-p2/fasterrcnn_resnet50_fpn_p2/candidate.pt` | P2 检测，阈值 0.75 |
| `models/joint-13-bloom/resnet18_debris/verifier.pt` | 复核面积小于原图 1% 的候选框，随后对小目标去重 |
| `models/joint-11-mined/resnet18_debris/verifier.pt` | 复核面积大于或等于原图 1% 的候选框 |
