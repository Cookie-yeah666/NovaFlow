# StudyForge 测试隔离事故报告

日期：2026-11-29

## 结论

测试路径硬阻断已经实现并通过全量回归。最终全量测试结果为
`446 passed, 1 skipped`，测试前后正式数据目录文件级变化为 `0`。

Batch 3B 仍为 `NOT ACCEPTED`。本轮没有进入 Batch 3C，没有恢复正式数据，
没有执行正式账号迁移，也没有打开正式 SQLite 数据库查询。

## 事故根因

状态：**部分确认**。

已确认的并发来源：

- 正式服务进程 PID `11096` 从 `2026-11-29 20:10:08` 开始运行。
- 其父进程是用户侧 `explorer.exe`，不是 pytest 子进程。
- `learning.db` 的修改时间约为 `20:10:10`。
- `literature.db` 的修改时间约为 `20:10:47`。
- `learning.db-wal` 的修改时间约为 `20:14:32`。

因此，上一轮观察到的正式文件变化与用户在测试期间启动的正式服务高度一致。
不能将文件哈希变化直接归因于 pytest。

尚未确认的部分：

- 没有可信的逐测试文件监视日志，无法证明上一轮 425 个测试中的每一条都没有
  连接正式库。
- 正式服务在测试期间持续持有数据库，导致无法建立完全静止的正式目录基线。
- 当前事故文件的业务内容差异尚未通过 SQLite 查询复核，因为本轮明确禁止打开
  正式数据库。

## 测试隔离实现

新增统一门禁：

- `app/test_isolation.py`
  - 规范化路径、大小写和 `..` 检查。
  - 正式目录优先阻断，白名单不能覆盖。
  - 配置缺失时 fail-closed。
  - 异常包含目标路径、操作类型和调用模块/函数/行号。
- `sitecustomize.py`
  - 带 `STUDYFORGE_TEST_MODE=1` 的 Python 子进程自动加载门禁。
- `app/__init__.py`
  - 所有 StudyForge Python 子进程在导入应用包时自动加载门禁。
- `app/config.py`
  - `Settings` 构造和目录初始化前校验数据目录及 Cloud Auth 控制库。
- `tests/conftest.py`
  - 测试数据、Cloud Auth 控制库、Runtime 安装目录和 pytest 临时目录全部隔离。
  - 允许根仅为系统临时目录和项目内 `.test-artifacts` 专用目录。

被保护的底层入口：

- SQLite `connect`，包括正式库、WAL、备份目标和恢复目标。
- 文件 open、创建、追加、截断。
- 目录创建和删除。
- 文件删除、重命名和替换。
- 文件时间戳和长度修改。
- `shutil` 复制、移动、递归复制和递归删除。
- 备份、恢复、迁移、清理和 teardown 最终落入上述入口时均被阻断。

## 新增测试

`tests/test_test_isolation_guard.py` 覆盖：

- `learning.db`、`literature.db`、`agent.db`、`sync.db`、
  `cloud_auth.db` 正式路径连接阻断。
- 迁移、备份、恢复、清理和 teardown 路径阻断。
- 项目默认路径缺失时不回退正式目录。
- 合法临时数据库仍可读写。
- `..` 越界和大小写变体阻断。
- 符号链接检查；当前 Windows 会话没有创建符号链接权限，因此该项跳过。
- 进程级门禁可在 pytest 启动后修正允许根。
- 全新 Python 子进程无需导入 pytest fixture 也能阻断正式库和文件操作。
- 非测试模式不受测试专用限制。

## 测试结果

| 测试组 | 结果 | 正式目录变化 |
| --- | ---: | ---: |
| 隔离门禁 | 20 passed, 1 skipped | 0 |
| 隔离门禁修正后 | 24 passed, 1 skipped | 0 |
| Cloud Auth | 35 passed | 0 |
| 旧账号迁移 | 15 passed | 0 |
| Batch 3B | 10 passed | 0 |
| 独立 Worker | 2 passed | 0 |
| 文献完整组 | 78 passed | 0 |
| Windows ACL | 2 passed | 0 |
| 全量测试 | 446 passed, 1 skipped | 0 |

静态验证：

- `python -m compileall -q app tests sitecustomize.py`：通过。
- `git diff --check`：通过。

全量测试证据：

`C:\Users\123\AppData\Local\Temp\studyforge-full-final-864c0f8acbb3451394792ac6635d7575`

## 当前正式文件只读审计

以下哈希通过共享读文件流计算，没有打开 SQLite：

| 文件 | 大小 | SHA-256 | 相对 Batch 0 |
| --- | ---: | --- | --- |
| `learning.db` | 712704 | `8CAC72AB94CC191E3B24B7402692A8F15F6FEF20EFA6022FB91ADAE5E7EF1994` | 改变 |
| `learning.db-wal` | 12392 | `16D37B61615F07CDBEE4C3B9EBEA5F4E120EED6219FEB7D0A80F56CF2A8D3ABE` | 改变 |
| `learning.db-shm` | 32768 | `B82A09FCC239C920C162B5B19C7756C335559CC86BA90C10F5AF8FF360D9DACC` | 改变 |
| `literature.db` | 221184 | `6365DAB210080B711C903762FFE22B66D4822F8ABC9499A9CB93837EABFAB47C` | 改变 |
| `agent.db` | 135168 | `AF83981F752822A9C79F597ECE8CABFA3F1393B4C645F4557D2CF3A6A7D441B6` | 相同 |
| `auth.db` | 32768 | `C1AAAE0916EB364C174BF2097576B9E3F3528BD7BBE098FA64CBE3C9713FCEA5` | 相同 |
| `exams.db` | 172032 | `A5BDEECB5D8E3CAFA7766D90EC4801D5BF7BF3A93003FC53476F3EB9373D512C` | 相同 |
| `library.db` | 28672 | `4E364AF48491F3662353509120B00319C3C27DA4F300E021AC7370CF9EA29C33` | 相同 |
| `literature.pre-v0.bak.db` | 4096 | `F5DD61C8245C993516893B6F3289842E3CB7D7F042A83D9004D7237C00C788D2` | 相同 |
| `sync.db` | 49152 | `5D1909AB77842960AF77F7672BC716E97AF9645464F1ED94E9025761758FBFC5` | 相同 |

相对 Batch 0 缺失：

- `agent.db-shm`
- `agent.db-wal`
- `sync.db-shm`
- `sync.db-wal`

其他状态：

- `studyforge_data\cloud_auth.db`：不存在。
- `$null`：未修改，SHA-256 仍为
  `D3EB7A5338F34370DAA6CF46C002CE075E211170047CA3824046C1B6ECDEE9B1`。
- 没有执行恢复、checkpoint、ACL 修改或真实迁移。

## 剩余风险

- 非 Python 外部进程绕过进程内门禁的问题尚未完全解决。
- 直接系统调用或故意恢复 Python 原函数的代码可以绕过进程级补丁。
- 硬链接指向正式文件时，路径规范化可能仍显示为测试路径。
- 当前正式服务仍在运行，任何后续文件级基线都可能受服务自身活动影响。

## Batch 3B 重新验收条件

隔离与自动化回归条件已经满足，但正式重新验收尚未具备：

1. 需要负责人批准维护窗口并停止正式服务。
2. 需要在服务停止后建立新的静止正式目录清单和哈希。
3. 需要确认事故文件变化内容，再决定是否需要恢复。
4. 需要重新执行 Batch 3B 隔离演练和正式目录前后对比。

在上述步骤完成前，不进入 Batch 3C，也不宣称 Batch 3B 已通过。
