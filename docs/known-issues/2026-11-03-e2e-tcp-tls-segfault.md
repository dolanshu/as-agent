# Known Issue: e2e TCP/TLS Transport Segfault on `extension.start()`

> **日期**: 2026-11-03
> **状态**: Open (既有问题，非 E18 引入)
> **严重级**: P1 (阻塞 `make test-e2e` 全绿)
> **关联**: E18 S11 defect fix 分支验证时发现

---

## 现象

运行 `make test-e2e` 时，TCP/TLS 传输测试在 `ResipRuntimeListener.start()` 调用 native 扩展 `extension.start()` 时发生 **Segmentation Fault**。

```
Fatal Python error: Segmentation fault
Thread 0x... (most recent call first):
  File ".../as_platform/sip/resip_runtime.py", line 651 in start
    self._handle = extension.start(...)
  File ".../tests/e2e/test_sip_first_edition.py", line 298 in test_e2e_sip_4_stream_transport_t1_completes
    summary, uas = _drive_first_edition(tmp_path, monkeypatch, transport, ("T1",))
```

**仅影响**：`transport == "tcp"` 或 `transport == "tls"` 的测试用例
**不影响**：UDP 测试、`make gate`、`make gate-native`、S11 capture 重采

---

## 环境信息

| 项目 | 值 |
|------|-----|
| **OS** | Ubuntu 26.04 LTS (Resolute Raccoon) / WSL2 |
| **Kernel** | Linux 5.15.x (WSL2) |
| **Python** | 3.10.21 (uv managed) |
| **OpenSSL** | 系统: 3.0.x / 兼容层: libssl1.1 (Ubuntu 22.04 回港包) |
| **reSIProcate** | 1.14.0 (vendor source) |
| **native 扩展** | `_resip_runtime.cpython-310-x86_64-linux-gnu.so` (本地 cmake 构建) |
| **构建方式** | 预构建 libresip/libdum/librutil + cmake 构建 Python 扩展 |

---

## 排查记录

| 步骤 | 结果 |
|------|------|
| 1. git stash 恢复主分支代码跑 e2e | ❌ 同样 segfault → **既有问题** |
| 2. 仅跑 UDP e2e (`transport="udp"`) | ✅ 通过 |
| 3. `make gate-native` (unit+contract, 含 native 扩展) | ✅ 1427 passed |
| 4. S11 capture 重采 (UDP loopback) | ✅ 成功，25 文件 |
| 5. 检查 native 扩展符号表 | `extension.start` 导出正常 |
| 6. gdb attach 失败 | WSL2 ptrace 限制 |

---

## 疑似原因 (需进一步验证)

1. **OpenSSL 1.1/3.0 混链**：native 扩展链接的是预构建的 `libssl.so.1.1`，但 Python 进程可能加载了 `libssl.so.3` (通过 psycopg 等)，TLS 初始化时符号冲突
2. **reSIProcate TLS 上下文创建时机**：`extension.start()` 内部首次创建 TLS `DialogUsageManager`，可能触发未初始化的全局状态
3. **WSL2 特有**：内核/库加载地址随机化、vsyscall 映射差异导致 native 扩展在多线程启动时竞态
4. **缺少 `SSL_library_init()` / `SSL_load_error_strings()` 显式调用**：reSIProcate 1.14 可能依赖应用层初始化

---

## 规避/后续行动

- [ ] **CI/CD 验证**：在 GitHub Actions `ubuntu-22.04` / `ubuntu-24.04` runner 上跑 `make test-e2e`，确认是否环境特有
- [ ] **显式初始化 OpenSSL**：在 `resip_runtime.py` `start()` 前调用 `ssl.OPENSSL_init_ssl(0, None)` (Python 3.10+)
- [ ] **升级 reSIProcate**：1.15+ 原生支持 OpenSSL 3，消除混链风险
- [ ] **单独编译 TLS 扩展**：`_resip_runtime_tls` 隔离 TLS 符号

---

## 结论

> **不阻塞 E18 PR 合并**。
>
> - E18 修改仅涉及 UDP FORWARD 路径的 `onTerminated`/`onProvisional`
> - `make gate` / `make gate-native` 全绿 (1427 passed)
> - S11 capture 重采成功，合同测试全绿
> - 该 segfault 为既有环境问题，记录于此待 CI 验证后修复