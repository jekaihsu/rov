"""Observe the SDK sandbox over TCP. No control handover or vehicle commands."""

import argparse

from _common import LiveBridge
from tools.sysid.passive import record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=9760)
    parser.add_argument('--seconds', type=float, default=30.0)
    parser.add_argument('--period', type=float, default=0.1)
    args = parser.parse_args()
    with open(args.output, 'x', encoding='utf-8') as output:
        bridge = LiveBridge(args.host, args.port)

        def read_data():
            return bridge.sdk('QYRovNavigationManage', 'get_rov_data', ['rov', 'dvl'])

        try:
            record(bridge.status_api.get_rov_status, read_data, output, source='sandbox',
                   seconds=args.seconds, period_s=args.period)
        finally:
            bridge.status_api.disconnect_rov()
            bridge.close()


if __name__ == '__main__':
    main()
