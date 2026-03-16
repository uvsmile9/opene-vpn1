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
import random
import re
import sys
from argparse import ArgumentParser
from socket import TCP_NODELAY
from traceback import print_exc

from ope_relay.packer import GLOBAL_INFO

if sys.version_info < (3, 8):
    print('Error: You need python 3.8.0 or above.')
    exit(1)

VERSION = "v0.3.0"

REGEX_HOST = re.compile(r'(.+?):([0-9]{1,5})')
REGEX_CONTENT_LENGTH = re.compile(r'\r\nContent-Length: ([0-9]+)\r\n', re.IGNORECASE)
REGEX_CONNECTION = re.compile(r'\r\nConnection: (.+)\r\n', re.IGNORECASE)

clients = {}

logging.basicConfig(level=logging.INFO, format='[%(asctime)s] {%(levelname)s} %(message)s')
logging.getLogger('asyncio').setLevel(logging.CRITICAL)
logger = logging.getLogger('warp')
verbose = 0


def accept_client(client_reader, client_writer):
    ident = hex(id(client_reader))[-6:]
    task = asyncio.create_task(process_warp(client_reader, client_writer))
    clients[task] = (client_reader, client_writer)

    def client_done(client_task):
        del clients[client_task]
        client_writer.close()

    logger.debug('[%s] Connection started' % ident)
    task.add_done_callback(client_done)


async def process_warp(client_reader, client_writer):
    ident = str(hex(id(client_reader)))[-6:]
    header = ''
    payload = b''
    try:
        recv_max_retry = 3
        recv_retry = 0
        while True:
            line = await client_reader.readline()
            if not line:
                if len(header) == 0 and recv_retry < recv_max_retry:
                    # handle the case when the client make connection but sending data is delayed for some reasons
                    recv_retry += 1
                    await asyncio.sleep(0.2)
                    continue
                else:
                    break
            if line == b'\r\n':
                break
            if line != b'':
                header += line.decode()

        m = REGEX_CONTENT_LENGTH.search(header)
        if m:
            cl = int(m.group(1))
            while len(payload) < cl:
                payload += await client_reader.read(1024)
    except Exception as err:
        logger.exception(str(err))
        print_exc()

    if len(header) == 0:
        logger.debug('[%s] !!! Task reject (empty request)' % ident)
        return

    req = header.split('\r\n')[:-1]
    if len(req) < 4:
        logger.debug('[%s] !!! Task reject (invalid request)' % ident)
        return
    head = req[0].split(' ')
    if head[0] == 'CONNECT':  # https proxy
        try:
            m = REGEX_HOST.search(head[1])
            host = m.group(1)
            port = int(m.group(2))
            host = GLOBAL_INFO["hosts"].get(host.lower(), host)
            req_reader, req_writer = await asyncio.open_connection(host, port, ssl=False)
            client_writer.write(b'HTTP/1.1 200 Connection established\r\n\r\n')

            async def relay_stream(reader, writer):
                try:
                    while True:
                        data = await reader.read(1024)
                        if len(data) == 0:
                            break
                        writer.write(data)
                except Exception as exc:
                    logger.exception(str(exc))
                    print_exc()

            tasks = [
                asyncio.create_task(relay_stream(client_reader, req_writer)),
                asyncio.create_task(relay_stream(req_reader, client_writer)),
            ]
            await asyncio.wait(tasks)
        except Exception as err:
            logger.exception(str(err))
            print_exc()
        finally:
            return
    phost = False
    sreq = []
    sreq_header_end_index = 0
    for line in req[1:]:
        header_name_and_value = line.split(': ', 1)
        if len(header_name_and_value) == 2:
            header_name, header_value = header_name_and_value
        else:
            header_name, header_value = header_name_and_value[0], None

        if header_name.lower() == "host":
            phost = header_value
        elif header_name.lower() == "connection":
            if header_value.lower() in ('keep-alive', 'persist'):
                # current version of this program does not support the HTTP keep-alive feature
                sreq.append("Connection: close")
            else:
                sreq.append(line)
        elif header_name.lower() != 'proxy-connection':
            sreq.append(line)
            if len(line) == 0 and sreq_header_end_index == 0:
                sreq_header_end_index = len(sreq) - 1
    if sreq_header_end_index == 0:
        sreq_header_end_index = len(sreq)

    m = REGEX_CONNECTION.search(header)
    if not m:
        sreq.insert(sreq_header_end_index, "Connection: close")

    if not phost:
        phost = '127.0.0.1'
    path = head[1][len(phost) + 7:]

    logger.info('%sWARPING <%s %s>' % ('[%s] ' % ident if verbose >= 1 else '', head[0], head[1]))

    new_head = ' '.join([head[0], path, head[2]])

    m = REGEX_HOST.search(phost)
    if m:
        host = m.group(1)
        port = int(m.group(2))
    else:
        host = phost
        port = 80

    try:
        req_reader, req_writer = await asyncio.open_connection(host, port, flags=TCP_NODELAY)
        req_writer.write(('%s\r\n' % new_head).encode())
        await req_writer.drain()
        await asyncio.sleep(0.2)

        def generate_dummy_headers():
            def generate_rnd_strs(strings, length):
                return ''.join(random.choice(strings) for _ in range(length))

            import string
            return ['X-%s: %s\r\n' % (generate_rnd_strs(string.ascii_uppercase, 16),
                                      generate_rnd_strs(string.ascii_letters + string.digits, 128)) for _ in range(32)]

        req_writer.writelines(list(map(lambda x: x.encode(), generate_dummy_headers())))
        await req_writer.drain()

        req_writer.write(b'Host: ')
        await req_writer.drain()

        def feed_phost(_phost):
            i = 1
            while _phost:
                yield random.randrange(2, 4), _phost[:i]
                _phost = _phost[i:]
                i = random.randrange(2, 5)

        for delay, c in feed_phost(phost):
            await asyncio.sleep(delay / 10.0)
            req_writer.write(c.encode())
            await req_writer.drain()
        req_writer.write(b'\r\n')
        req_writer.writelines(list(map(lambda x: (x + '\r\n').encode(), sreq)))
        req_writer.write(b'\r\n')
        if payload != b'':
            req_writer.write(payload)
            req_writer.write(b'\r\n')
        await req_writer.drain()

        try:
            while True:
                buf = await req_reader.read(1024)
                if len(buf) == 0:
                    break
                client_writer.write(buf)
        except Exception as err:
            logger.exception(str(err))
            print_exc()

    except Exception as err:
        logger.exception(str(err))
        print_exc()

    client_writer.close()


async def start_warp_server(host, port):
    try:
        server = await asyncio.start_server(accept_client, host=host, port=port)
    except OSError as ex:
        logger.critical('!!! Failed to bind server at [%s:%d]: %s' % (host, port, ex.args[1]))
        raise
    else:
        logger.info('Server bound at [%s:%d].' % (host, port))
        return server


def main():
    """CLI frontend function.  It takes command line options e.g. host,
    port and provides `--help` message.
    """
    parser = ArgumentParser(description='Simple HTTP transparent proxy')
    parser.add_argument('-H', '--host', default='127.0.0.1',
                        help='Host to listen [default: %(default)s]')
    parser.add_argument('-p', '--port', type=int, default=8800,
                        help='Port to listen [default: %(default)d]')
    parser.add_argument('-v', '--verbose', action='count', default=0,
                        help='Print verbose')
    args = parser.parse_args()
    if not (1 <= args.port <= 65535):
        parser.error('port must be 1-65535')
    if args.verbose >= 3:
        parser.error('verbose level must be 1-2')
    if args.verbose >= 1:
        logger.setLevel(logging.DEBUG)
    if args.verbose >= 2:
        logging.getLogger('warp').setLevel(logging.DEBUG)
        logging.getLogger('asyncio').setLevel(logging.DEBUG)
    global verbose
    verbose = args.verbose
    try:
        asyncio.run(start_warp_server(args.host, args.port))
    except OSError:
        pass
    except KeyboardInterrupt:
        print('bye')


if __name__ == '__main__':
    exit(main())
