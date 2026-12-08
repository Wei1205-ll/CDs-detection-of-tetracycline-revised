# 浓度模型重建与评估

`run_best_models_and_recovery.py` 从已保存的 ROI 统计表和寻优排名重建 Ridge、EXP、GS 模型，生成训练集、测试集和留一法的预测及回收率汇总。历史批处理入口是 `run_dataset_concentration_training.sh`、`predict_dataset_concentration_training.sh` 和 `predict_dataset_concentration_training_n.sh`，其使用的数据集目录和输出结构见各脚本的环境变量。

## 输入与评估模式

- 训练集默认读取 `dataset/train/roi_results/roi_detailed_statistics.csv`，共 19 条记录。
- 食品测试集默认读取 `dataset/test/roi_results/roi_detailed_statistics.csv`，共 66 条记录。
- 主线读取 `concentration` 作为真实浓度，空值由 `filename` 补齐。根据文件名识别鸡肉和鸡蛋组。
- `read_best()` 从 `optimization/{test,LOO}/{ridge,exp,gs}/OUTPUT/all_trials_ranked.csv` 读取首条配置，包括特征清单及超参数。

| 模式 | 采用的寻优配置 | 预测对象 |
|---|---|---|
| `train` | `test` | 在完整训练集上拟合，再预测这 19 条训练记录。 |
| `test` | `test` | 在完整训练集上拟合，再预测 66 条食品测试记录。 |
| `LOO` | `LOO` | 对训练集逐条留出，每折用其余 18 条拟合，再预测留出记录。 |

`best_loo` 保存的是用 LOO 配置在**完整训练集**上拟合的模型。逐折预测保存在 `OUTPUT/LOO`。GS 评估使用后验中位数，留一法每折使用基础种子加上从 1 开始的折编号。

## 运行与产物

在仓库根目录运行以下命令。可传 `--train-csv` 和 `--test-csv` 指定输入。

```bash
python OUTPUT/run_best_models_and_recovery.py
```

脚本向当前检出目录写入产物。复核旧结果时，应在独立 Git 工作树中运行，并以原工作树中的结果为对照。

| 路径 | 内容 |
|---|---|
| `concentration_regression/rgb_fit_output/best_{train,test,loo}/` | Ridge 模型 `concentration_model_v1.pkl` |
| `concentration_EXP/exp_fit_output/best_{train,test,loo}/` | EXP 参数 `exp_fit_params.csv` |
| `concentration_GS/amortized_output/best_{train,test,loo}/` | GS 模型 `amortized_posterior_model.pt` |
| `OUTPUT/{train,test,LOO}/predict/` | Ridge 预测 `rgb_predictions.csv` 和指标 |
| `OUTPUT/{train,test,LOO}/predict_exp/` | EXP 预测 `exp_predictions.csv` 和指标 |
| `OUTPUT/{train,test,LOO}/predict_gs/` | GS 后验中位数与均值 `gs_posterior_summary.csv` 和指标 |
| `OUTPUT/{train,test,LOO}/results/` | 样本回收率、浓度分组汇总、热图数据和图像 |

回收率按 `预测浓度 / 加标浓度 × 100%` 计算。加标浓度为 0 时留空。RSD 按 `组内样本标准差 / |组内均值| × 100%` 计算，需要至少两条有效记录和非零均值。`model_recovery_summary.csv` 包含样本数和对应的汇总值。

EXP 导出按当前模式的 `selected_channel` 写入 `selected_for_mode`。当前 `train` 和 `test` 的标记是 `ln_G_sig`，`LOO` 是 `ln_B_sig`。`application/models/current_work/` 是独立的桌面发布目录。发布时应核对拟合通道、模型特征和同一批样本的预测。

GS 新导出的 `posterior_mean` 由后验分布计算，评估和回收率使用 `posterior_median`。早期输出和桌面结果归档中的 `posterior_mean` 曾复制中位数，读取实际后验均值时应使用修正脚本重新生成的结果。

## GS 留一法重建对照

以仓库原始 `OUTPUT/LOO/predict_gs/gs_posterior_summary.csv` 和 `55e9181` 的独立重建结果为对照。所用配置为 `ln_R_sig`、`ln_G_sig`、`ln_B_sig`，`hidden_dim=16`、`epochs=80`、`patience=20`、`seed=42`，其余参数来自 GS 的 LOO 排名首条记录。GS 训练代码和该排名记录在 `c987c13` 至 `55e9181` 之间一致。

在 Windows 11、Python 3.13.14、PyTorch 2.10.0+cpu、NumPy 2.2.6 下，将 `c987c13` 的训练 CSV 和特征实现与修复后的输入逐条对照。19 条样本的标签、排序及入模特征完全一致。分别按两版输入运行 GS 留一法，19 条后验中位数的最大绝对差为 **0 µM**。重复执行以及分别使用 1、2、4、8 个 PyTorch CPU 线程，结果也一致。

| 对照项 | 仓库原始结果 | 当前 Windows 复算 |
|---|---:|---:|
| `1.dng` 预测浓度 | 0.765649 µM | 0.607967 µM |
| `1.dng` 所在单样本组回收率 | 76.5649% | 60.7967% |
| `240.dng` 预测浓度 | 238.673 µM | 236.205311 µM |
| GS LOO RMSE | 9.54959 µM | 9.7668 µM |
| GS LOO R² | 0.983093 | 0.982315 |

`240.dng` 的差值约 **2.468 µM**，是旧记录与本次复算的最大预测差。`1.dng` 的预测差约 **0.158 µM**，除以 **1 µM** 的加标值后，对应约 **15.77 个百分点**的回收率差。原始产物缺少足以复现的运行环境记录，具体差异来源仍待确认。
