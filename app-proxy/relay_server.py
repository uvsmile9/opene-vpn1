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
import argparse
import logging
import os

from ope_relay.server import RelayServer
from ope_relay.service import SSLCert

VERSION = (1, 0)
__version__ = '.'.join(map(str, VERSION[0:2]))
__description__ = 'UDP/TCP Port Relay Remote Server'
__author__ = 'Opene Technologies, Inc.'
__author_email__ = 'admin@opene.com'
__homepage__ = 'https://opene.com'
__license__ = 'All Rights Reserved'

logger = logging.getLogger(__name__)


def error_exit(msg, code=-1):
    logger.error(msg)
    exit(code)


def run_server(args, allowed_clients):
    logging_args = {
        'level': getattr(logging, args.log_level),
        'format': '%(asctime)s - %(levelname)s - pid:%(process)d - %(message)s',
    }
    if args.log_file:
        logging_args['filename'] = args.log_file
    logging.basicConfig(**logging_args)

    try:
        RelayServer(
            SSLCert(args.ssl_cert, args.ssl_key),
            args.server,
            args.port,
            allowed_clients,
            args.host_file
        ).run()
    except Exception as err:
        logger.exception('Encountered Server Exception: {}'.format(err))


def main():
    parser = argparse.ArgumentParser(
        description='relay_server.py v{}'.format(__version__),
        epilog='{} by {}'.format(__description__, __author__),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )

    parser.add_argument('--log-level', default='DEBUG',
                        help='DEBUG, INFO, WARNING, ERROR, CRITICAL')
    parser.add_argument('--log-file', default=None,
                        help='specify log output to file')
    parser.add_argument('-c', '--client', nargs='+', action='append', required=False,
                        default=os.environ.get('RELAY_CLIENTS', '').split(';'),
                        help='add new client in the form of <name>:<key>:<u|t>[<min-port>-<max-port>],')
    parser.add_argument('-s', '--server', default=os.environ.get('RELAY_SERVER', '0.0.0.0'),
                        help='remote address of listener server or local bind address if listening mode is enabled')
    parser.add_argument('-p', '--port', default=os.environ.get('RELAY_PORT', 443),
                        help='remote port of listener server or local bind port if listening mode is enabled')
    parser.add_argument('--ssl-cert', default=os.environ.get('RELAY_SSL_CERT', None),
                        help='SSL certificate file name')
    parser.add_argument('--ssl-key', default=os.environ.get('RELAY_SSL_KEY', None),
                        help='SSL key file name; if specified will enable listening mode')
    parser.add_argument('--host-file', default=os.environ.get('RELAY_HOST_FILE', None),
                        help='host mapping file name')
    parser.add_argument('-d', '--daemon', action='store_true', default=False,
                        help='run in daemon mode')
    args = parser.parse_args()

    logging.basicConfig(level=getattr(logging, args.log_level),
                        format='%(asctime)s - %(levelname)s - pid:%(process)d - %(message)s')

    allowed_clients = {}
    allowed_tcp_ports = []
    allowed_udp_ports = []
    for clients in args.client:
        if not clients:
            continue
        if type(clients) is str:
            clients = [clients]

        for client in clients:
            try:
                name, key, ports = client.split(':')
                name = str(name)
                key = str(key)

                client_tcp_ports = []
                client_udp_ports = []
                for port in ports.split(','):
                    min_port, max_port = port[1:].split('-')
                    min_port = int(min_port)
                    max_port = int(max_port)
                    if port[0] == 'u':
                        allowed_ports = allowed_udp_ports
                        client_ports = client_udp_ports
                    elif port[0] == 't':
                        allowed_ports = allowed_tcp_ports
                        client_ports = client_tcp_ports
                    else:
                        allowed_ports = client_ports = None
                        error_exit('Invalid port type: {}'.format(ports[0]))

                    if min_port >= max_port:
                        error_exit('Invalid port range: {}-{}'.format(min_port, max_port))

                    new_port_range = range(min_port, max_port)
                    for allowed_port_range in allowed_ports:
                        if set(allowed_port_range).intersection(new_port_range):
                            error_exit('Overlapping port range: {}-{} <> {}-{}'.format(
                                min_port, max_port, allowed_port_range.start, allowed_port_range.stop))
                    allowed_ports.append(new_port_range)
                    client_ports.append(new_port_range)

                if key in allowed_clients:
                    error_exit('Duplicate client key: {}'.format(key))

                allowed_clients[str(key)] = {
                    'name': str(name),
                    'tcp_ports': client_tcp_ports,
                    'udp_ports': client_udp_ports,
                }
            except ValueError:
                error_exit('Invalid client argument: {}'.format(client))

    if not allowed_clients:
        error_exit('No relayer clients specified!')

    if args.daemon:
        import daemon
        with daemon.DaemonContext():
            run_server(args, allowed_clients)
    else:
        run_server(args, allowed_clients)


if __name__ == '__main__':
    main()
