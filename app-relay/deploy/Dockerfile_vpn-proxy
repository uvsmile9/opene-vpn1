FROM python:3.13-slim

ADD ./requirements.txt /app/requirements.txt
WORKDIR /app
RUN /usr/local/bin/pip3 --no-cache-dir install -r requirements.txt

ADD relay_server.py /app/relay_server.py
ADD deploy/entrypoint_vpn-proxy.sh /app/entrypoint.sh
ADD ope_relay /app/ope_relay

CMD /app/entrypoint.sh
