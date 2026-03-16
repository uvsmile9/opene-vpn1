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
import configparser
import logging
import os
from collections import namedtuple

from ope_relay.client import RelayClient
from ope_relay.service import SSLCert

VERSION = (1, 0)
__version__ = '.'.join(map(str, VERSION[0:2]))
__description__ = 'UDP/TCP Port Relay Local Server'
__author__ = 'Opene Technologies, Inc.'
__author_email__ = 'admin@opene.com'
__homepage__ = 'https://opene.com'
__license__ = 'All Rights Reserved'

logger = logging.getLogger(__name__)

__config_file__ = "client_config.ini"


def error_exit(msg, code=-1):
    logger.error(msg)
    exit(code)


def run_client(args, tcp_relays, udp_relays):
    try:
        RelayClient(
            SSLCert(args.ssl_cert, args.ssl_key),
            args.server,
            args.port,
            tcp_relays,
            udp_relays,
            args.key
        ).run()
    except Exception as err:
        logger.exception('Encountered Client Exception: {}'.format(err))


def main():
    if os.path.isfile(__config_file__):
        # 配置文件存在则读取配置文件
        cf = configparser.ConfigParser()
        cf.read(__config_file__)
        if "default" not in cf.sections():
            error_exit('Config file does not have default section!')
        default_config = cf['default']
        args = namedtuple('Args', ['key', 'ssl_cert', 'server', 'port', 'tcp_relays', 'udp_relays'])(
            key=default_config.get("key", "abcd"),
            ssl_cert=os.path.join(
                os.path.abspath(os.path.dirname(__file__)),
                default_config.get("ssl_cert", "certs/ssl.crt"),
            ),
            server=default_config.get("server", "127.0.0.1"),
            port=default_config.get("port", '443'),
            tcp_relays=default_config.get("tcp_relays", ''),
            udp_relays=default_config.get("udp_relays", ''),
        )

    else:
        parser = argparse.ArgumentParser(
            description='relay_client.py v{}'.format(__version__),
            epilog='{} by {}'.format(__description__, __author__),
            formatter_class=argparse.ArgumentDefaultsHelpFormatter
        )

        parser.add_argument('--log-level', default='DEBUG',
                            help='DEBUG, INFO, WARNING, ERROR, CRITICAL')
        parser.add_argument('--log-file', default=None,
                            help='specify log output to file')
        parser.add_argument('-k', '--key', required=False, default=os.environ.get('RELAY_KEY'),
                            help='authentication key')
        parser.add_argument('-s', '--server', default=os.environ.get('RELAY_SERVER', '0.0.0.0'),
                            help='remote address of listener server or local bind address if listening mode is enabled')
        parser.add_argument('-p', '--port', default=os.environ.get('RELAY_PORT', 443),
                            help='remote port of listener server or local bind port if listening mode is enabled')
        parser.add_argument('--ssl-cert', default=os.environ.get('RELAY_SSL_CERT', None),
                            help='SSL certificate file name')
        parser.add_argument('--ssl-key', default=os.environ.get('RELAY_SSL_KEY', None),
                            help='SSL key file name, if specified will enable listening mode')
        parser.add_argument('-u', '--udp-relays', default=os.environ.get('RELAYER_UDP_RELAYS', None),
                            help='UDP relays in the form: <local_ip>:<local_port>:<remote_ip>:<remote_port>,...')
        parser.add_argument('-t', '--tcp-relays', default=os.environ.get('RELAYER_TCP_RELAYS', None),
                            help='TCP relays in the form: <local_ip>:<local_port>:<remote_ip>:<remote_port>,...')
        parser.add_argument('-d', '--daemon', action='store_true', default=False,
                            help='run in daemon mode')
        args = parser.parse_args()

        logging_args = {
            'level': getattr(logging, args.log_level),
            'format': '%(asctime)s - %(levelname)s - pid:%(process)d - %(message)s',
        }
        if args.log_file:
            logging_args['filename'] = args.log_file
        logging.basicConfig(**logging_args)

    tcp_relays = [tcp.split(':') for tcp in args.tcp_relays.split(',')] if args.tcp_relays else []
    udp_relays = [udp.split(':') for udp in args.udp_relays.split(',')] if args.udp_relays else []
    if not tcp_relays and not udp_relays:
        error_exit('No listener ports specified!')
    if not args.key:
        error_exit('Client key not specified!')

    if args.daemon:
        import daemon
        with daemon.DaemonContext():
            run_client(args, tcp_relays, udp_relays)
    else:
        run_client(args, tcp_relays, udp_relays)


if __name__ == '__main__':
    main()
