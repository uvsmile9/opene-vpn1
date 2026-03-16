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

import ipaddress
import logging
from enum import Enum, unique

from PyCRC.CRC32 import CRC32

from ope_relay.exceptions import PacketCRCError

global GLOBAL_INFO
GLOBAL_INFO = {"hosts": {}, "md5": "d41d8cd98f00b204e9800998ecf8427e"}
logger = logging.getLogger(__name__)


class Packet:
    VERSION = 1
    HEADER_BYTES = 22  # number of bytes in packet header, including CRC
    CRC_BYTES = 4  # CRC size

    @unique
    class Type(Enum):
        AUTHENTICATE = 0
        TCP_LISTEN = 1
        TCP_ACCEPT = 2
        TCP_DATA = 3
        TCP_CLOSE = 4
        TCP_KEEP_ALIVE = 10
        TCP_HOST = 11
        UDP_LISTEN = 20
        UDP_DATA = 23

    def __init__(self, packet_type, r_ip, r_port, s_ip, s_port, data):
        if type(packet_type) is self.Type:
            self._packet_type = packet_type.value
        else:
            self._packet_type = int(packet_type)
        self._r_ip = self.int2ip(r_ip)
        self._r_port = r_port
        self._s_ip = self.int2ip(s_ip)
        self._s_port = s_port
        self._data = data

    def get_type(self):
        return self._packet_type

    @property
    def data(self):
        return self._data

    @property
    def str_data(self):
        return self._data.decode('utf8')

    @property
    def is_type_authenticate(self):
        return self._packet_type == self.Type.AUTHENTICATE.value

    @property
    def is_type_tcp_listen(self):
        return self._packet_type == self.Type.TCP_LISTEN.value

    @property
    def is_type_tcp_accept(self):
        return self._packet_type == self.Type.TCP_ACCEPT.value

    @property
    def is_type_tcp_data(self):
        return self._packet_type == self.Type.TCP_DATA.value

    @property
    def is_type_keep_alive(self):
        return self._packet_type == self.Type.TCP_KEEP_ALIVE.value

    @property
    def is_type_tcp_close(self):
        return self._packet_type == self.Type.TCP_CLOSE.value

    @property
    def is_type_tcp_hosts(self):
        return self._packet_type == self.Type.TCP_HOST.value

    @property
    def is_type_udp_listen(self):
        return self._packet_type == self.Type.UDP_LISTEN.value

    @property
    def is_type_udp_data(self):
        return self._packet_type == self.Type.UDP_DATA.value

    @property
    def r_addr(self):
        return self._r_ip, self._r_port

    @property
    def s_addr(self):
        return self._s_ip, self._s_port

    @staticmethod
    def int2ip(num):
        # translate int ip num to str
        if isinstance(num, str):
            return num
        iplist = []
        for n in range(4):
            num, mod = divmod(num, 256)
            iplist.insert(0, str(mod))
        return '.'.join(iplist)


class Packer:
    def __init__(self, socket):
        self._crc = CRC32()
        self._socket = socket
        self._buffered_data = None

    @staticmethod
    def _bool_to_bytes(bool_value):
        return bool(bool_value).to_bytes(1, 'big')

    @staticmethod
    def _bytes_to_bool(bytes_value):
        return bool.from_bytes(bytes_value[0:1], 'big'), bytes_value[1:]

    @staticmethod
    def _byte_to_bytes(byte_value):
        return int(byte_value).to_bytes(1, 'big')

    @staticmethod
    def _bytes_to_byte(bytes_value):
        return int.from_bytes(bytes_value[0:1], 'big'), bytes_value[1:]

    @staticmethod
    def _short_to_bytes(short_value):
        return int(short_value).to_bytes(2, 'big')

    @staticmethod
    def _bytes_to_short(bytes_value):
        return int.from_bytes(bytes_value[0:2], 'big'), bytes_value[2:]

    @staticmethod
    def _int_to_bytes(int_value):
        return int(int_value).to_bytes(4, 'big')

    @staticmethod
    def _bytes_to_int(bytes_value):
        return int.from_bytes(bytes_value[0:4], 'big'), bytes_value[4:]

    def _pack_header(self, packet_type, r_ip, r_port, s_ip, s_port, data_len):
        header = self._byte_to_bytes(Packet.VERSION)
        header += self._byte_to_bytes(packet_type.value)
        header += self._int_to_bytes(data_len)
        header += self._short_to_bytes(r_port)
        header += self._short_to_bytes(s_port)
        header += self._int_to_bytes(ipaddress.ip_address(r_ip))
        header += self._int_to_bytes(ipaddress.ip_address(s_ip))
        assert len(header) == Packet.HEADER_BYTES - Packet.CRC_BYTES

        header += self._int_to_bytes(self._crc.calculate(header))
        assert len(header) == Packet.HEADER_BYTES

        return header

    def _unpack_header(self, header):
        original_header = header
        expected_crc = self._crc.calculate(header[0:(Packet.HEADER_BYTES - Packet.CRC_BYTES)])
        version, header = self._bytes_to_byte(header)
        packet_type, header = self._bytes_to_byte(header)
        data_len, header = self._bytes_to_int(header)
        r_port, header = self._bytes_to_short(header)
        s_port, header = self._bytes_to_short(header)
        r_ip, header = self._bytes_to_int(header)
        s_ip, header = self._bytes_to_int(header)
        crc, header = self._bytes_to_int(header)

        if crc != expected_crc:
            raise PacketCRCError(original_header[0:Packet.HEADER_BYTES], crc, expected_crc)
        return packet_type, r_ip, r_port, s_ip, s_port, data_len

    def pack_data(self, r_ip, r_port, s_ip, s_port, data, is_tcp=True):
        # packet = Packet()
        padding = b'\0' * (len(data) % 4)
        header_type = Packet.Type.TCP_DATA if is_tcp else Packet.Type.UDP_DATA
        header = self._pack_header(header_type, r_ip, r_port, s_ip, s_port, len(data))
        return header + data + padding

    def put_tcp_data(self, r_ip, r_port, s_ip, s_port, data):
        self._socket.put_data(
            self.pack_data(
                r_ip, r_port, s_ip, s_port, data, is_tcp=True
            )
        )

    def put_hosts_data(self, data):
        padding = b'\0' * (len(data) % 4)
        header_type = Packet.Type.TCP_HOST
        header = self._pack_header(header_type, 0, 0, 0, 0, len(data))
        self._socket.put_data(header + data + padding)

    def put_keep_alive(self):
        data = GLOBAL_INFO["md5"].encode()
        padding = b'\0' * (len(data) % 4)
        header_type = Packet.Type.TCP_KEEP_ALIVE
        header = self._pack_header(header_type, 0, 0, 0, 0, len(data))
        self._socket.put_data(header + data + padding)

    def put_authenticate(self, key):
        data = key.encode('utf8')
        padding = b'\0' * (len(data) % 4)
        self._socket.put_data(
            self._pack_header(
                Packet.Type.AUTHENTICATE, 0, 0, 0, 0, len(data)
            ) + data + padding
        )

    def put_tcp_accept(self, r_ip, r_port, s_ip, s_port):
        data = b''
        padding = b'\0' * (len(data) % 4)
        self._socket.put_data(
            self._pack_header(
                Packet.Type.TCP_ACCEPT, r_ip, r_port, s_ip, s_port, len(data)
            ) + data + padding
        )

    def put_tcp_close(self, r_ip, r_port, s_ip, s_port):
        data = b''
        padding = b'\0' * (len(data) % 4)
        self._socket.put_data(
            self._pack_header(
                Packet.Type.TCP_CLOSE, r_ip, r_port, s_ip, s_port, len(data)
            ) + data + padding
        )

    def put_tcp_listen(self, ip, port, flag):
        data = flag.encode("utf8")
        padding = b'\0' * (len(data) % 4)
        self._socket.put_data(
            self._pack_header(
                Packet.Type.TCP_LISTEN, ip, port, 0, 0, len(data)
            ) + data + padding
        )

    def put_udp_listen(self, ip, port, flag):
        data = flag.encode("utf8")
        padding = b'\0' * (len(data) % 4)
        self._socket.put_data(
            self._pack_header(
                Packet.Type.UDP_LISTEN, ip, port, 0, 0, len(data)
            ) + data + padding
        )

    def put_udp_data(self, r_ip, r_port, s_ip, s_port, data):
        self._socket.put_data(
            self.pack_data(
                r_ip, r_port, s_ip, s_port, data, is_tcp=False
            )
        )

    def get_packet(self, data=b''):
        if self._buffered_data:
            packet_data = self._buffered_data + data
        else:
            packet_data = data

        if len(packet_data) < Packet.HEADER_BYTES:
            # not enough data to process header
            self._buffered_data = packet_data
            return

        packet_type, r_ip, r_port, s_ip, s_port, data_len = self._unpack_header(packet_data)
        packet_len = Packet.HEADER_BYTES + data_len + (data_len % 4)
        if len(packet_data) >= packet_len:
            data_start = Packet.HEADER_BYTES
            data_end = Packet.HEADER_BYTES + data_len
            data = packet_data[data_start:data_end]
            packet_data = packet_data[packet_len:]
            packet = Packet(packet_type, r_ip, r_port, s_ip, s_port, data)
        else:
            packet = None
        self._buffered_data = packet_data
        return packet
