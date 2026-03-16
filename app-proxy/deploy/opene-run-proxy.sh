#!/bin/bash -e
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

dir=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )
remote_listener=$1

docker rm -f vpn-proxy 2> /dev/null || true

# Start new service
docker run \
       -dit \
       -v ${dir}/../vpn.crt:/vpn.crt \
       -v ${dir}/../vpn.key:/vpn.key \
       -p 443:443/tcp \
       -p 444:444/tcp \
       -p 500:500/udp \
       -p 4500:4500/udp \
       --restart always \
       --name vpn-proxy \
       -e "REMOTE_LISTENER=${remote_listener}" \
       opene/vpn-proxy:latest
