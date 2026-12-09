import contextlib
import io
import json
import socket
import struct
import unittest
from unittest.mock import MagicMock, patch

import join_kasa as kasa


class ProtocolTests(unittest.TestCase):
    def test_known_vector_and_round_trip(self):
        self.assertEqual(kasa.encrypt(b'{}'), bytes([0xd0, 0xad]))
        self.assertEqual(kasa.decrypt(kasa.encrypt(bytes(range(256)))), bytes(range(256)))

    def test_fragmented_tcp_reply(self):
        reply = kasa.encrypt(b'{"system":{"get_sysinfo":{"err_code":0}}}')
        sock = MagicMock()
        sock.recv.side_effect = [struct.pack('>I', len(reply))[:2],
                                 struct.pack('>I', len(reply))[2:], reply[:3], reply[3:]]
        with patch.object(socket, 'create_connection') as connect:
            connect.return_value.__enter__.return_value = sock
            result = kasa.query('192.168.0.1', {'system': {'get_sysinfo': {}}})
        self.assertEqual(result['system']['get_sysinfo']['err_code'], 0)
        sent = sock.sendall.call_args.args[0]
        self.assertEqual(struct.unpack('>I', sent[:4])[0], len(sent) - 4)

    def test_oversized_reply_rejected_before_body(self):
        sock = MagicMock()
        sock.recv.return_value = struct.pack('>I', kasa.MAX_REPLY + 1)
        with patch.object(socket, 'create_connection') as connect:
            connect.return_value.__enter__.return_value = sock
            with self.assertRaises(ValueError):
                kasa.query('192.168.0.1', {})
        self.assertEqual(sock.recv.call_count, 1)

    def test_closed_socket_is_not_success(self):
        sock = MagicMock()
        sock.recv.return_value = b''
        with self.assertRaises(EOFError):
            kasa.receive(sock, 4)

    def test_empty_scan_is_success(self):
        with patch.object(kasa, 'method', return_value={'ap_list': []}):
            self.assertEqual(kasa.scan('192.168.0.1', 1), [])

    def test_scan_fallback_on_device_error(self):
        with patch.object(kasa, 'method', side_effect=[kasa.DeviceError(), {'ap_list': []}]) as method:
            self.assertEqual(kasa.scan('192.168.0.1', 1), [])
            self.assertEqual(method.call_args_list[1].args[1], 'smartlife.iot.common.softaponboarding')

    def test_scan_timeout_is_not_empty_or_retried(self):
        with patch.object(kasa, 'method', side_effect=socket.timeout()) as method:
            with self.assertRaises(socket.timeout):
                kasa.scan('192.168.0.1', 1)
            self.assertEqual(method.call_count, 1)

    def test_missing_scan_list_is_error(self):
        with patch.object(kasa, 'method', return_value={'err_code': 0}):
            with self.assertRaises(ValueError):
                kasa.scan('192.168.0.1', 1)


class CliTests(unittest.TestCase):
    def join(self, effect=None):
        output = io.StringIO()
        def response(*args):
            self.assertEqual(args[3]['password'], 'test-secret')
            if effect:
                raise effect
            return {'err_code': 0}
        with patch('sys.stdin.isatty', return_value=True), \
                patch.object(kasa.getpass, 'getpass', return_value='test-secret'), \
                patch.object(kasa, 'method', side_effect=response) as method, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = kasa.main(['join', 'Example Wi-Fi'])
        self.assertNotIn('test-secret', output.getvalue())
        return code, output.getvalue(), method

    def test_join_success_does_not_claim_connected(self):
        code, output, method = self.join()
        self.assertEqual(code, 0)
        self.assertIn('does not yet confirm', output)
        self.assertEqual(method.call_count, 1)

    def test_join_timeout_requires_verification_without_retry(self):
        code, output, method = self.join(socket.timeout())
        self.assertEqual(code, 2)
        self.assertIn('verify before retrying', output)
        self.assertEqual(method.call_count, 1)

    def test_no_password_argument(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            kasa.main(['join', 'Example', '--password', 'secret'])

    def test_empty_password_sends_nothing(self):
        with patch('sys.stdin.isatty', return_value=True), \
                patch.object(kasa.getpass, 'getpass', return_value=''), \
                patch.object(kasa, 'method') as method, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(kasa.main(['join', 'Example']), 1)
            method.assert_not_called()


if __name__ == '__main__':
    unittest.main()
