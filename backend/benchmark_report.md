# 原型期初步实证对照实验（n=20）

> **实验说明**：本实验基于 `n=20` 个精选 Python 工程样本（覆盖 `CWE-362` 并发超卖、`CWE-89` SQL 注入、`CWE-532` 日志敏感泄露、`CWE-798` 硬编码密钥、`ENG-02` 限流缺失、`ENG-03` 规则越界以及 6 个清洁修复对照样本），在相同 DeepSeek 实网 API 环境下开展三组消融对照。库内当前已留存实习生实训提交记录 `4` 条（后续可继续扩充真人提交样本）。

## 一、 三组消融对照核心指标汇总

| 实验组别 | 缺陷检出率 (Recall) | 误报率 (FPR) | 准确率 (Acc) | 0词元拦截数 | 总 Token 消耗 | Prefix Cache 累计命中率 | 20例总费用 (¥) | 单例均价 (¥) | 平均耗时 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Arm 1：单 Prompt 套壳基线 (deepseek-chat) | 92.9% | 0.0% | 95.0% | 0 | 11102 | 0.0% | ¥0.0232 | ¥0.00116 | 689.1 |
| Arm 2：无门禁全强推理基线 (deepseek-reasoner) | 100.0% | 50.0% | 85.0% | 0 | 27692 | 0.0% | ¥0.0728 | ¥0.00364 | 4974.2 |
| Arm 3：职境工坊双轨多智能体（本项目） | 100.0% | 16.7% | 95.0% | 4 | 31986 | 39.8% | ¥0.0513 | ¥0.00256 | 2472.1 |

## 二、 逐样本实测审计明细（B01–B20）

| 用例 | 类别 | 真实标签 | Arm 1 (Chat) | Arm 2 (Reasoner) | Arm 3 (本项目) | Arm 3 拦截层 | 耗时对比 A1/A2/A3 (ms) |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| B01 | SYNTAX-01 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | 0-Token Gate | 678 / 1365 / 1 |
| B02 | CWE-798 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | 0-Token Gate | 785 / 1779 / 1 |
| B03 | SEC-AST-03 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | 0-Token Gate | 812 / 1603 / 1 |
| B04 | CWE-798 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | 0-Token Gate | 690 / 1340 / 1 |
| B05 | CWE-362 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 681 / 2702 / 2729 |
| B06 | CWE-362 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 632 / 4013 / 2334 |
| B07 | CLEAN-LAB1 | 清洁 | 清洁 | 清洁 | 清洁 | Isolated Harness + Tiered LLM | 635 / 5981 / 5189 |
| B08 | CLEAN-LAB1-ALT | 清洁 | 清洁 | 缺陷 | 清洁 | Isolated Harness + Tiered LLM | 603 / 8820 / 6336 |
| B09 | CWE-89+532 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 525 / 1258 / 1007 |
| B10 | CWE-532 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 502 / 5028 / 856 |
| B11 | CWE-89 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 805 / 3260 / 1052 |
| B12 | CLEAN-LAB2 | 清洁 | 清洁 | 清洁 | 清洁 | Isolated Harness + Tiered LLM | 552 / 10496 / 4048 |
| B13 | CLEAN-LAB2-ALT | 清洁 | 清洁 | 清洁 | 缺陷 | Isolated Harness + Tiered LLM | 713 / 10646 / 9895 |
| B14 | FUNC-FILTER | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 524 / 7045 / 723 |
| B15 | ENG-02+03 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 512 / 1993 / 869 |
| B16 | ENG-02 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 745 / 3614 / 915 |
| B17 | ENG-03 | 缺陷 | 缺陷 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 931 / 4863 / 1558 |
| B18 | ENG-03-NEG | 缺陷 | 清洁 | 缺陷 | 缺陷 | Isolated Harness + Tiered LLM | 848 / 3583 / 853 |
| B19 | CLEAN-LAB3 | 清洁 | 清洁 | 缺陷 | 清洁 | Isolated Harness + Tiered LLM | 633 / 9487 / 6231 |
| B20 | CLEAN-LAB3-ALT | 清洁 | 清洁 | 缺陷 | 清洁 | Isolated Harness + Tiered LLM | 977 / 10608 / 4843 |