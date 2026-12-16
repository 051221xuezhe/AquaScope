"""Generate the stand-alone Colab 04 data preparation notebook."""
from build_notebooks import notebook, module

cells=[
    ('markdown',"""# AquaScope 04 · 合并海水训练样本，单独审核 EMDS-7
仅使用 CPU，不训练。需要在个人 Drive 的 AquaScope 中有 03 的 priority_multiclass.csv 和 [官方 PMID2019](https://github.com/joanconquerlee/PMID2019) 三个子目录的快捷方式。原始划分用于追溯，此处筛选的 1,770 张全部作为训练集，不能再用于 PMID2019 官方测试。
[EMDS-7](https://figshare.com/articles/dataset/EMDS-7_DataSet/16869571) 仅检查，原始文件只在 Colab 临时会话中。"""),
    module('fmpd.py'),module('pmid_pack.py'),module('emds_fetch.py'),
    ('code',"""#@title 挂载云盘，准备临时目录
from pathlib import Path
import sys
if Path('/dev/nvidia0').exists():
    raise RuntimeError('请切换到CPU')
sys.path.insert(0,'/content')
from google.colab import drive
drive.mount('/content/drive')
project=Path('/content/drive/MyDrive/AquaScope')
tmp=Path('/content/pmid1770')
import pmid_pack as marine
from emds_fetch import fetch_emds
from concurrent.futures import ThreadPoolExecutor
workers=ThreadPoolExecutor(2)
emds_job=workers.submit(fetch_emds,Path('/content/emds'))
print([p.name for p in project.iterdir() if p.is_dir()])"""),
    ('code',"""#@title 按候选清单只读取入选的 1,770 对 XML 和图片
candidates=marine.cache_inputs(project,tmp)"""),
    ('code',"""#@title 校验、打包并写入独立的训练扩展包
marine_report=marine.build(project,tmp,candidates)"""),
    module('joint_index.py'),
    ('code',"""#@title 校验联合训练索引
from joint_index import verify_joint
verify_joint(project/'data')"""),
    ('code',"""#@title 检查 EMDS-7 文件和完整性
emds_files=emds_job.result()
print([(p.name,p.stat().st_size) for p in emds_files][:10])""")
]
notebook('04_AquaScope_extend.ipynb',cells)
notebook('06_EMDS7_audit.ipynb',[
    ('markdown',"""# EMDS-7 · 逐图检查，不训练
在 Colab CPU 运行。优先使用运行时已有的 EMDS7.zip，否则在云端临时目录获取。只将清单和统计写入个人 Drive 的 AquaScope/EMDS7-audit。

[原始数据](https://figshare.com/articles/dataset/EMDS-7_DataSet/16869571)中 unknown 包括未识别对象及杂质。依据[作者表 1](https://www.frontiersin.org/journals/microbiology/articles/10.3389/fmicb.2023.1084312/full)的排列和逐类数量，暂时从藻类候选中排除 G012、G013、G030、G037、G038、G039。类别对应和群体计数均需复核。只生成候选，不修改训练集。"""),
    module('emds_fetch.py'),module('emds_audit.py'),
    ('code',"""#@title 从云端临时磁盘核对每张 PNG 和 XML，输出汇总和三份清单
import sys
from pathlib import Path
if not Path('/content').is_dir() or Path('/dev/nvidia0').exists():
    raise RuntimeError('请在 Colab 的 CPU 运行时执行')
sys.path.insert(0,'/content')
from google.colab import drive
drive.mount('/content/drive')
from emds_fetch import fetch_emds
from emds_audit import audit
archive, = fetch_emds(Path('/content/emds'))
result = audit(archive,Path('/content/drive/MyDrive/AquaScope/EMDS7-audit'))
if result['checked']!=2365 or result['raw']!=13216 or result['unknown']!=8088 or result['unpaired']:
    raise ValueError('与上次官方压缩包统计不一致，请检查 summary.json。')
print('EMDS-7 逐图审核已完成，以下均为图片数')
for k in (2, 3, 5, 10):
    print(f"至少 {k} 个藻类候选目标  {result['at_least'][k]}")
for key, label in [('raw_multibox', '至少两个原始框（含 unknown）'),
                   ('known_multibox', '至少两个已知类别目标（含非藻类）'),
                   ('multi_with_unknown', '多候选且含 unknown'),
                   ('multi_clean_no_unknown', '多候选且无 unknown、异常、截断或重复'),
                   ('candidate_multiclass', '至少两类候选'),
                   ('two_small', '至少两个小目标'),
                   ('two_small_multiclass', '多类别且至少两个小目标'),
                   ('priority', '排除异常、截断及重复后的多类别候选'),
                   ('priority_no_unknown', '上述多类别候选中无 unknown 的图片')]:
    print(label, result[key])
print('报告已保存到个人云盘 AquaScope/EMDS7-audit')""")
])
