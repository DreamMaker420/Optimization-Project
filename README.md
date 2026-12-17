# 旱作地块轮作规划实验

2024年高教社杯 C 题问题一的课程子问题。地块 A1—A6、B1—B14、C1—C6 合计 1092 亩，每年在原附件的作物 1—15 中整块种一种或休耕。基础模型使用报告的式（1）至（13）。只有管理敏感性实验使用式（14）。

## 复现

在本目录打开终端，保持上一级目录内的附件1.xlsx和附件2.xlsx原名。使用 Python 3.12（本次为 3.12.7）。已运行的结果保存在 `results`。使用独立输出目录可保留报告的原始批次。

```powershell
python -m pip install -r requirements.txt
python run_experiments.py --out reproduce
python plot_results.py --out reproduce
```

全套串行运行约6分钟，主要时间来自8次各40秒的全期求解。绘图使用微软雅黑、思源黑体或黑体，读图只需要 PNG 或 SVG 查看器。默认输出目录为本目录的 results，重复使用同一输出目录会更新其中对应运行的文件。时间上限会让不同机器、负载下的分支位置、限时可行解与上界有所不同。退火使用指定种子和固定建议次数，在触及时间上限前完成时可重复相同轨迹。

## 模块与参数

| 文件或入口 | 作用 |
| --- | --- |
| crop_data.py / load_data | 从原附件按作物编号、地类及地块连接。中点销售价和2023年产量代理需求见 market.csv |
| crop_data.py / check | 从排程独立恢复产销、利润、首年重茬、三年豆类窗口、适种性和可选地块数限制 |
| algorithms.py / solve | 稀疏全期 MILP，采用 HiGHS，支持共用贪心初解。取得整数排程后按式（1）计算最优销售分配 |
| algorithms.py / greedy、anneal | 逐年边际利润贪心、单地块单年份可行邻域退火 |
| run_experiments.py | 用 A1 两年穷举校验模型，运行两种年限和两种价格，记录主比较与额外管理实验 |
| config.json | 3年和7年；超产价格系数0、0.5；额外管理上限2、3块；每次40秒；相对MIP间隙0.001；单线程；退火种子11、29、47，每次80000个候选，温度25000元降至150元 |
| plot_results.py | 读取原始输出绘制两张七年轮作日历、退火轨迹和管理上限对比 |

本次实验机器为 AMD Ryzen 7 5800H、Windows 11，操作系统报告物理内存约13.9 GiB。版本和输入 SHA-256 在 results/environment.json 中。没有实例专属调参。三种方法共享计时上限，贪心完成末年即停止，退火以候选数或时间先到者为准。MILP日志中的目标、对偶界均为千元，表格与JSON为元，报告另按万元展示。

## 查阅结果

- summary.csv 每行是一项实验，包含基础20次和管理4次。cap为空代表关闭式（14），cap_violations是超过给定地块数的累计数量。time limit 是求解器终止状态。
- 每次运行单独建目录。plan.csv 记录每块地2023年的历史作物编号以及各规划年的选择。0为休耕，其余可按 market.csv 对照作物名。sales.csv 记录每种作物在各年的面积、地块数、产量、正常销量、超产量、成本及利润。
- 贪心和退火的 trace.csv 分别记录逐年累计利润和搜索轨迹。退火轨迹包含当前值及历史最好值。MILP 的 solver.log 和 record.json 包含原始终止状态、节点数、原始利润、上界和间隙。固定排程后可直接将正常销量取到 min(Q,D)；个别限时整数解原始销售分配未饱和，因此独立复算利润可略高于原始求解器利润。
- results/initial_checks 保存开发时因上述核验差异触发的三次原始检查记录。当前入口使用修订的核验，正式批次的汇总不重复计算这些诊断记录。
- reference.json 和 reference.log 是真实地块A1两年的穷举与MILP对照，保留全样本需求，并只允许A1生产。figures 下的 rotation_waste 和 rotation_discount 分别对应超产滞销与半价出售。日历采用基础实验同一市场规则下利润最高的实际排程。cap_bounds 的上下端采用相同设置的MILP可行利润与求解器上界。
- 若要在已有完整批次中复查一次，例如 `python run_experiments.py --out reproduce --only y3_a0.5_mfree_milp_0`。仅指定运行重新求解，其他运行从对应记录读取。

组号、成员及仓库地址待小组填写。

