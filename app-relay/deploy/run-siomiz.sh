#!/bin/bash -xe

docker rm -f vpn-softether 2> /dev/null || true
docker run \
       -d --cap-add NET_ADMIN \
       -p 444:443/tcp \
       --name vpn-softether \
       --restart=always \
       -v /app-relay/softether-vpn-data/vpn_server.config:/usr/vpnserver/vpn_server.config \
       siomiz/softethervpn:latest
