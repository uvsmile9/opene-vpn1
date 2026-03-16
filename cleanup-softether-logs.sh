#!/bin/bash
# SoftEther VPN 日志清理脚本
# 每天运行，清理超过 3 天的日志

echo "[$(date)] 开始清理 SoftEther 日志..."

# 清理服务器日志（保留最近3天）
ssh vs-hk "docker exec vpn-softether find /usr/vpnserver/server_log -name '*.log' -mtime +3 -delete"

# 清理安全日志（保留最近3天）
ssh vs-hk "docker exec vpn-softether find /usr/vpnserver/security_log -type f -mtime +3 -delete"

# 清理数据包日志（保留最近3天）
ssh vs-hk "docker exec vpn-softether find /usr/vpnserver/packet_log -type f -mtime +3 -delete"

# 检查当前日志大小
echo "当前日志大小："
ssh vs-hk "docker exec vpn-softether du -sh /usr/vpnserver/*_log/"

echo "[$(date)] 清理完成"
