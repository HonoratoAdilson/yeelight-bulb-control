"""Discovery against fake lamps on loopback, without going out to the network."""

import json
import socket
import socketserver
import threading
import time
import unittest
from unittest.mock import patch

import yeelight
from lighting import Light, connect
from yeelight import Yeelight, find_bulb


class FakeLamp(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, test, address="127.0.0.1", port=0, silent=False):
        self.silent = silent
        self.requests = []
        super().__init__((address, port), Handler)
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()
        test.addCleanup(self.server_close)
        test.addCleanup(self.shutdown)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline()
        if not line or self.server.silent:
            time.sleep(0.5 if line else 0)
            return
        request = json.loads(line)
        self.server.requests.append(request["method"])
        values = {"power": "on", "bright": "65", "color_mode": "2", "ct": "3500"}
        result = [values.get(name, "") for name in request["params"]]
        self.wfile.write(json.dumps({"id": request["id"], "result": result}).encode() + b"\r\n")


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        # Nothing answers SSDP or the scan unless a test says so.
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(self.udp.close)
        self.udp.bind(("127.0.0.1", 0))
        address, port = self.udp.getsockname()
        for name, value in {"SSDP_ADDR": address, "SSDP_PORT": port}.items():
            self.replace(name, value)
        self.replace("_local_addresses", lambda: ["127.0.0.1"])
        self.replace("_guess_local_subnet", lambda: "127.0.0.1/32")
        self.replace("YEELIGHT_PORT", self.closed_port())

    def replace(self, name, value):
        patcher = patch.object(yeelight, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def closed_port(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def answer_ssdp(self, *ports, ignore=0):
        def serve():
            for _ in range(ignore):
                self.udp.recvfrom(2048)
            _, sender = self.udp.recvfrom(2048)
            self.udp.sendto(b"garbage", sender)
            self.udp.sendto(b"HTTP/1.1 200 OK\r\nLocation: nonsense\r\n\r\n", sender)
            for port in ports:
                self.udp.sendto(b"HTTP/1.1 200 OK\r\nLocation: yeelight://127.0.0.1:%d\r\n\r\n"
                                % port, sender)

        threading.Thread(target=serve, daemon=True).start()

    def timed(self, call):
        start = time.monotonic()
        result = call()
        return result, time.monotonic() - start

    def test_first_ssdp_reply_ends_the_search(self):
        lamp = FakeLamp(self)
        self.answer_ssdp(lamp.server_address[1])
        address, elapsed = self.timed(find_bulb)
        self.assertEqual(address, lamp.server_address)
        self.assertLess(elapsed, 0.6)

    def test_lost_ssdp_request_is_repeated(self):
        lamp = FakeLamp(self)
        self.answer_ssdp(lamp.server_address[1], ignore=1)
        address, elapsed = self.timed(lambda: find_bulb(scan=False))
        self.assertEqual(address, lamp.server_address)
        self.assertLess(elapsed, 1)

    def test_silent_device_does_not_hide_the_lamp(self):
        silent, lamp = FakeLamp(self, silent=True), FakeLamp(self)
        self.answer_ssdp(silent.server_address[1], lamp.server_address[1])
        address, elapsed = self.timed(find_bulb)
        self.assertEqual(address, lamp.server_address)
        self.assertLess(elapsed, 0.6)

    def test_cached_lamp_answers_without_discovery(self):
        lamp = FakeLamp(self)
        self.replace("YEELIGHT_PORT", lamp.server_address[1])
        with patch("lighting.YEELIGHT_PORT", lamp.server_address[1]), \
                patch("yeelight.discover_ssdp") as ssdp:
            (bulb, light), elapsed = self.timed(lambda: connect("127.0.0.1"))
        self.assertEqual((bulb.ip, light), ("127.0.0.1", Light(True, 65, 3500)))
        self.assertLess(elapsed, 0.3)
        ssdp.assert_not_called()

    def test_stale_cache_does_not_delay_discovery(self):
        lamp = FakeLamp(self)
        self.answer_ssdp(lamp.server_address[1])
        release = threading.Event()
        self.addCleanup(release.set)

        def probe(address):
            if address == ("127.0.0.9", 1):
                release.wait(5)
                raise TimeoutError
            return address

        address, elapsed = self.timed(lambda: find_bulb(cached=("127.0.0.9", 1), probe=probe))
        self.assertEqual(address, lamp.server_address)
        self.assertLess(elapsed, 1)

    def test_scan_covers_for_ssdp(self):
        lamp = FakeLamp(self)
        self.replace("YEELIGHT_PORT", lamp.server_address[1])
        with patch.object(yeelight.discover_scan, "__defaults__",
                          (None, lamp.server_address[1], 1.0, 128, None)):
            address, elapsed = self.timed(find_bulb)
            self.assertEqual(address, lamp.server_address)
            self.assertLess(elapsed, 1.5)
            with patch("yeelight.discover_scan") as scan, self.assertRaises(RuntimeError):
                find_bulb(scan=False)
            scan.assert_not_called()

    def test_scan_survives_a_thread_limit(self):
        lamp = FakeLamp(self)
        start, allowed = threading.Thread.start, [None] * 3

        def limited(thread):
            if not allowed:
                raise RuntimeError("can't start new thread")
            allowed.pop()
            start(thread)

        with patch.object(threading.Thread, "start", limited):
            scan = yeelight.discover_scan("127.0.0.0/28", port=lamp.server_address[1])
            self.assertEqual(next(scan), "127.0.0.1")
            self.assertEqual(list(scan), [])
            with self.assertRaises(RuntimeError):
                list(yeelight.discover_scan("127.0.0.0/28", port=lamp.server_address[1]))

    def test_nothing_found(self):
        with self.assertRaises(RuntimeError):
            find_bulb()
        with self.assertRaises(ValueError):
            find_bulb(subnet="not a subnet")

    def test_no_network(self):
        self.replace("_local_addresses", lambda: [])
        with patch("yeelight._guess_local_subnet", side_effect=OSError), \
                self.assertRaises(RuntimeError):
            find_bulb()


class ConnectionTests(unittest.TestCase):
    def test_only_the_connection_is_retried(self):
        lamp = FakeLamp(self)
        original = socket.create_connection
        failures = [ConnectionResetError()]

        def flaky(*args, **options):
            if failures:
                raise failures.pop()
            return original(*args, **options)

        with patch("yeelight.socket.create_connection", side_effect=flaky):
            Yeelight(*lamp.server_address).toggle()
        self.assertEqual(lamp.requests, ["toggle"])

    def test_a_reply_that_never_comes_does_not_repeat_the_command(self):
        with patch("yeelight.socket.create_connection") as connection:
            stream = connection.return_value.__enter__.return_value
            stream.makefile.return_value.__enter__.return_value.readline.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                Yeelight("127.0.0.1").toggle()
        stream.sendall.assert_called_once()


if __name__ == "__main__":
    unittest.main()
