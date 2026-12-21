# AquaScope 检测与复核权重

## 还原与校验

普通 Git 克隆包含 62 个分块。还原时请额外预留约 244 MiB 空间。在 [AquaScope 项目根目录](../../README.md)运行下列命令，确认 Python 版本至少为 3.11。脚本只用标准库，可离线运行。

```powershell
python --version
python models/routed-parts/restore.py
```

脚本按[清单](manifest.json)指定的顺序拼接文件，核对 SHA-256 后才写入最终路径。首次成功运行时会看到以下三行。

```text
Restored joint-07-p2/fasterrcnn_resnet50_fpn_p2/candidate.pt
Restored joint-11-mined/resnet18_debris/verifier.pt
Restored joint-13-bloom/resnet18_debris/verifier.pt
```

再次运行时，已有且校验通过的文件会显示 `Verified`。两份 `verifier.pt` 同名，加载时请保留完整目录。

## 模型分工

| 文件 | 用途 |
| --- | --- |
| `models/joint-07-p2/fasterrcnn_resnet50_fpn_p2/candidate.pt` | P2 检测，阈值 0.75 |
| `models/joint-13-bloom/resnet18_debris/verifier.pt` | 复核面积小于原图 1% 的候选框，随后对小目标去重 |
| `models/joint-11-mined/resnet18_debris/verifier.pt` | 复核面积大于或等于原图 1% 的候选框 |

以 1200 × 800 像素的原图为例，分界面积为 9600 平方像素。100 × 90 的候选框走 joint-13，120 × 80 的候选框恰好达到 1%，走 joint-11。两路保留框合并后计数，过滤框和重复框不计入。两个复核模型用于排除干扰，不能给出物种名称。

## 故障排查

| 提示 | 处理方法 |
| --- | --- |
| 找不到 `restore.py` | 确认当前目录包含 `models`。旧版仓库先同步最新的 `main`。 |
| `hashlib` 缺少 `file_digest` | 用 Python 3.11 或更高版本运行。Windows 已安装 Python 3.12 时可用 `py -3.12 models/routed-parts/restore.py`。 |
| 缺少某个 `.part-*` 文件或出现 `SHA-256 mismatch` | 从同一提交重新获取完整的 `models/routed-parts/` 目录，确保清单和分块版本一致，再运行脚本。 |
| `Different checkpoint already exists` | 脚本会保留现有文件。先将提示中的旧权重备份到其他目录，再重新运行。 |
