#!/bin/bash -xe

if [ -z ${REMOTE_LISTENER} ]; then
    python relay_client.py --log-level INFO \
           -k TheGreatFireWall \
           --ssl-cert /vpn.crt \
           --ssl-key /vpn.key \
           -u 127.0.0.1:500:0.0.0.0:500,127.0.0.1:4500:0.0.0.0:4500 \
           -t 127.0.0.1:444:0.0.0.0:444
else
    python relay_client.py --log-level INFO \
           -k TheGreatFireWall \
           --ssl-cert /vpn.crt \
           -s ${REMOTE_LISTENER} \
           -u 127.0.0.1:500:0.0.0.0:500,127.0.0.1:4500:0.0.0.0:4500 \
           -t 127.0.0.1:444:0.0.0.0:444
fi
