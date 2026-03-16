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

dir=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )
#remote_listener=112.74.96.106
remote_listener=120.76.202.164

# kill any previously failed installs
## sudo killall apt-get || true
## sudo dpkg --configure -a || true

# Step 1: Install some necessary system tools
## sudo DEBIAN_FRONTEND=noninteractive apt-get -yq update
## sudo DEBIAN_FRONTEND=noninteractive apt-get -yq install apt-transport-https ca-certificates curl software-properties-common psmisc

# Step 2: Install the GPG certificate
## curl -fsSL http://mirrors.aliyun.com/docker-ce/linux/debian/gpg | sudo apt-key add -

# Step 3: Write the software source information
## sudo add-apt-repository "deb [arch=amd64] http://mirrors.aliyun.com/docker-ce/linux/debian $(lsb_release -cs) stable"

# Step 4: Update and install Docker-CE
## sudo DEBIAN_FRONTEND=noninteractive apt-get -yq update
## sudo DEBIAN_FRONTEND=noninteractive apt-get -yq install docker-ce

# Optionally upgrade system packages
## sudo DEBIAN_FRONTEND=noninteractive apt-get -yq upgrade
## sudo DEBIAN_FRONTEND=noninteractive apt-get -yq autoremove

# Build/pull latest docker images
cd ${dir}/..
## docker build --rm=true -f ${dir}/Dockerfile_vpn-relay -t vpn-relay:latest .
docker pull hwdsl2/ipsec-vpn-server
docker pull siomiz/softethervpn

# Stop any existing services
docker rm -f vpn-server 2> /dev/null || true
docker rm -f vpn-softether 2> /dev/null || true
docker rm -f vpn-relay 2> /dev/null || true

# Start new service
docker run \
       --name vpn-server \
       --env-file ${dir}/../vpn-server.env \
       --restart=always \
       -p 500:500/udp \
       -p 4500:4500/udp \
       -d --privileged \
       hwdsl2/ipsec-vpn-server:latest
docker run \
       -d --cap-add NET_ADMIN \
       -p 444:443/tcp \
       --name vpn-softether \
       --restart=always \
       -e "PSK=$(grep VPN_IPSEC_PSK ${dir}/../vpn-server.env |awk -F= '{print $2}')" \
       -e "USERS=$(grep VPN_ACCOUNTS ${dir}/../vpn-server.env |awk -F= '{print $2}')" \
       -e "SPW=Seller" \
       -e "HPW=Seller" \
       siomiz/softethervpn
docker run \
       -dit \
       -v ${dir}/../vpn.crt:/vpn.crt \
       -v ${dir}/../vpn.key:/vpn.key \
       --network host \
       --restart always \
       --name vpn-relay \
       -e "REMOTE_LISTENER=${remote_listener}" \
       opene/vpn-relay:latest
