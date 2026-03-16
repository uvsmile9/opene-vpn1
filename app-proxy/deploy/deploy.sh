#!/bin/bash -xe
#
# OPENE TECHNOLOGIES CONFIDENTIAL
# _______________________________________
#
#  [2020] - [2021] Opene Technologies Incorporated
#  All Rights Reserved.
#
# NOTICE: All information contained herein is, and remains the property of Opene Technologies
# Incorporated and its suppliers, if any.  The intellectual and technical concepts contained herein
# are proprietary to Opene Technologies Incorporated and its suppliers and may be covered by
# U.S. and Foreign Patents, patents in process, and are protected by trade secret or copyright
# law. Dissemination of this information or reproduction of this material is strictly forbidden
# unless prior written permission is obtained from Opene Technologies Incorporated.
#

config_json=$1
user_env=$2
ssh_rsa=$3
ssl_cert=$4
ssl_key=$5

dir=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )

run_remote() {
    cmd=$1
    shift
    chmod 0400 ${ssh_rsa}
    $cmd -o UserKnownHostsFile=/dev/null -o StrictHostKeyChecking=no -i ${ssh_rsa} $*
}

tmpdir=$(mktemp -d "${TMPDIR:-/tmp/}$(basename $0).XXXXXXXXXXXX")
trap "rm -rf ${tmpdir}" EXIT

proxy_ip=$(jq -r ".vpn_proxy_ip" ${config_json})
server_ip=$(jq -r ".vpn_server_ip" ${config_json})
if [ $(jq -r ".listener" ${config_json}) == "server" ]; then
    proxy_connect_ip=${server_ip}
    server_connect_ip=""
else
    proxy_connect_ip=""
    server_connect_ip=${proxy_ip}
fi

# Deploy proxy
run_remote ssh root@${proxy_ip} "rm -rf /app-proxy && mkdir -p /app-proxy"
run_remote scp ${dir}/../relay_server.py root@${proxy_ip}:/app-proxy/
run_remote scp ${dir}/../requirements.txt root@${proxy_ip}:/app-proxy/
run_remote scp -r ${dir}/../ope_relay root@${proxy_ip}:/app-proxy/
run_remote scp -r ${dir}/../deploy root@${proxy_ip}:/app-proxy/
run_remote scp ${ssl_cert} root@${proxy_ip}:/app-proxy/vpn.crt
run_remote scp ${ssl_key} root@${proxy_ip}:/app-proxy/vpn.key
run_remote ssh root@${proxy_ip} /app-proxy/deploy/run-proxy.sh ${proxy_connect_ip}

# Generate environment file
cp $user_env ${tmpdir}/vpn-server.env
vpn_user=$(cat ${tmpdir}/vpn-server.env |grep VPN_ACCOUNTS |awk -F= '{print $2}' |awk -F\; '{print $1}' |awk -F: '{print $1}')
vpn_pass=$(cat ${tmpdir}/vpn-server.env |grep VPN_ACCOUNTS |awk -F= '{print $2}' |awk -F\; '{print $1}' |awk -F: '{print $2}')
addl_user=$(cat ${tmpdir}/vpn-server.env |grep VPN_ACCOUNTS |awk -F= '{print $2}' |awk -F\; '{for (i=2; i<=NF; i++) print $i}' |awk -F: '{print $1}')
addl_pass=$(cat ${tmpdir}/vpn-server.env |grep VPN_ACCOUNTS |awk -F= '{print $2}' |awk -F\; '{for (i=2; i<=NF; i++) print $i}' |awk -F: '{print $2}')
echo VPN_USER=${vpn_user} >> ${tmpdir}/vpn-server.env
echo VPN_PASSWORD=${vpn_pass} >> ${tmpdir}/vpn-server.env
echo VPN_ADDL_USERS=${addl_user} >> ${tmpdir}/vpn-server.env
echo VPN_ADDL_PASSWORDS=${addl_pass} >> ${tmpdir}/vpn-server.env

# Deploy server
run_remote ssh root@${server_ip} "rm -rf /app-relay && mkdir -p /app-relay"
run_remote scp ${tmpdir}/vpn-server.env root@${server_ip}:/app-relay/
run_remote scp ${dir}/../relay_client.py root@${server_ip}:/app-relay/
run_remote scp ${dir}/../requirements.txt root@${server_ip}:/app-relay/
run_remote scp -r ${dir}/../ope_relay root@${server_ip}:/app-relay/
run_remote scp -r ${dir}/../deploy root@${server_ip}:/app-relay/
run_remote scp ${ssl_cert} root@${server_ip}:/app-relay/vpn.crt
run_remote scp ${ssl_key} root@${server_ip}:/app-relay/vpn.key
run_remote ssh root@${server_ip} /app-relay/deploy/run-relay.sh ${server_connect_ip}
