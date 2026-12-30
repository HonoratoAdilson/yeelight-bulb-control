"""Exercise the wire format without going out to the network."""

import io
import json
import unittest
from unittest.mock import patch

from yeelight import Yeelight, YeelightError


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        connection = patch("yeelight.socket.create_connection")
        self.socket = connection.start().return_value.__enter__.return_value
        self.addCleanup(connection.stop)
        self.bulb = Yeelight("127.0.0.1")

    def test_color_and_temperature_commands(self):
        for request_id, (method, args, params) in enumerate([
            ("set_ct_abx", (3500,), [3500, "smooth", 500]),
            ("set_rgb", (0x3366FF,), [3368703, "smooth", 500]),
            ("set_scene", ("ct", 2700, 35), ["ct", 2700, 35]),
            ("set_scene", ("color", 65535, 80), ["color", 65535, 80]),
        ], start=1):
            reply = {"id": request_id, "result": ["ok"]}
            self.socket.makefile.return_value = io.BytesIO(
                b'{"method":"props","params":{"bright":"20"}}\r\n'
                + json.dumps(reply).encode() + b"\r\n"
            )
            self.assertEqual(getattr(self.bulb, method)(*args), reply)
            wire = self.socket.sendall.call_args.args[0]
            self.assertTrue(wire.endswith(b"\r\n"))
            self.assertEqual(json.loads(wire), {"id": request_id, "method": method, "params": params})

    def test_rejected_request_is_not_treated_as_success(self):
        self.socket.makefile.return_value = io.BytesIO(
            b'{"id":1,"error":{"code":-1,"message":"general error"}}\r\n'
        )
        with self.assertRaises(YeelightError):
            self.bulb.set_power(True)
        self.socket.sendall.assert_called_once()
