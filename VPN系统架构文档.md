# VPN系统架构文档

**文档版本**: 1.1  
**创建日期**: 2026-03-02  
**更新日期**: 2026-03-16

---

## 1. 系统概述

本VPN系统采用**双服务器架构**，通过自定义中继协议实现流量转发，支持IPsec/L2TP、IKEv2和SoftEther VPN多种协议。

### 1.1 服务器角色

| 服务器 | SSH别名 | 主机名 | 内网IP | 角色 | 公网IP |
|--------|---------|--------|--------|------|--------|
| VPN代理服务器 | vp-hk | opene-vpnproxy-hk | 172.18.140.77 | 中继服务端 | 47.113.96.198 |
| VPN服务器 | vs-hk | opene-vpnserver-hk | 172.31.10.103 | VPN服务+中继客户端 | 47.83.25.37 |

---

## 2. 系统架构

### 2.1 流量转发链路

```
VPN客户端
    ↓
47.113.96.198 (vp-hk公网IP)
    ↓
[vpn-proxy容器] - 中继服务端 (端口: 443, 444, 500, 4500)
    ↓ SSL加密隧道 (端口443)
    ↓ 认证密钥: TheGreatFireWall
    ↓
[vpn-relay容器] - 中继客户端 (vs-hk)
    ↓
本地VPN服务 (127.0.0.1)
    ↓
[vpn-server] IPsec/L2TP (端口: 500, 4500)
[vpn-softether] SoftEther VPN (端口: 444→443)
```

### 2.2 端口映射关系

#### vp-hk (代理服务器)
| 外部端口 | 协议 | 容器 | 用途 |
|---------|------|------|------|
| 443 | TCP | vpn-proxy | 中继控制通道 (SSL) |
| 444 | TCP | vpn-proxy | SoftEther VPN流量转发 |
| 500 | UDP | vpn-proxy | IPsec IKE流量转发 |
| 4500 | UDP | vpn-proxy | IPsec NAT-T流量转发 |

#### vs-hk (VPN服务器)
| 外部端口 | 协议 | 容器 | 内部端口 | 用途 |
|---------|------|------|---------|------|
| 500 | UDP | vpn-server | 500 | IPsec IKE |
| 4500 | UDP | vpn-server | 4500 | IPsec NAT-T |
| 444 | TCP | vpn-softether | 443 | SoftEther VPN管理 |

---

## 3. 容器配置

### 3.1 vpn-proxy (vp-hk)

**镜像**: `opene/vpn-proxy:latest` (本地构建)  
**网络模式**: bridge

| 配置项 | 值 |
|--------|---|
| 挂载卷 | `/app-proxy/vpn.crt → /vpn.crt`, `/app-proxy/vpn.key → /vpn.key` |
| 环境变量 | `REMOTE_LISTENER=` (空值，作为服务端) |
| 重启策略 | always |
| 构建目录 | `/app-proxy/` (Dockerfile) |

**运行逻辑**:
- 运行 `relay_server.py` 作为中继服务端
- 监听端口443接受SSL加密的中继连接
- 使用SSL证书进行双向认证
- 接受客户端认证 (context: "vpn-server", 密钥: "TheGreatFireWall")
- 转发TCP 444、UDP 500、UDP 4500端口的流量

---

### 3.2 vpn-relay (vs-hk)

**镜像**: `opene/vpn-relay:latest` (本地构建)  
**网络模式**: host

| 配置项 | 值 |
|--------|---|
| 挂载卷 | `/app-relay/vpn.crt → /vpn.crt`, `/app-relay/vpn.key → /vpn.key` |
| 环境变量 | `REMOTE_LISTENER=47.113.96.198` |
| 重启策略 | always |
| 构建目录 | `/app-relay/` (deploy/Dockerfile_vpn-relay) |

**启动参数**:
- `-k TheGreatFireWall`: 认证密钥
- `-s 47.113.96.198`: 中继服务器地址
- `-u`: UDP端口映射 — `127.0.0.1:500 → 0.0.0.0:500`, `127.0.0.1:4500 → 0.0.0.0:4500`
- `-t`: TCP端口映射 — `127.0.0.1:444 → 0.0.0.0:444`

**运行逻辑**:
1. 连接到 47.113.96.198:443 (SSL加密)
2. 使用密钥进行认证
3. 请求远程监听: TCP 444, UDP 500, UDP 4500
4. 将远程流量转发到本地127.0.0.1对应端口
5. 连接失败时自动重试

---

### 3.3 vpn-server (vs-hk)

**镜像**: `hwdsl2/ipsec-vpn-server:latest`  
**网络模式**: bridge  
**特权模式**: 是

| 配置项 | 值 |
|--------|---|
| VPN_DNS_NAME | vpn1.kaicangle.com |
| VPN_IPSEC_PSK | KAICANGLE |
| 端口映射 | 500/udp, 4500/udp |
| 用户数 | 47个账号 |
| 重启策略 | always |

**服务组件**: Libreswan (IPsec) + xl2tpd (L2TP)

---

### 3.4 vpn-softether (vs-hk)

**镜像**: `siomiz/softethervpn:latest`  
**网络模式**: bridge  
**CPU限制**: 1.5核

| 配置项 | 值 |
|--------|---|
| 挂载卷 | `/app-relay/softether-vpn-data/vpn_server.config → /usr/vpnserver/vpn_server.config` |
| 端口映射 | 444(宿主机) → 443(容器) |
| 特殊权限 | CAP_NET_ADMIN |
| 重启策略 | always |

---

## 4. 安全机制

### 4.1 SSL/TLS加密
- **证书文件**: vpn.crt / vpn.key
- **用途**: 中继通道加密 (vpn-proxy ↔ vpn-relay)

### 4.2 认证机制
- **认证密钥**: `TheGreatFireWall`
- **认证上下文**: `vpn-server`
- **认证方式**: 基于密钥的双向认证

### 4.3 VPN认证
- **IPsec PSK**: `KAICANGLE`
- **用户认证**: 用户名/密码 (47个账号)

---

## 5. 网络拓扑

### 5.1 Docker网络

#### vp-hk
```
docker0: 172.17.0.1/16
  └─ vpn-proxy: 172.17.0.2
```

#### vs-hk
```
docker0: 172.17.0.1/16
  ├─ vpn-softether: 172.17.0.2
  └─ vpn-server: 172.17.0.3

host network:
  └─ vpn-relay (使用宿主机网络)
```

### 5.2 流量路径示例

#### IPsec VPN连接
```
客户端 → 47.113.96.198:500 → vpn-proxy → [SSL隧道:443] → vpn-relay → 127.0.0.1:500 → vpn-server
```

#### SoftEther VPN连接
```
客户端 → 47.113.96.198:444 → vpn-proxy → [SSL隧道:443] → vpn-relay → 127.0.0.1:444 → vpn-softether
```

---

## 6. 运维信息

### 6.1 镜像构建与部署

```bash
# vp-hk: 构建 vpn-proxy
cd /app-proxy && docker build -t opene/vpn-proxy:latest .
docker rm -f vpn-proxy
docker run -d --name vpn-proxy --restart always \
  -v /app-proxy/vpn.crt:/vpn.crt -v /app-proxy/vpn.key:/vpn.key \
  -p 443:443/tcp -p 444:444/tcp -p 500:500/udp -p 4500:4500/udp \
  -e REMOTE_LISTENER= opene/vpn-proxy:latest

# vs-hk: 构建 vpn-relay
cd /app-relay && docker build -f deploy/Dockerfile_vpn-relay -t opene/vpn-relay:latest .
docker rm -f vpn-relay
docker run -d --name vpn-relay --restart always --network host \
  -v /app-relay/vpn.crt:/vpn.crt -v /app-relay/vpn.key:/vpn.key \
  -e REMOTE_LISTENER=47.113.96.198 opene/vpn-relay:latest
```

### 6.2 日志查看
```bash
ssh vp-hk "docker logs vpn-proxy --tail 100"   # 中继服务端
ssh vs-hk "docker logs vpn-relay --tail 100"    # 中继客户端
ssh vs-hk "docker logs vpn-server --tail 100"   # IPsec VPN
ssh vs-hk "docker logs vpn-softether --tail 100" # SoftEther
```

### 6.3 重启顺序
```bash
# 先重启服务端，再重启客户端
ssh vp-hk "docker restart vpn-proxy"
sleep 10
ssh vs-hk "docker restart vpn-relay"
```

---

## 7. 已知问题

### 7.1 容器重启时的连接错误
- **现象**: vpn-relay重启后出现 `Connection refused`
- **原因**: vpn-proxy未就绪时vpn-relay尝试连接
- **影响**: 1-2分钟内自动恢复，已有重试机制

### 7.2 CRC错误
- **现象**: vpn-proxy日志中出现 `PacketCRCError`
- **原因**: 非VPN客户端的HTTP请求 (扫描器等)
- **影响**: 无，正常的安全过滤

---

## 8. 客户端连接信息

### 8.1 IPsec/L2TP VPN
```
服务器地址: vpn1.kaicangle.com (或 47.113.96.198)
IPsec PSK: KAICANGLE
用户名/密码: 见 vpn-server 环境变量配置
```

### 8.2 SoftEther VPN
```
服务器地址: 47.113.96.198
端口: 444
协议: TCP
```

---

## 9. 技术栈

- **容器化**: Docker
- **中继协议**: 自定义 ope_relay 协议
- **VPN协议**: Libreswan (IPsec), xl2tpd (L2TP), SoftEther
- **编程语言**: Python 3.13
- **基础镜像**: python:3.13-slim

---

## 10. 备份项目

- SSL证书: `/app-proxy/vpn.crt`, `/app-proxy/vpn.key` (vp-hk)
- SSL证书: `/app-relay/vpn.crt`, `/app-relay/vpn.key` (vs-hk)
- SoftEther配置: `/app-relay/softether-vpn-data/vpn_server.config`
- VPN账号配置: vpn-server 容器环境变量 (`/app-relay/vpn-server.env`)
- 镜像备份: `/opt/opene-vpn-proxy-20260316.tar.gz` (vp-hk), `/opt/opene-vpn-relay-20260316.tar.gz` (vs-hk)
