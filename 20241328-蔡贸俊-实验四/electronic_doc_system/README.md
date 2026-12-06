# 商用密码电子公文交换系统（《密码系统设计》实验四）

基于 **B/S 架构** 与 **Python 标准库 + OpenSSL 3.x（SM2 / SM3 / HMAC-SM3 / SM4-CBC）** 实现的电子公文交换系统，参考《GM/T 0054-2018 信息系统密码应用基本要求》《GB/T 39786-2021 信息安全技术 信息系统密码应用基本要求》与《GM/T 0018 密码设备应用接口规范》设计实现。

## 1. 目录结构

```text
electronic_doc_system/
├── run_server.py            # 服务启动入口
├── start.bat / start.sh     # Windows / Linux(openEuler/Ubuntu) 一键启动脚本
├── src/
│   ├── config.py            # 系统配置、角色权限定义、OpenSSL/GmSSL 自动发现
│   ├── crypto_module.py     # 仿 GM/T 0018 SDF 风格国密模块 (SM2/SM3/HMAC-SM3/SM4/数字信封)
│   ├── db.py                # SQLite 表结构与初始化（三员、业务角色、密钥封装、数据字典）
│   ├── auth.py              # 加盐 SM3 口令认证、失败锁定、会话令牌与 RBAC 访问控制
│   ├── audit.py             # SM3 链式防篡改安全审计日志记录与完整性校验
│   ├── services.py          # 发文/审核/发送/签收/处理、组织用户、密钥全生命周期、备份
│   └── server.py            # ThreadingHTTPServer REST API 与静态页面托管
├── web/
│   ├── index.html           # 电子公文系统前端页面
│   ├── styles.css           # 界面样式
│   └── app.js               # 角色工作台、业务交互与密码验真展示
├── tests/
│   ├── test_e2e.py          # 端到端自动化验证（三员隔离、黄金法则、数字信封、密钥生命周期、篡改检测）
│   └── gm_assessment.py     # 按 2023 密评量化规则计算“应用和数据安全”得分
├── docs/
│   ├── 实践过程记录.md       # 威胁建模、安全性设计、实践步骤、问题反思与量化评估
│   └── 实践过程记录.pdf      # 由实践过程记录转换的 PDF 文档
└── evidence/                # 运行测试日志与真实界面截图
```

## 2. 快速运行

### Windows
双击运行 `start.bat`，或在终端运行：
```powershell
python run_server.py --host 127.0.0.1 --port 8080
```

### Linux（openEuler / Ubuntu）
```bash
chmod +x start.sh
./start.sh --host 127.0.0.1 --port 8080
```
启动后浏览器访问：`http://127.0.0.1:8080`

## 3. 内置演示账号

| 用户名 | 默认口令 | 角色 | 核心职责 |
|---|---|---|---|
| `operator1` | `Operator@2026` | 操作员（科员） | 公文起草、提交审核、发送数字信封、签收处理 |
| `operator2` | `Operator@2026` | 操作员（科员） | 跨部门收文签收、数字信封解密、办理归档 |
| `reviewer1` | `Reviewer@2026` | 审核员（科长/处长） | 发文审核并生成 SM2 数字签名 |
| `sysadmin` | `SysAdmin@2026` | 系统管理员 | 组织单位、用户账号、数据字典与数据库备份 |
| `secadmin` | `SecAdmin@2026` | 安全保密管理员 | 角色权限矩阵设置、SM2/SM4 密钥全生命周期管理 |
| `auditadmin` | `AuditAdmin@2026` | 安全审计员 | 安全审计日志查询、SM3 链式防篡改校验 |

## 4. 自动化测试与密评量化计算

```bash
python3 tests/test_e2e.py
python3 tests/gm_assessment.py
```
