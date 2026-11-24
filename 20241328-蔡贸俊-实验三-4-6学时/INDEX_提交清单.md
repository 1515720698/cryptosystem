# 实验三 4–6 学时提交清单

- [实践 Markdown](20241328_蔡贸俊_实验三_4-6学时_实践记录.md) · [实践 PDF](20241328_蔡贸俊_实验三_4-6学时_实践记录.pdf)
- [C 语言公开接口](include/lab.h) · [C 测试程序](tests/test_lab.c) · [测试脚本](tests/verify.sh)
- [Rust 接口封装](rust/src/lib.rs) · [Rust 验证程序](rust/src/main.rs) · [Cargo 工程配置](rust/Cargo.toml)
- [openEuler 运行日志](logs/test-run.txt) · [完整 Git 演进日志](logs/git-log.txt)

## 复现步骤
1. **C 模块与交叉验证**：
   ```bash
   make check
   bash tests/verify.sh
   ```
2. **Rust 接口与全套测试（选做 10 分项）**：
   ```bash
   make rust-check
   # 或进入 rust 目录执行：
   cd rust && cargo run --bin verify_rust
   ```

说明：C 模块只需 openEuler GCC 与 GmSSL 库；Rust 选做模块基于 safe Rust 与 FFI RAII 封装，提供完整的编译和运行测试。
