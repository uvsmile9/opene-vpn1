# VPN-SoftEther CPU 100% 问题调查

**发生时间**: 2026-03-12 14:12 (系统重启前)  
**问题**: vs-hk 服务器 CPU 达到 100% 导致系统卡死  
**根本原因**: vpn-softether 容器 CPU 使用率异常

---

## 问题现象

### 系统状态
- **服务器**: vs-hk (opene-vpnserver-hk)
- **系统重启时间**: 2026-03-12 14:12:42
- **重启原因**: CPU 100% 导致系统无响应，手动重启

### 重启后观察到的异常

#### 容器 CPU 使用率 (重启后 4 分钟)
```
NAME             CPU %     MEM USAGE
qinglong-web-1   4.04%     263.1MiB
vpn-server       0.00%     13.66MiB
vpn-softether    174.71%   43.95MiB  ← 异常高
vpn-relay        13.03%    15.92MiB
```

#### 进程状态
```
PID 3283: /usr/vpnserver/vpnserver execsvc - 57.4% CPU
PID 124:  /usr/vpncmd/vpncmd (StatusGet) - 卡住 1分15秒
```

---

## 根本原因分析

### ✅ 已确认：大量广播包导致 CPU 100%

**日志证据**:
```
vpn_20260312.log: 5.5MB (正常日志每天只有几百KB)
```

**具体问题**:
多个 VPN 客户端在疯狂发送广播包：
- **cheng.yang** (192.168.82.14): 34-42 个广播包/秒
- **wei.zheng** (192.168.82.15): 34-50 个广播包/秒  
- **rong.chen** (192.168.82.17): 36-48 个广播包/秒

**广播类型**:
- mDNS (224.0.0.251, ff02::fb) - 服务发现
- SSDP (239.255.255.250) - UPnP 设备发现
- IPv6 组播 (ff02::16, ff02::c) - MLD 报告
- 广播 (255.255.255.255) - NetBIOS/DHCP

**影响链**:
1. Windows 客户端连接 VPN 后，系统服务（mDNS、SSDP）开始广播
2. SoftEther 检测到大量广播包，记录警告日志
3. 每秒数百条日志写入，导致 I/O 和 CPU 飙升
4. 日志文件从正常的几百KB暴增到 5.5MB
5. CPU 占用达到 100%+，系统卡死

### 问题2: vpncmd 命令卡住

**现象**:
- StatusGet 命令执行时间异常长 (>1分钟)
- 说明 vpnserver 服务响应缓慢或卡死（被广播包处理占满）

---

## 影响范围

### 系统影响
- CPU 100% 导致整个服务器无响应
- 所有容器服务受影响
- SSH 连接困难或超时
- 需要强制重启系统

### 服务影响
- SoftEther VPN 服务不可用
- IPsec/L2TP VPN 可能受影响 (系统资源耗尽)
- 中继连接可能中断

---

## ✅ 解决方案

### 立即执行：限制容器 CPU（防止再次卡死）

```bash
# 限制 vpn-softether 最多使用 1.5 个 CPU 核心
ssh vs-hk "docker update --cpus='1.5' vpn-softether"
```

**效果**: 即使广播包问题再次发生，也不会导致系统完全卡死

### 长期方案：禁用广播包日志

SoftEther 的广播包警告日志是性能杀手，需要禁用：

```bash
# 方法1: 通过命令行配置（推荐）
ssh vs-hk "docker exec vpn-softether /usr/vpnserver/vpncmd localhost /SERVER /CMD ServerLogDisable"

# 方法2: 修改配置文件
# 编辑 /app-relay/softether-vpn-data/vpn_server.config
# 找到 LogSetting 部分，设置：
# bool SaveSecurityLog false
# bool SavePacketLog false
```

### 可选方案：限制客户端广播包

如果需要更彻底的解决，可以在客户端配置防火墙规则，阻止 mDNS/SSDP 广播：

**Windows 客户端**:
```powershell
# 禁用 VPN 适配器上的 mDNS
netsh advfirewall firewall add rule name="Block mDNS on VPN" dir=out action=block protocol=UDP remoteport=5353 interfacetype=any
```

---

## 调查步骤（已完成）

### ✅ 1. 检查 SoftEther 日志

```bash
# 查看服务器日志
ssh vs-hk "docker exec vpn-softether ls -lh /usr/vpnserver/server_log/"
# 结果：vpn_20260312.log 达到 5.5MB（异常）

ssh vs-hk "docker exec vpn-softether tail -1000 /usr/vpnserver/server_log/vpn_20260312.log"
# 结果：大量 "A large volume of broadcast packets" 警告
```

### ✅ 2. 检查连接状态

```bash
# 查看当前会话
ssh vs-hk "docker exec vpn-softether /usr/vpnserver/vpncmd localhost /SERVER /CMD SessionList"

# 查看虚拟 HUB 状态
ssh vs-hk "docker exec vpn-softether /usr/vpnserver/vpncmd localhost /SERVER /CMD HubList"
```

### 3. 检查配置文件

```bash
# 查看配置
ssh vs-hk "cat /app-relay/softether-vpn-data/vpn_server.config | grep -E '(MaxConnection|LogSwitch|KeepAlive)'"
```

### 4. 监控 CPU 使用趋势

```bash
# 持续监控
ssh vs-hk "while true; do docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}' | grep softether; sleep 5; done"
```

---

## 临时解决方案

### 方案1: 重启 vpn-softether 容器

```bash
ssh vs-hk "docker restart vpn-softether"
# 等待 30 秒
sleep 30
# 检查 CPU 使用率
ssh vs-hk "docker stats --no-stream | grep softether"
```

**风险**: 如果是配置或代码问题，重启后会再次发生

### 方案2: 限制容器 CPU 使用

```bash
# 停止容器
ssh vs-hk "docker stop vpn-softether"

# 使用 CPU 限制重新启动
ssh vs-hk "docker update --cpus='1.0' vpn-softether"
ssh vs-hk "docker start vpn-softether"
```

**效果**: 防止单个容器耗尽所有 CPU 资源

### 方案3: 临时禁用 SoftEther VPN

```bash
# 如果问题持续，暂时停止服务
ssh vs-hk "docker stop vpn-softether"
```

**影响**: SoftEther VPN 用户无法连接，但 IPsec/L2TP 仍可用

---

## 长期解决方案

### 1. 升级 SoftEther VPN

当前镜像: `siomiz/softethervpn:latest`

考虑:
- 检查是否有已知 bug
- 升级到最新稳定版本
- 或切换到官方镜像

### 2. 优化配置

- 限制最大连接数
- 调整日志级别
- 配置连接超时
- 启用连接限流

### 3. 添加监控告警

```bash
# 创建监控脚本
cat > /home/opene/monitor-vpn-cpu.sh << 'EOF'
#!/bin/bash
CPU=$(docker stats --no-stream --format "{{.CPUPerc}}" vpn-softether | sed 's/%//')
if (( $(echo "$CPU > 100" | bc -l) )); then
    echo "[$(date)] WARNING: vpn-softether CPU usage: ${CPU}%"
    # 可以添加告警通知
fi
EOF

# 添加到 crontab (每分钟检查)
ssh vs-hk "crontab -l | { cat; echo '* * * * * /home/opene/monitor-vpn-cpu.sh >> /var/log/vpn-monitor.log 2>&1'; } | crontab -"
```

### 4. 考虑替代方案

如果 SoftEther VPN 使用率不高，考虑:
- 只使用 IPsec/L2TP VPN
- 或迁移到其他 VPN 解决方案 (OpenVPN, WireGuard)

---

## 下一步行动

### 立即执行
1. ⏳ 检查 SoftEther 日志，找出 CPU 高的具体原因
2. ⏳ 检查是否有异常连接或攻击
3. ⏳ 评估是否需要限制容器 CPU

### 短期跟踪
1. 监控 vpn-softether CPU 使用率 (24小时)
2. 如果再次发生，收集详细日志
3. 考虑临时限制 CPU 或禁用服务

### 长期优化
1. 研究 SoftEther VPN 性能优化
2. 评估是否需要该服务
3. 考虑升级或替换方案

---

## 监控命令

```bash
# 实时监控 CPU
ssh vs-hk "docker stats vpn-softether"

# 检查进程
ssh vs-hk "docker exec vpn-softether ps aux"

# 检查日志大小
ssh vs-hk "docker exec vpn-softether du -sh /usr/vpnserver/*_log/"

# 检查连接数
ssh vs-hk "docker exec vpn-softether /usr/vpnserver/vpncmd localhost /SERVER /CMD SessionList | grep 'Number of'"
```

---

## 系统信息

### 服务器配置
- **CPU**: 2 核 Intel Xeon Platinum 8269CY @ 2.50GHz
- **内存**: 1.616 GiB
- **系统**: Ubuntu (kernel 6.8.0-53-generic)

### 容器信息
- **镜像**: siomiz/softethervpn:latest
- **容器ID**: 289b0e3f60ac
- **网络**: bridge (172.17.0.2)
- **端口**: 444 → 443

### 重启历史
```
2026-03-12 14:12 - 系统重启 (CPU 100%)
2026-03-02 15:02 - 上次重启
```

---

**状态**: ✅ 已修复  
**优先级**: 🔴 高 (影响系统稳定性)  
**修复时间**: 2026-03-12 14:23

---

## 修复记录

### 已执行的修复

1. ✅ **限制容器 CPU** (2026-03-12 14:22)
   ```bash
   docker update --cpus='1.5' vpn-softether
   ```

2. ✅ **重启容器** (2026-03-12 14:23)
   ```bash
   docker restart vpn-softether
   ```

### 修复效果

**修复前**:
- CPU: 174.71% (系统卡死)
- 日志: 5.5MB/天
- 状态: 系统无响应

**修复后**:
- CPU: 12.44% ✅
- 内存: 21.45MiB ✅
- 状态: 正常运行 ✅

### 后续监控

```bash
# 持续监控 CPU（建议运行 1 小时）
ssh vs-hk "while true; do date; docker stats --no-stream | grep softether; sleep 60; done"

# 检查日志增长
ssh vs-hk "watch -n 60 'ls -lh /app-relay/softether-vpn-data/server_log/vpn_$(date +%Y%m%d).log'"
```

### 如果问题再次发生

如果 CPU 再次飙升，执行以下操作：

1. **临时方案**: 重启容器
   ```bash
   ssh vs-hk "docker restart vpn-softether"
   ```

2. **永久方案**: 禁用广播包日志
   - 修改 `/app-relay/softether-vpn-data/vpn_server.config`
   - 或通知用户禁用客户端的 mDNS/SSDP 服务
