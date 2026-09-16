# RAG 评测目录

| 位置 | 用途 |
| --- | --- |
| `dataset.json` | 离线、确定性的最小混合检索评测集；由 `evaluate.py` 使用 |
| `evaluate.py` | 不依赖运行中 API 的离线评测 |
| `evaluate_live.py` | 针对运行中 API 与人工标注集的实时检索评测 |
| `archive/pre_rechunk/` | 标题感知重切块之前的历史数据集与报告，仅用于回溯，不能代表当前索引质量 |

新的人工标注集放在 `evals/rag/datasets/`，新的运行报告放在 `evals/rag/reports/`。每次报告应同时记录数据集、索引/切块版本、Embedding 模型与检索指标，避免 chunk ID 变更后误用旧结论。

示例：

```powershell
.\.venv\Scripts\python.exe evals\rag\evaluate.py
.\.venv\Scripts\python.exe evals\rag\evaluate_live.py `
  --dataset evals\rag\datasets\live_dataset_v2.json `
  --output evals\rag\reports\live_report_v2.json
```
