# 第九周预习作业交付清单

- `20241328蔡贸俊《密码系统设计》.md`：六部分报告，含本人的四次实际回答及教材页码。
- `20241328蔡贸俊《密码系统设计》第 9 周.pdf`：提交版。
- `week9-mindmap-textbook.png`：从报告内 Mermaid 源码渲染；与 Markdown 同目录保留。
- `code/process-demo.c`、`code/process-demo.sh`、`code/run_process.py`：C 示例、Shell 对照和自动运行脚本。
- `evidence/experiment-log.txt`、`evidence/results.json`：最终完整记录，六项检查通过；其中三项为 C 运行场景。
- `evidence/previous-experiment-log.txt`、`evidence/previous-results.json`：修复 Windows 相对路径启动问题前的首轮记录。
- `evidence/pdf-contact-sheet.png`：PDF 分页预览。

## 复现

此次实测环境是 Windows 10 + Cygwin GCC 14.4.0；Shell 对照使用 Git Bash 5.3.15。脚本每次在临时目录编译，运行后清理，并把结果写到 `evidence/`。复跑前如需保留旧记录，请先另存。

在有 GCC（或兼容的 `cc`）、Bash 和 Python 3 的 Linux 环境中，从本目录运行：

```bash
python3 code/run_process.py
```

Windows 下可把 Cygwin 的 `bin` 加到当前终端的 `PATH`，运行 `python code/run_process.py --cc gcc --bash bash`；`--bash` 也可指定 Git Bash 可执行文件的完整路径。

## 资料范围

教材总结依据本地英文版第 9 章书内第 397–427 页；`waitpid` 为手册与实践延伸。课程 ProcessOn 原图的节点未能核对，报告导图为本周学习内容的自绘总结。

仓库中的日志将本机用户目录和临时目录编号替换为占位符；命令参数、输出和判定保留。
