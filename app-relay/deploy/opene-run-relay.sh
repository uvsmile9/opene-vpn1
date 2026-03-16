#!/bin/bash -xe
dir=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )
#remote_listener=112.74.96.106
remote_listener=47.113.96.198

# Build/pull latest docker images
cd ${dir}/..
docker build --rm=true -f ${dir}/Dockerfile_vpn-relay -t opene/vpn-relay:latest .

# Stop any existing services
docker rm -f vpn-relay 2> /dev/null || true

# Start new service
docker run \
       -dit \
       -v ${dir}/../vpn.crt:/vpn.crt \
       -v ${dir}/../vpn.key:/vpn.key \
       --network host \
       --restart always \
       --name vpn-relay \
       -e "REMOTE_LISTENER=${remote_listener}" \
       opene/vpn-relay:latest
