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
import logging
import threading
from dataclasses import dataclass

from ope_relay.exceptions import AuthenticationError, UnsupportedPacketError, \
    InvalidPacketError, RelayError
from ope_relay.packer import Packer

thread_local = threading.local()
logger = logging.getLogger(__name__)


@dataclass
class SSLCert:
    cert: str
    key: str = None


class RelaySocket:
    def __init__(self, transport):
        self._transport = transport
        self.orginal_socket = transport.get_extra_info('socket')
        self.src_ip, self.src_port = self.orginal_socket.getpeername()
        self._dst_ip, self._dst_port = self.orginal_socket.getsockname()
        self._str = '{}:{}<>{}:{}'.format(self.src_ip, self.src_port, self._dst_ip, self._dst_port)
        self._queue = asyncio.Queue()
        asyncio.get_running_loop().create_task(self._run())

    def __str__(self):
        return self._str

    def close(self):
        if self._transport:
            self._transport.close()
        self._queue.put_nowait(b'')

    def put_data(self, data):
        if data:
            self._queue.put_nowait(data)

    async def _run(self):
        while not self._transport.is_closing():
            try:
                self._transport.write(await asyncio.wait_for(self._queue.get(), 1))
            except asyncio.TimeoutError:
                pass


class RelayService(asyncio.Protocol):
    def __init__(self):
        super(RelayService, self).__init__()
        self._socket = None
        self._packer = None
        self._listeners = []

    def __str__(self):
        return str(self._socket)

    def _is_authenticated(self):
        raise NotImplementedError

    def _handle_authenticate(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_tcp_listen(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_tcp_accept(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_tcp_close(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_tcp_data(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_host_data(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_tcp_hosts(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_udp_listen(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _handle_udp_data(self, packet):
        raise UnsupportedPacketError(self._socket, packet)

    def _process_packet(self, packet):
        if not self._is_authenticated():
            if not packet.is_type_authenticate:
                raise AuthenticationError(self._socket, 'not authenticated')
            else:
                self._handle_authenticate(packet)
        elif packet.is_type_tcp_listen:
            self._handle_tcp_listen(packet)
        elif packet.is_type_tcp_accept:
            self._handle_tcp_accept(packet)
        elif packet.is_type_tcp_close:
            return self._handle_tcp_close(packet)
        elif packet.is_type_tcp_data:
            return self._handle_tcp_data(packet)
        elif packet.is_type_keep_alive:
            logger.debug("keep alive message...")
            if not packet.data:
                # 兼容老版本，不会一直发送hosts信息
                return
            return self._handle_host_data(packet)
        elif packet.is_type_tcp_hosts:
            return self._handle_tcp_hosts(packet)
        elif packet.is_type_udp_listen:
            self._handle_udp_listen(packet)
        elif packet.is_type_udp_data:
            return self._handle_udp_data(packet)
        else:
            raise InvalidPacketError(self._socket, packet)

    def put_data(self, data):
        self._socket.put_data(data)

    def connection_made(self, transport):
        self._socket = RelaySocket(transport)
        self._packer = Packer(self._socket)
        logger.info('{} - made relay connection'.format(self._socket))

    def connection_lost(self, exc):
        for listener in self._listeners:
            listener.close()
        self._socket.close()
        logger.info('{} - lost relay connection'.format(self._socket))

    def put_tcp_accept(self, r_ip, r_port, s_ip, s_port):
        # 发送消息到client端启动相应到local Server的连接
        self._packer.put_tcp_accept(r_ip, r_port, s_ip, s_port)

    def put_tcp_accept_close(self, r_ip, r_port, s_ip, s_port):
        self._packer.put_tcp_close(r_ip, r_port, s_ip, s_port)

    def put_tcp_data(self, r_ip, r_port, s_ip, s_port, data):
        self._packer.put_tcp_data(r_ip, r_port, s_ip, s_port, data)

    def put_tcp_close(self, r_ip, r_port, s_ip, s_port):
        self._packer.put_tcp_close(r_ip, r_port, s_ip, s_port)

    def put_hosts_data(self, data):
        self._packer.put_hosts_data(data)

    def put_udp_data(self, r_ip, r_port, s_ip, s_port, data):
        self._packer.put_udp_data(r_ip, r_port, s_ip, s_port, data)

    def data_received(self, data):
        if not data:
            self.connection_lost(None)
        else:
            try:
                packet = self._packer.get_packet(data)
                while packet:
                    self._process_packet(packet)
                    packet = self._packer.get_packet()
            except RelayError as err:
                self._socket.close()
                logger.exception(err)


class TCPConn(asyncio.Protocol):
    def __init__(self):
        self._key = None
        self._r_ip = None
        self._r_port = None
        self._s_ip = None
        self._s_port = None
        self._queue = asyncio.Queue()
        self._transport = None

    def __str__(self):
        return self.key

    @property
    def key(self):
        if not self._key:
            self._key = 't@{}:{}-{}:{}'.format(self._r_ip, self._r_port, self._s_ip, self._s_port)
        return self._key

    @staticmethod
    def get_key(packet):
        r_ip, r_port = packet.r_addr
        s_ip, s_port = packet.s_addr
        return 't@{}:{}-{}:{}'.format(r_ip, r_port, s_ip, s_port)

    def set_info(self, packet):
        self._key = self.get_key(packet)
        self._r_ip, self._r_port = packet.r_addr
        self._s_ip, self._s_port = packet.s_addr

    def get_info(self):
        return self._r_ip, self._r_port, self._s_ip, self._s_port

    def close(self):
        if self._transport:
            self._transport.close()
        self._queue.put_nowait(b'')

    def put_data(self, data):
        if data:
            self._queue.put_nowait(data)

    async def drain_data(self):
        while not self._transport.is_closing():
            try:
                self._transport.write(await asyncio.wait_for(self._queue.get(), 1))
            except asyncio.TimeoutError:
                pass

    def connection_made(self, transport):
        self._transport = transport

    def connection_lost(self, exc):
        logger.debug('lost connection: %r', exc)
        self._transport.close()
