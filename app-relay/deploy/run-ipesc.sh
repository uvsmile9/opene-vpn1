#!/bin/bash -xe

dir=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )

cd ${dir}/..


# Stop any existing services
docker rm -f vpn-server 2> /dev/null || true


# Start new service
docker run \
       --name vpn-server \
       --env-file ${dir}/../vpn-server.env \
       --restart=always \
       -p 500:500/udp \
       -p 4500:4500/udp \
       -d --privileged \
       hwdsl2/ipsec-vpn-server:latest
