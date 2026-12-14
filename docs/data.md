# 数据使用说明

- [FMPD 官方发布页](https://zenodo.org/records/11126643)提供淡水显微图像，限非商业学术研究，发布成果时请按原页要求引用两篇论文。原包的 train_test 两组清单重复，本项目按五折索引重新划分，并单列 8 张负样本。
- [PMID2019 官方仓库](https://github.com/joanconquerlee/PMID2019)提供海水显微图像与 VOC 标注。项目还没有完整海水数据配对结果。
- 逐图筛选表的 eligible=1 表示至少两个非干扰目标的标注框面积分别小于整幅图的 1%。共 203 张淡水候选图。
- [标注复核样例](../annotations/review/annotation-review.json)中 AI 补充的形态属性和海洋候选框仍需复核。未标记区域不可直接视为背景。
- [公开论文图版](plankton-views.pdf)供观察展示效果，引用信息见各页下方。

## 生成候选配对表

将海水 VOC 目录放在 data/raw/PMID2019 后，从根目录运行以下命令。

```powershell
.\.venv\Scripts\python.exe scripts\pair_fields.py data\raw\PMID2019 --out data\processed\pairs.csv
```

配对表只用于筛选。训练前要按原始样本来源检查重复、近似图片、视野重叠和标注完整性。避免同一张大图的裁剪结果出现在不同集合中。
