#!/bin/bash -xe

if [ -z ${REMOTE_LISTENER} ]; then
    python relay_server.py --log-level INFO \
           --ssl-cert /vpn.crt \
           --ssl-key /vpn.key \
           -c vpn-server:TheGreatFireWall:u500-4501,t444-445
else
    python relay_server.py --log-level INFO \
           --ssl-cert /vpn.crt \
           -s ${REMOTE_LISTENER} \
           -c vpn-server:TheGreatFireWall:u500-4501,t444-445
fi    
