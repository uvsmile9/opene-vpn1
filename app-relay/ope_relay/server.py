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
import json
import logging
import ssl

from ope_relay.exceptions import AuthenticationError
from ope_relay.functions import convert_dict2str, convert_md5
from ope_relay.service import RelayService, thread_local, TCPConn, SSLCert

logger = logging.getLogger(__name__)


class ServerTCPConn(TCPConn):
    def __init__(self, server_service, ip, port):
        super(ServerTCPConn, self).__init__()
        self._server_service = server_service
        self._ip = ip
        self._port = port

    def connection_made(self, transport):
        super(self.__class__, self).connection_made(transport)

        socket = transport.get_extra_info('socket')
        self._s_ip, self._s_port = socket.getpeername()
        self._r_ip, self._r_port = self._ip, self._port

        self._server_service.put_conn(self)
        logger.info('{} - accepted listen connection {}'.format(self._server_service, self))

        # 发送client 端连接localServer的tcp accept reqs
        self._server_service.put_tcp_accept(self._r_ip, self._r_port, self._s_ip, self._s_port)

        asyncio.get_running_loop().create_task(self._start_tcp_conn())

    def connection_lost(self, exc):
        logger.info('{} - lost listen connection {}'.format(self._server_service, self))
        self.close()
        r_ip, r_port, s_ip, s_port = self.get_info()
        self._server_service.put_tcp_close(r_ip, r_port, s_ip, s_port)

    def data_received(self, data):
        r_ip, r_port, s_ip, s_port = self.get_info()
        self._server_service.put_tcp_data(r_ip, r_port, s_ip, s_port, data)

    async def _start_tcp_conn(self):
        await self.drain_data()
        self._server_service.pop_conn(self)
        self.close()
        r_ip, r_port, s_ip, s_port = self.get_info()
        self._server_service.put_tcp_close(r_ip, r_port, s_ip, s_port)


class ServerUDPConn:
    def __init__(self, server_service, ip, port):
        self._server_service = server_service
        self._ip = ip
        self._port = port
        self._key = 'u@{}:{}'.format(self._ip, self._port)
        self._transport = None

    @property
    def key(self):
        return self._key

    @staticmethod
    def get_key(packet):
        r_ip, r_port = packet.r_addr
        return 'u@{}:{}'.format(r_ip, r_port)

    def close(self):
        if self._transport:
            self._transport.close()

    def connection_made(self, transport):
        self._transport = transport

    def connection_lost(self, _):
        self._server_service.pop_conn(self)

    def datagram_received(self, data, addr):
        logger.debug(f'datagram received: from={addr} len={len(data)}')
        s_ip, s_port = addr
        self._server_service.put_udp_data(self._ip, self._port, s_ip, s_port, data)

    def put_data(self, data, addr):
        if data:
            self._transport.sendto(data, addr)


class ServerService(RelayService):
    """
    Server 端服务
    """

    def __init__(self, allowed_contexts, host_file=None):
        """
        _sub_servers: 用于记录该socket连接创建了个子server，用于断开时释放
        _socket_mapping: 用于记录来源ip:port与socket连接的对应关系
        """
        super(ServerService, self).__init__()
        self._allowed_contexts = allowed_contexts
        self._host_file = host_file
        self._context = None
        self._conns = dict()

    def _is_authenticated(self):
        return self._context is not None

    def _handle_authenticate(self, packet):
        key = packet.str_data
        self._context = self._allowed_contexts.get(key)
        if not self._context:
            raise AuthenticationError(self._socket)
        logger.info('{} - authenticated new context "{}"'.format(self, self._context['name']))

    def _handle_tcp_close(self, packet):
        tcp_conn = self._conns.get(TCPConn.get_key(packet))
        if tcp_conn:
            tcp_conn.close()

    def _handle_udp_listen(self, packet):
        r_ip, r_port = packet.r_addr
        # 判断之前是否有相同flag的监听请求过来，如果一致且不是同一个链接，关闭之前的链接
        flag = packet.str_data
        logger.info(f'Handle UDP listen: ip={r_ip} port={r_port} flag={flag}')

        _exist_flag_socket, udp_server = getattr(thread_local, flag, (None, None))
        if _exist_flag_socket and _exist_flag_socket != self._socket:
            try:
                _exist_flag_socket.close()
                udp_server.close()
            except OSError:
                pass
        allowed = False
        for udp_port_range in self._context['udp_ports']:
            if set(udp_port_range).intersection([r_port]):
                allowed = True
        if not allowed:
            raise AuthenticationError(
                self._socket, 'udp listen port {} not allowed'.format(r_port))

        asyncio.get_running_loop().create_task(self._thread_udp_server(r_ip, r_port, flag))

    async def _thread_udp_server(self, ip, port, flag):
        loop = asyncio.get_running_loop()

        conn = ServerUDPConn(self, ip, port)

        def listen_service():
            return conn

        # 尝试打开绑定ip与端口的服务，当被占用时释放对应的Client请求的socket连接
        try:
            server, _ = await loop.create_datagram_endpoint(listen_service, local_addr=(ip, port))
        except OSError:
            logger.exception("udp {}:{} already in use...".format(ip, port))
            self._socket.close()
            return
        logger.debug(f'Setup UDP listen: conn={conn.key} server={server}')
        self._listeners.append(server)
        self.put_conn(conn)
        setattr(thread_local, flag, (self._socket, server))

    def _handle_udp_data(self, packet):
        udp_conn_key = ServerUDPConn.get_key(packet)
        udp_conn = self._conns.get(udp_conn_key)
        if udp_conn:
            logger.debug(f'handle UDP data: conn={udp_conn_key} len={len(packet.data)} addr={packet.s_addr}')
            udp_conn.put_data(packet.data, packet.s_addr)
        else:
            r_ip, r_port = packet.r_addr
            logger.warning(f'received data for unknown UDP endpoint: {r_ip}:{r_port}')

    def _handle_tcp_listen(self, packet):
        r_ip, r_port = packet.r_addr
        # 判断之前是否有相同flag的监听请求过来，如果一致且不是同一个链接，关闭之前的链接
        flag = packet.str_data
        logger.info(f'Handle TCP listen: ip={r_ip} port={r_port} flag={flag}')

        _exist_flag_socket, tcp_server = getattr(thread_local, flag, (None, None))
        if _exist_flag_socket and _exist_flag_socket != self._socket:
            try:
                _exist_flag_socket.close()
                tcp_server.close()
            except OSError:
                pass
        allowed = False
        for tcp_port_range in self._context['tcp_ports']:
            if set(tcp_port_range).intersection([r_port]):
                allowed = True
        if not allowed:
            raise AuthenticationError(
                self._socket, 'tcp listen port {} not allowed'.format(r_port))

        asyncio.get_running_loop().create_task(self._thread_tcp_server(r_ip, r_port, flag))

    async def _thread_tcp_server(self, ip, port, flag):
        loop = asyncio.get_running_loop()

        def listen_service():
            return ServerTCPConn(self, ip, port)

        # 尝试打开绑定ip与端口的服务，当被占用时释放对应的Client请求的socket连接
        try:
            server = await loop.create_server(listen_service, ip, port)
        except OSError:
            logger.info("tcp {}:{} already in use...".format(ip, port))
            self._socket.close()
            return
        logger.debug(f'Setup TCP listen: ip={ip} port={port} server={server}')
        self._listeners.append(server)
        setattr(thread_local, flag, (self._socket, server))
        await server.wait_closed()

    def _handle_tcp_data(self, packet):
        tcp_conn_key = TCPConn.get_key(packet)
        tcp_conn = self._conns.get(TCPConn.get_key(packet))
        if tcp_conn:
            logger.debug(f'handle TCP data: conn={tcp_conn_key} len={len(packet.data)} addr={packet.s_addr}')
            tcp_conn.put_data(packet.data)
        else:
            r_ip, r_port = packet.r_addr
            s_ip, s_port = packet.s_addr
            logger.warning(f'received data for unknown TCP endpoint: {r_ip}:{r_port} - {s_ip}:{s_port}')
            self._packer.put_tcp_close(r_ip, r_port, s_ip, s_port)

    def _handle_host_data(self, packet):
        if not self._host_file:
            return

        # read host file
        global GLOBAL_INFO
        _data = GLOBAL_INFO["md5"]
        if _data.encode() == packet.data:
            return
        self.put_hosts_data(json.dumps(GLOBAL_INFO["hosts"]).encode())

    def put_conn(self, conn):
        self._conns[conn.key] = conn

    def pop_conn(self, conn):
        try:
            del self._conns[conn.key]
        except KeyError:
            pass


class RelayServer:
    def __init__(self, ssl_cert: SSLCert, host, port, client_contexts, host_file=None):
        self._host = host
        self._port = port
        self._client_contexts = client_contexts

        self._host_file = host_file
        self._register_host()

        if ssl_cert.key:
            self._create_server = True
            self._ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            self._ssl_context.load_cert_chain(ssl_cert.cert, ssl_cert.key)
        else:
            self._create_server = False
            self._ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
            self._ssl_context.load_verify_locations(ssl_cert.cert)
        self._ssl_context.check_hostname = False

    def _register_host(self):
        global GLOBAL_INFO
        if not self._host_file:
            logger.info("No host file set...")
            return
        hosts = {}
        with open(self._host_file, "r") as f:
            lines = f.readlines()
            for line in lines:
                line_list = line.strip().replace("\t", "").split(" ")
                if len(line) >= 2:
                    ip, host = line_list[0], line_list[-1]
                    hosts[host] = ip
                else:
                    logger.info(f"unexpected host&ip in host file: {line}")
                    continue
        GLOBAL_INFO["hosts"] = hosts
        hosts_str = convert_dict2str(hosts)
        GLOBAL_INFO["md5"] = convert_md5(hosts_str)

    async def _start(self):
        def service():
            return ServerService(self._client_contexts, self._host_file)

        loop = asyncio.get_running_loop()
        if self._create_server:
            server = await loop.create_server(service, self._host, self._port, ssl=self._ssl_context)
            await server.wait_closed()
            server.close()
        else:
            transport, _ = await loop.create_connection(service, self._host, self._port, ssl=self._ssl_context)
            while not transport.is_closing():
                await asyncio.sleep(1)
            transport.close()

    def run(self):
        asyncio.run(self._start())
