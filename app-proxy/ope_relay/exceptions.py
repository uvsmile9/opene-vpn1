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


class RelayError(Exception):
    def __init__(self, socket, msg):
        super(RelayError, self).__init__('{} - {}'.format(str(socket), msg))


class PacketTypeError(RelayError):
    def __init__(self, socket, packet, expected_type=None):
        super(PacketTypeError, self).__init__(socket, 'packet type error - expected={} actual={}'.format(
            expected_type, packet.get_type()
        ))


class InvalidPacketError(RelayError):
    def __init__(self, socket, packet):
        super(InvalidPacketError, self).__init__(socket, 'invalid packet - {}'.format(
            packet.header[:16]
        ))


class AuthenticationError(RelayError):
    def __init__(self, socket, msg='authentication error'):
        super(AuthenticationError, self).__init__(socket, msg)


class UnsupportedPacketError(RelayError):
    def __init__(self, socket, packet):
        super(UnsupportedPacketError, self).__init__(socket, 'unsupported packet type - {}'.format(
            packet.get_type()
        ))


class PacketCRCError(RelayError):
    def __init__(self, socket, crc, expected_crc):
        super(PacketCRCError, self).__init__(socket, 'crc error - expected={} actual={}'.format(
            expected_crc, crc
        ))


class InvalidSocketError(RelayError):
    def __init__(self, socket, socket_id):
        super(InvalidSocketError, self).__init__(socket, 'invalid socket id - {}'.format(
            socket_id
        ))
