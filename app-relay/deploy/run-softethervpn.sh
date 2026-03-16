#!/bin/bash -xe

dir=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )
docker rm -f vpn-softether 2> /dev/null || true
docker run \
       -d --cap-add NET_ADMIN \
       -p 444:443/tcp \
       --name vpn-softether \
       --restart=always \
       -v /app-relay/softetherdata:/var/lib/softether \
       -v /app-relay/softetherlogs:/var/log/softether \
       softethervpn/vpnserver:latest
