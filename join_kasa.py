#!/usr/bin/env python3
"""Offline-friendly setup for legacy Kasa plugs. Python standard library only."""

import argparse
import getpass
import ipaddress
import json
import socket
import struct
import sys
import time

MAX_REPLY = 131072


class DeviceError(Exception):
    pass


def encrypt(data):
    key = 171
    result = bytearray()
    for value in data:
        key ^= value
        result.append(key)
    return bytes(result)


def decrypt(data):
    key = 171
    result = bytearray()
    for value in data:
        result.append(key ^ value)
        key = value
    return bytes(result)


def receive(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError('Device closed the connection before completing its reply')
        data.extend(chunk)
    return bytes(data)


def query(host, payload, timeout=15):
    data = encrypt(json.dumps(payload).encode())
    with socket.create_connection((host, 9999), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(struct.pack('>I', len(data)) + data)
        size = struct.unpack('>I', receive(sock, 4))[0]
        if not 0 < size <= MAX_REPLY:
            raise ValueError('Invalid device response length')
        response = json.loads(decrypt(receive(sock, size)))
        if not isinstance(response, dict):
            raise ValueError('Expected a device response object')
        return response


def method(host, module, name, params, timeout):
    response = query(host, {module: {name: params}}, timeout)
    result = response.get(module, {}).get(name)
    if not isinstance(result, dict) or 'err_code' not in result:
        raise ValueError('Device returned an unexpected response')
    if result['err_code'] != 0:
        # Do not print raw responses: provisioning responses could contain secrets.
        raise DeviceError('Device error code: ' + str(result['err_code']))
    return result


def scan(host, timeout):
    try:
        result = method(host, 'netif', 'get_scaninfo', {'refresh': 1}, timeout)
    except DeviceError:
        result = method(host, 'smartlife.iot.common.softaponboarding',
                        'get_scaninfo', {'refresh': 1}, timeout)
    if not isinstance(result.get('ap_list'), list):
        raise ValueError('Scan response did not include a network list')
    return [{key: ap[key] for key in ('ssid', 'key_type', 'rssi', 'channel') if key in ap}
            for ap in result['ap_list']]


def discover(broadcast, timeout, mac=None):
    packet = encrypt(b'{"system":{"get_sysinfo":{}}}')
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(packet, (broadcast, 9999))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            sock.settimeout(max(0.01, deadline - time.monotonic()))
            try:
                data, address = sock.recvfrom(MAX_REPLY)
            except socket.timeout:
                break
            try:
                info = json.loads(decrypt(data))['system']['get_sysinfo']
                device_mac = normalize_mac(info.get('mac', ''))
                if mac and device_mac != normalize_mac(mac):
                    continue
                found[address[0]] = {'ip': address[0], **{
                    key: info[key] for key in ('model', 'hw_ver', 'sw_ver', 'rssi', 'relay_state')
                    if key in info}}
            except (ValueError, KeyError, TypeError, UnicodeError):
                continue
    return list(found.values())


def normalize_mac(value):
    return value.replace(':', '').replace('-', '').upper()


def ipv4(value):
    try:
        return str(ipaddress.IPv4Address(value))
    except ipaddress.AddressValueError as exc:
        raise argparse.ArgumentTypeError('Use an IPv4 address') from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', type=ipv4, default='192.168.0.1')
    parser.add_argument('--timeout', type=float, default=15)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('info', help='Read model and firmware')
    commands.add_parser('scan', help='Ask the plug to scan for Wi-Fi networks')
    join = commands.add_parser('join', help='Configure Wi-Fi with a hidden password prompt')
    join.add_argument('ssid')
    discovery = commands.add_parser('discover', help='Find legacy devices after reconnecting to home Wi-Fi')
    discovery.add_argument('--broadcast', type=ipv4, default='255.255.255.255')
    discovery.add_argument('--mac', help='Only report the device matching this label MAC')
    args = parser.parse_args(argv)
    if not 0 < args.timeout <= 60:
        parser.error('--timeout must be greater than 0 and at most 60 seconds')
    try:
        if args.command == 'info':
            result = method(args.host, 'system', 'get_sysinfo', {}, args.timeout)
            result = {k: result[k] for k in ('model', 'hw_ver', 'sw_ver', 'rssi', 'relay_state') if k in result}
        elif args.command == 'scan':
            result = scan(args.host, args.timeout)
        elif args.command == 'discover':
            result = discover(args.broadcast, args.timeout, args.mac)
            if not result:
                print('No matching legacy devices responded. This does not prove the join failed.')
                return 1
        else:
            if not sys.stdin.isatty():
                parser.error('Run join in an interactive terminal for the hidden password prompt')
            print('Configuring the plug at {} to join {!r}.'.format(args.host, args.ssid))
            password = getpass.getpass('Wi-Fi password (hidden; never saved): ')
            if not password:
                print('Empty password; nothing sent.', file=sys.stderr)
                return 1
            payload = {'ssid': args.ssid, 'password': password, 'key_type': 3}
            try:
                method(args.host, 'netif', 'set_stainfo', payload, args.timeout)
            except DeviceError:
                method(args.host, 'smartlife.iot.common.softaponboarding',
                       'set_stainfo', payload, args.timeout)
            except (socket.timeout, EOFError, ConnectionResetError):
                print('No complete confirmation. The plug may have switched networks; verify before retrying.')
                return 2
            finally:
                payload.clear()
                password = None
            print('Request accepted. Wait about 60 seconds, reconnect to home Wi-Fi, then run discover.')
            print('Acceptance does not yet confirm association or cloud registration.')
            return 0
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    except (OSError, EOFError, ValueError, DeviceError) as exc:
        # Exception messages from third-party/device data are intentionally omitted.
        print('Request failed ({}). Check Wi-Fi, target IP, and legacy protocol support.'.format(
            type(exc).__name__), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\nCancelled.', file=sys.stderr)
        return 130


if __name__ == '__main__':
    sys.exit(main())
