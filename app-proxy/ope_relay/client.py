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
import asyncio
import hashlib
import json
import logging
import ssl

from ope_relay.functions import convert_dict2str, convert_md5
from ope_relay.packer import GLOBAL_INFO
from ope_relay.service import RelayService, TCPConn, SSLCert

logger = logging.getLogger(__name__)


class ClientTCPConn(TCPConn):
    def __init__(self, relay_client, local_ip, local_port, packet):
        super(ClientTCPConn, self).__init__()
        self.set_info(packet)
        self._relay_client = relay_client
        self._local_ip = local_ip
        self._local_port = local_port

    @property
    def local_ip(self):
        return self._local_ip

    @property
    def local_port(self):
        return self._local_port

    def data_received(self, data):
        self._relay_client.put_tcp_data(self._r_ip, self._r_port, self._s_ip, self._s_port, data)


class ClientUDPConn:
    def __init__(self, relay_client, local_ip, local_port, packet):
        self._relay_client = relay_client
        self._local_ip = local_ip
        self._local_port = int(local_port)
        self._initial_data = packet.data
        self._key = self.get_key(packet)
        self._r_ip, self._r_port = packet.r_addr
        self._s_ip, self._s_port = packet.s_addr
        self._transport = None
        self.is_active = True

    @staticmethod
    def get_key(packet):
        r_ip, r_port = packet.r_addr
        s_ip, s_port = packet.s_addr
        return 'u@{}:{}-{}:{}'.format(r_ip, r_port, s_ip, s_port)

    @property
    def key(self):
        return self._key

    @property
    def local_ip(self):
        return self._local_ip

    @property
    def local_port(self):
        return self._local_port

    def close(self):
        if self._transport:
            self._transport.close()

    def connection_made(self, transport):
        self._transport = transport
        self.put_data(self._initial_data)
        self._initial_data = None

    def datagram_received(self, data, addr):
        logger.debug(f'datagram received: from={addr} len={len(data)}')
        self._relay_client.put_udp_data(self._r_ip, self._r_port, self._s_ip, self._s_port, data)
        self.is_active = True

    @staticmethod
    def error_received(exc):
        # Ignore ConnectionRefusedError from UDP sockets (ICMP Port Unreachable)
        if isinstance(exc, ConnectionRefusedError):
            logger.debug("Ignoring ConnectionRefusedError: %r", exc)
            return
        logger.exception("error received: %r", exc)

    def connection_lost(self, exc):
        logger.debug('lost connection: %r', exc)
        self._transport.close()

    def put_data(self, data):
        if data and self._transport:
            self._transport.sendto(data)
            self.is_active = True


class ClientConn(RelayService):
    def __init__(self, key, tcp_relays, udp_relays, client_conns):
        """
        _local_mapping Client端socket与源ip对应关系
        """
        super(ClientConn, self).__init__()
        self._key = key
        self._tcp_relays = self.__parse_relays('tcp', tcp_relays)
        self._udp_relays = self.__parse_relays('udp', udp_relays)
        self._conns = dict()
        client_conns.append(self)

    @staticmethod
    def __parse_relays(relay_type, relay_set):
        relays = {}
        for relay in relay_set:
            local_ip, local_port, remote_ip, remote_port = relay
            relay_key = '{}:{}'.format(remote_ip, remote_port)
            if relay_key in relays:
                raise ValueError('Duplicate {} Relay: {}'.format(relay_type, relay_key))
            relays[relay_key] = (local_ip, local_port)
        return relays

    def _is_authenticated(self):
        return True

    def put_keep_alive(self):
        self._packer.put_keep_alive()

    def get_client_flag(self):
        # 根据key以及tcp_ports,udp_ports的md5值来生成连接flag，
        # 用于服务端判断是否时来自同一个链接，当链接重复时，释放之前的链接
        tcp_str = ','.join(sorted(self._tcp_relays.keys()))
        udp_str = ','.join(sorted(self._udp_relays.keys()))
        flag_str = "key={}&tcps={}&udps={}".format(self._key, tcp_str, udp_str)
        return hashlib.md5(flag_str.encode("utf-8")).hexdigest()

    def connection_made(self, transport):
        super(ClientConn, self).connection_made(transport)

        # send client flag first, To close ahead client connection server
        self._packer.put_authenticate(self._key)
        flag = self.get_client_flag()

        for tcp_relay in self._tcp_relays.keys():
            remote_ip, remote_port = tcp_relay.split(':')
            logger.info(f'Requesting TCP listen: ip={remote_ip} port={remote_port} flag={flag}')
            self._packer.put_tcp_listen(remote_ip, remote_port, flag)

        for udp_relay in self._udp_relays.keys():
            remote_ip, remote_port = udp_relay.split(':')
            logger.info(f'Requesting UDP listen: ip={remote_ip} port={remote_port} flag={flag}')
            self._packer.put_udp_listen(remote_ip, remote_port, flag)

    def connection_lost(self, exc):
        self._socket.close()
        logger.info('lost relayer client connection: %r', exc)

    def _handle_udp_data(self, packet):
        udp_conn_key = ClientUDPConn.get_key(packet)
        udp_conn = self._conns.get(udp_conn_key)
        if udp_conn:
            logger.debug(f"received more UDP data from={udp_conn_key} len={len(packet.data)}")
            udp_conn.put_data(packet.data)
        else:
            r_ip, r_port = packet.r_addr
            conn_key = "{}:{}".format(r_ip, r_port)
            logger.debug(f"received new UDP data from={conn_key} len={len(packet.data)}")
            assert conn_key in self._udp_relays
            local_ip, local_port = self._udp_relays[conn_key]
            udp_conn = ClientUDPConn(self, local_ip, local_port, packet)
            self._conns[udp_conn.key] = udp_conn
            asyncio.get_running_loop().create_task(self._start_udp_conn(udp_conn))

    def _handle_tcp_accept(self, packet):
        r_ip, r_port = packet.r_addr
        conn_key = "{}:{}".format(r_ip, r_port)
        logger.debug("received tcp_accept msg: %r", conn_key)
        assert conn_key in self._tcp_relays
        local_ip, local_port = self._tcp_relays[conn_key]
        tcp_conn = ClientTCPConn(self, local_ip, local_port, packet)
        self._conns[tcp_conn.key] = tcp_conn
        asyncio.get_running_loop().create_task(self._start_tcp_conn(tcp_conn))

    def _handle_tcp_close(self, packet):
        logger.debug("received tcp_close msg...")
        tcp_conn = self._conns.get(TCPConn.get_key(packet))
        if tcp_conn:
            tcp_conn.close()

    def _handle_tcp_data(self, packet):
        tcp_conn = self._conns.get(TCPConn.get_key(packet))
        if tcp_conn:
            tcp_conn.put_data(packet.data)
        else:
            r_ip, r_port = packet.r_addr
            s_ip, s_port = packet.s_addr
            self.put_tcp_close(r_ip, r_port, s_ip, s_port)

    def _handle_tcp_hosts(self, packet):
        GLOBAL_INFO["hosts"] = json.loads(
            packet.data.decode()) if packet.data else {}
        hosts_str = convert_dict2str(GLOBAL_INFO["hosts"])
        GLOBAL_INFO["md5"] = convert_md5(hosts_str)

    def pop_conn(self, conn_key):
        try:
            del self._conns[conn_key]
        except KeyError:
            pass

    async def _start_tcp_conn(self, tcp_conn):

        def get_tcp_conn():
            return tcp_conn

        try:
            await asyncio.get_running_loop().create_connection(get_tcp_conn, tcp_conn.local_ip, tcp_conn.local_port)
            await tcp_conn.drain_data()
        except OSError as err:
            logger.error('client connection failed: %r', err)

        self.pop_conn(tcp_conn.key)
        tcp_conn.close()

        r_ip, r_port, s_ip, s_port = tcp_conn.get_info()
        self.put_tcp_close(r_ip, r_port, s_ip, s_port)

    async def _start_udp_conn(self, udp_conn):

        def get_udp_conn():
            return udp_conn

        try:
            local_addr = (udp_conn.local_ip, udp_conn.local_port)
            logger.debug(f'creating datagram endpoint: {local_addr}')
            await asyncio.get_running_loop().create_datagram_endpoint(get_udp_conn, remote_addr=local_addr)

            # close this endpoint if no activity for 5 minutes
            is_active = 5
            while is_active > 0:
                if udp_conn.is_active:
                    udp_conn.is_active = False
                    is_active = 5
                else:
                    is_active -= 1
                await asyncio.sleep(60)

        except OSError as err:
            logger.error('client endpoint failed: %r', err)

        self.pop_conn(udp_conn.key)
        udp_conn.close()


class RelayClient:
    """
    Relay Client, Create a Socket Server to Listen to bind ip&port.
    """

    def __init__(self, ssl_cert: SSLCert, host, port, tcp_relays, udp_relays, key):
        self._ssl_cert = ssl_cert
        self._key = key
        self._host = host
        self._port = port
        self._tcp_relays = tcp_relays
        self._udp_relays = udp_relays

        if ssl_cert.key:
            self._create_server = True
            self._ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            self._ssl_context.load_cert_chain(ssl_cert.cert, ssl_cert.key)
        else:
            self._create_server = False
            self._ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
            self._ssl_context.load_verify_locations(ssl_cert.cert)
        self._ssl_context.check_hostname = False

    async def _start_client(self, proxy_host=None, proxy_port=None):
        keep_alive_counter = 0
        client_conns = []

        def service():
            return ClientConn(self._key, self._tcp_relays, self._udp_relays, client_conns)

        if proxy_host and proxy_port:
            from ope_relay.async_proxy import start_warp_server
            asyncio.get_running_loop().create_task(start_warp_server(proxy_host, proxy_port))

        if self._create_server:
            server = await asyncio.get_running_loop().create_server(service, self._host, self._port, ssl=self._ssl_context)
            while server.is_serving():
                if keep_alive_counter % 60 == 0:
                    for client_conn in client_conns:
                        client_conn.put_keep_alive()
                await asyncio.sleep(1)
                keep_alive_counter += 1
            await server.wait_closed()
            server.close()

        else:
            transport, _ = await asyncio.get_running_loop().create_connection(service, self._host, self._port, ssl=self._ssl_context)
            while not transport.is_closing():
                if keep_alive_counter % 60 == 0:
                    for client_conn in client_conns:
                        client_conn.put_keep_alive()
                await asyncio.sleep(1)
                keep_alive_counter += 1
            transport.close()

    def run(self, proxy_host=None, proxy_port=None):
        asyncio.run(self._start_client(proxy_host, proxy_port))
