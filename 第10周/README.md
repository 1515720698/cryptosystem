# 第十周预习作业交付清单

- `20241328蔡贸俊《密码系统设计》.md`：第十周《Head First C》第 10 章六部分完整预习报告（含本次真实苏格拉底式学习问答记录与实验记录）。
- `20241328蔡贸俊《密码系统设计》第 10 周.pdf`：由 Markdown 转换生成的最终中文排版 PDF。
- `week10-mindmap.png`：基于报告中 Mermaid 源码渲染生成的思维导图 PNG 图片。
- `code/ipc_demo.c`：围绕第 10 章核心接口编写的 C11 实测程序（涵盖 `dup2` 文件重定向、`pipe` 正常读取与 EOF、漏关写端阻塞复现、`sigaction` + `alarm` 信号处理）。
- `code/run_ipc.py`：在 Linux 环境下自动以 `-std=c11 -Wall -Wextra -Werror` 编译并运行全部验证用例的脚本。
- `evidence/experiment-log.txt` & `evidence/results.json`：openEuler WSL2（GCC 12.3.1）真实运行日志与结构化验收结果（全部 6 项检查 PASS）。

## 复现方法

在 Linux / openEuler WSL2 环境中直接执行：

```bash
python3 code/run_ipc.py
```
