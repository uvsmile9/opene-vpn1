# VPN-Relay 容器重启问题调查

**调查时间**: 2026-03-03 09:26  
**问题**: vpn-relay容器在过去24小时内发生2次非预期重启

---

## 重启记录

### 重启 #1: 2026-03-02 11:01:24

**错误类型**: AttributeError  
**错误信息**:
```
AttributeError: 'NoneType' object has no attribute 'sendto'
```

**完整堆栈**:
```python
File "/app/ope_relay/client.py", line 169, in _handle_udp_data
    udp_conn.put_data(packet.data)
File "/app/ope_relay/client.py", line 102, in put_data
    self._transport.sendto(data)
AttributeError: 'NoneType' object has no attribute 'sendto'
```

**分析**:
- UDP连接的 `_transport` 对象为 `None`
- 在 `put_data()` 方法中尝试调用 `sendto()` 时失败
- 可能原因：UDP连接已关闭，但仍尝试发送数据

---

### 重启 #2: 2026-03-03 00:55:02

**错误类型**: SSL Protocol Error  
**错误信息**:
```
application protocol failed to receive SSL data
```

**完整堆栈**:
```python
File "/usr/local/lib/python3.8/asyncio/sslproto.py", line 546, in data_received
    self._app_protocol.data_received(chunk)
File "/app/ope_relay/service.py", line 175, in data_received
    self._process_packet(packet)
```

**分析**:
- SSL协议层接收数据时失败
- 可能原因：网络中断、SSL握手失败、对端关闭连接

---

## 问题影响

### 影响范围
- 每次重启导致VPN服务中断约1-2分钟
- 所有活跃的VPN连接断开
- 用户需要重新连接

### 发生频率
- 过去24小时: 2次
- 平均间隔: 约13.5小时
- 趋势: 需要更长时间观察

---

## 根本原因分析

### 问题1: AttributeError - NoneType sendto

**代码位置**: `/app-relay/ope_relay/client.py:102`

```python
def put_data(self, data):
    if data:
        self._transport.sendto(data)  # ← 这里崩溃
        self.is_active = True
```

**问题**:
- 没有检查 `self._transport` 是否为 `None`
- UDP连接可能在 `connection_lost()` 中被关闭，但仍有数据尝试发送

**可能触发场景**:
1. UDP连接超时或被关闭
2. 异步操作中，连接关闭和数据发送的竞态条件
3. 网络异常导致transport对象被清空

---

### 问题2: SSL Protocol Error

**代码位置**: `/app/ope_relay/service.py:175`

**问题**:
- SSL层数据处理失败
- 可能是网络不稳定、对端异常断开、或SSL证书问题

**可能触发场景**:
1. vpn-proxy服务器网络波动
2. SSL连接超时
3. 中间网络设备干扰

---

## 修复方案

### ✅ 方案1: 修复 AttributeError (已实施)

**修复时间**: 2026-03-03 09:28

**修改位置**: `/app-relay/ope_relay/client.py:104`

**修改前**:
```python
def put_data(self, data):
    if data:
        self._transport.sendto(data)
        self.is_active = True
```

**修改后**:
```python
def put_data(self, data):
    if data and self._transport:  # 添加 transport 检查
        self._transport.sendto(data)
        self.is_active = True
```

**实施步骤**:
1. ✅ 备份原文件: `/app-relay/ope_relay/client.py.bak2`
2. ✅ 修改 `put_data()` 方法
3. ✅ 重启容器验证

**预期效果**:
- 防止在UDP连接已关闭时调用sendto导致崩溃
- 容器不会因AttributeError重启

---

### 方案2: 增强 SSL 错误处理 (待调查)

**目标**: SSL错误时自动重连，而不是崩溃

**需要调查**:
- 当前的错误处理机制
- 是否有重连逻辑
- 是否需要添加重试机制

---

## 下一步行动

### 立即执行
1. ✅ 记录问题详情
2. ⏳ 修复 AttributeError
3. ⏳ 测试修复效果

### 后续跟踪
1. 监控容器重启频率
2. 收集更多SSL错误的上下文
3. 评估是否需要修复SSL错误处理

---

## 监控命令

```bash
# 检查容器运行时间
ssh vs-hk "docker ps --filter name=vpn-relay --format 'Status: {{.Status}}'"

# 检查最近的错误
ssh vs-hk "docker logs vpn-relay --tail 200 | grep -E '(ERROR|AttributeError|SSL)'"

# 统计重启次数
ssh vs-hk "docker inspect vpn-relay | grep RestartCount"

# 查看最近的重启时间
ssh vs-hk "docker inspect vpn-relay | grep -E '(StartedAt|FinishedAt)'"
```

---

**状态**: 🔍 调查中  
**下次更新**: 修复 AttributeError 后
