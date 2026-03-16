# VPN-Proxy & Relay 修复记录

**修复时间**: 2026-03-16 09:48 ~ 10:00  
**状态**: ✅ 已完成

---

## 问题1：vpn-proxy `Bad file descriptor` 错误

**现象**: vpn-proxy 日志中频繁出现 `OSError: [Errno 9] Bad file descriptor`

**错误堆栈**:
```
File "/app/ope_relay/service.py", line 147, in connection_lost
    logger.info('{} - lost relay connection'.format(self._socket))
File "/app/ope_relay/service.py", line 45, in __str__
    src_ip, src_port = self.orginal_socket.getpeername()
OSError: [Errno 9] Bad file descriptor
```

**触发路径**（两条）:
1. `RelayService.connection_lost` → `RelaySocket.__str__` → `getpeername()`
2. `ServerTCPConn.connection_lost` (server.py:52) → `RelayService.__str__` → `RelaySocket.__str__` → `getpeername()`

**根因**: `RelaySocket.__str__()` 每次调用都执行 `getpeername()`，但在 `connection_lost` 回调时 socket 已关闭

**影响**: 产生大量 ERROR 日志，不影响服务但干扰排查

**修复**: 在 `__init__` 中缓存地址字符串，`__str__` 直接返回缓存值

**修改文件**: `ope_relay/service.py`（vp-hk 和 vs-hk 都改了）

```python
# 修改前
def __init__(self, transport):
    self._transport = transport
    self.orginal_socket = transport.get_extra_info('socket')
    self.src_ip, self.src_port = self.orginal_socket.getpeername()
    self._queue = asyncio.Queue()
    asyncio.get_event_loop().create_task(self._run())

def __str__(self):
    src_ip, src_port = self.orginal_socket.getpeername()
    dst_ip, dst_port = self.orginal_socket.getsockname()
    return '{}:{}<>{}:{}'.format(src_ip, src_port, dst_ip, dst_port)

# 修改后
def __init__(self, transport):
    self._transport = transport
    self.orginal_socket = transport.get_extra_info('socket')
    self.src_ip, self.src_port = self.orginal_socket.getpeername()
    dst_ip, dst_port = self.orginal_socket.getsockname()
    self._str = '{}:{}<>{}:{}'.format(self.src_ip, self.src_port, dst_ip, dst_port)
    self._queue = asyncio.Queue()
    asyncio.get_event_loop().create_task(self._run())

def __str__(self):
    return self._str
```

---

## 问题2：vpn-relay 频繁崩溃重启（13次）

**现象**: vpn-relay 容器累计重启 13 次，最近一次启动时连续崩溃 2 次才稳定

**错误堆栈**:
```
File "/app/ope_relay/client.py", line 169, in _handle_udp_data
    udp_conn.put_data(packet.data)
File "/app/ope_relay/client.py", line 102, in put_data
    self._transport.sendto(data)
AttributeError: 'NoneType' object has no attribute 'sendto'
```

**根因**: UDP 连接关闭后 `_transport` 变为 None，但仍有数据尝试发送，导致崩溃

**影响**: 每次重启导致所有 VPN 连接中断 1-2 分钟

**修复**: `put_data()` 增加空值检查；`error_received()` 将 `ConnectionRefusedError` 降级为 debug

**修改文件**: `ope_relay/client.py`（vs-hk）

```python
# put_data 修改前
def put_data(self, data):
    if data:
        self._transport.sendto(data)
        self.is_active = True

# put_data 修改后
def put_data(self, data):
    if data and self._transport:
        self._transport.sendto(data)
        self.is_active = True

# error_received 修改前
@staticmethod
def error_received(exc):
    logger.exception('error received: %r', exc)

# error_received 修改后
@staticmethod
def error_received(exc):
    if isinstance(exc, ConnectionRefusedError):
        logger.debug("Ignoring ConnectionRefusedError: %r", exc)
        return
    logger.exception("error received: %r", exc)
```

---

## 问题3：容器内修改不持久

**现象**: 用 `docker exec` 直接修改容器内文件，容器重启后修改丢失

**根因**: 两个镜像都是本地 build 的（`RepoDigests` 为空），代码通过 Dockerfile `ADD` 指令打包进镜像，不是挂载的

**正确流程**:
1. 修改宿主机源码
2. `docker build` 重建镜像
3. `docker rm -f` + `docker run` 重建容器

**重建命令**:
```bash
# vp-hk 重建 vpn-proxy
cd /app-proxy
docker build -t opene/vpn-proxy:latest .
docker rm -f vpn-proxy
docker run -d --name vpn-proxy --restart always \
  -v /app-proxy/vpn.crt:/vpn.crt \
  -v /app-proxy/vpn.key:/vpn.key \
  -p 443:443/tcp -p 444:444/tcp \
  -p 500:500/udp -p 4500:4500/udp \
  -e REMOTE_LISTENER= \
  opene/vpn-proxy:latest

# vs-hk 重建 vpn-relay
cd /app-relay
docker build -f deploy/Dockerfile_vpn-relay -t opene/vpn-relay:latest .
docker rm -f vpn-relay
docker run -d --name vpn-relay --restart always \
  --network host \
  -v /app-relay/vpn.crt:/vpn.crt \
  -v /app-relay/vpn.key:/vpn.key \
  -e REMOTE_LISTENER=47.113.96.198 \
  opene/vpn-relay:latest
```

---

## 修改文件汇总

| 服务器 | 宿主机文件 | 改动 |
|--------|-----------|------|
| vp-hk | `/app-proxy/ope_relay/service.py` | `RelaySocket.__str__` 缓存地址 |
| vs-hk | `/app-relay/ope_relay/service.py` | 同上 |
| vs-hk | `/app-relay/ope_relay/client.py` | `put_data` 空值检查 + `error_received` 降级 |

## 修复后验证

- vpn-proxy: 0 个 ERROR，中继连接正常 ✅
- vpn-relay: 启动成功，连接已建立，无崩溃 ✅
- 修改已固化到镜像中，容器重启不会丢失 ✅

---

## 备注

- 镜像未 push 到远程仓库（两台服务器均未登录 Docker Registry）
- 镜像已 save 到本地备份:
  - vp-hk: `/opt/opene-vpn-proxy-20260316.tar.gz` (47MB, Python 3.8 版本)
  - vs-hk: `/opt/opene-vpn-relay-20260316.tar.gz` (47MB, Python 3.8 版本)
- 如需在其他机器部署，需将源码同步后本地 build
- vp-hk 备份文件: `/app-proxy/ope_relay.bak.20260316/`
- vs-hk 备份文件: `/app-relay/ope_relay.bak.20260316/`

---

## 升级 Python 3.8 → 3.13

**升级时间**: 2026-03-16 10:14 ~ 10:22

### 升级原因

代码中大量使用了 Python 3.10 起 deprecated、3.12 已移除的 asyncio API：
- `asyncio.get_event_loop()` — 3.10 deprecated
- `asyncio.ensure_future(coro, loop=loop)` — `loop` 参数 3.10 deprecated，3.12 移除

### API 替换规则

| 旧写法 | 新写法 |
|--------|--------|
| `asyncio.get_event_loop()` (回调中) | `asyncio.get_running_loop()` |
| `asyncio.ensure_future(coro, loop=loop)` | `asyncio.get_running_loop().create_task(coro)` |
| `loop = asyncio.get_event_loop()` + `loop.run_until_complete(...)` (入口) | `asyncio.run(...)` |
| `async def _start(self, loop):` (传递 loop 参数) | `async def _start(self):` + 内部 `asyncio.get_running_loop()` |

### 修改的文件（4个，两台服务器各一份）

| 文件 | 改动点数 |
|------|---------|
| `ope_relay/service.py` | 1 处 (`get_event_loop` → `get_running_loop`) |
| `ope_relay/server.py` | 7 处 (去掉 loop 参数传递，替换所有 deprecated 调用) |
| `ope_relay/client.py` | 6 处 (同上) |
| `ope_relay/async_proxy.py` | 1 处 (入口改为 `asyncio.run()`) |

### Dockerfile 变更

```dockerfile
# 修改前
FROM python:3.8-slim

# 修改后
FROM python:3.13-slim
```

- vp-hk: `/app-proxy/Dockerfile`
- vs-hk: `/app-relay/deploy/Dockerfile_vpn-relay`

### 重建命令

```bash
# vp-hk
cd /app-proxy && docker build -t opene/vpn-proxy:latest .
docker rm -f vpn-proxy
docker run -d --name vpn-proxy --restart always \
  -v /app-proxy/vpn.crt:/vpn.crt -v /app-proxy/vpn.key:/vpn.key \
  -p 443:443/tcp -p 444:444/tcp -p 500:500/udp -p 4500:4500/udp \
  -e REMOTE_LISTENER= opene/vpn-proxy:latest

# vs-hk
cd /app-relay && docker build -f deploy/Dockerfile_vpn-relay -t opene/vpn-relay:latest .
docker rm -f vpn-relay
docker run -d --name vpn-relay --restart always --network host \
  -v /app-relay/vpn.crt:/vpn.crt -v /app-relay/vpn.key:/vpn.key \
  -e REMOTE_LISTENER=47.113.96.198 opene/vpn-relay:latest
```

### 验证结果

- Python 版本: 3.13.12 ✅
- vpn-proxy: 0 个 ERROR，中继连接正常 ✅
- vpn-relay: 启动成功，连接已建立，无崩溃 ✅
- 镜像大小: 126MB（与 3.8 的 130MB 基本持平）

### 回滚方案

```bash
# 恢复源码
ssh vp-hk "rm -rf /app-proxy/ope_relay && cp -r /app-proxy/ope_relay.bak.20260316 /app-proxy/ope_relay"
ssh vp-hk "sed -i 's/FROM python:3.13-slim/FROM python:3.8-slim/' /app-proxy/Dockerfile"

ssh vs-hk "rm -rf /app-relay/ope_relay && cp -r /app-relay/ope_relay.bak.20260316 /app-relay/ope_relay"
ssh vs-hk "sed -i 's/FROM python:3.13-slim/FROM python:3.8-slim/' /app-relay/deploy/Dockerfile_vpn-relay"

# 然后重新 build + 重建容器（同上述重建命令）
```

或直接加载之前 save 的镜像：
```bash
ssh vp-hk "docker load < /opt/opene-vpn-proxy-20260316.tar.gz"
ssh vs-hk "docker load < /opt/opene-vpn-relay-20260316.tar.gz"
```
