"""Minimal wrapper for the Yeelight LAN Control API.

Discovers the bulb (SSDP multicast, falling back to a port scan of the
local /24) and speaks the JSON-RPC protocol over TCP port 55443.

Usage:
    python3 yeelight.py status   # power / bright / mode / model summary
    python3 yeelight.py props    # every readable property, raw
    python3 yeelight.py cron     # power-off timer, if any
    python3 yeelight.py on
    python3 yeelight.py off
    python3 yeelight.py toggle
    python3 yeelight.py --subnet 192.168.1.0/24 on
    python3 yeelight.py --ip 192.168.1.107 on
"""

import argparse
import ipaddress
import json
import queue
import select
import socket
import threading
import time

YEELIGHT_PORT = 55443
CONNECT_TIMEOUT = 2

# The last known address gets a head start over discovery, and SSDP over the
# port scan, so the usual case needs no extra traffic.
CACHE_HEAD_START = 0.4
SCAN_DELAY = 0.7

# Full set of properties the LAN Control protocol supports. Fields the
# bulb doesn't implement (e.g. bg_* on models with no ambient light layer)
# come back as "".
ALL_PROPS = [
    "power", "bright", "ct", "rgb", "hue", "sat", "color_mode",
    "flowing", "delayoff", "flow_params", "music_on", "name",
    "bg_power", "bg_flowing", "bg_flow_params", "bg_ct", "bg_lmode",
    "bg_bright", "bg_rgb", "bg_hue", "bg_sat", "nl_br", "active_mode",
    "model", "fw_ver",
]

SSDP_ADDR = "239.255.255.250"
SSDP_PORT = 1982
SSDP_MSG = (
    "M-SEARCH * HTTP/1.1\r\n"
    "HOST: 239.255.255.250:1982\r\n"
    'MAN: "ssdp:discover"\r\n'
    "ST: wifi_bulb\r\n"
    "\r\n"
).encode()


class YeelightError(Exception):
    """The lamp responded but rejected a request."""


class Yeelight:
    def __init__(self, ip, port=YEELIGHT_PORT):
        self.ip = ip
        self.port = port
        self._id = 0

    def _call(self, method, params, retries=2):
        self._id += 1
        payload = json.dumps({"id": self._id, "method": method, "params": params}) + "\r\n"
        last_error = None
        for attempt in range(retries + 1):
            try:
                connection = socket.create_connection((self.ip, self.port), timeout=CONNECT_TIMEOUT)
            except OSError as error:
                # Nothing was sent yet, so even "toggle" is safe to try again.
                if attempt:
                    raise
                last_error = error
                time.sleep(0.3)
                continue
            with connection as s:
                s.sendall(payload.encode())
                s.settimeout(5)
                # A reply can span TCP packets or follow a "props" notification.
                with s.makefile("rb") as stream:
                    while line := stream.readline(65536):
                        reply = json.loads(line)
                        if reply.get("id") != self._id:
                            continue
                        if "error" in reply:
                            raise YeelightError(reply["error"])
                        return reply
            # The bulb sometimes accepts the TCP connection but sends nothing
            # back (closes immediately) when it's already busy with another
            # connection. Retrying a fresh connection resolves it.
            last_error = ConnectionError(f"empty response from {self.ip}:{self.port}")
            time.sleep(0.3)
        raise last_error

    def get_prop(self, *props):
        return self._call("get_prop", list(props))

    def get_all_props(self):
        """Query every known property and return it as a {name: value} dict."""
        result = self._call("get_prop", ALL_PROPS)["result"]
        return dict(zip(ALL_PROPS, result))

    def cron_get(self, timer_type=0):
        """timer_type 0 is the only one the protocol defines (power-off timer)."""
        return self._call("cron_get", [timer_type])

    def set_power(self, on: bool, effect="smooth", duration=500):
        return self._call("set_power", ["on" if on else "off", effect, duration])

    def set_bright(self, brightness: int, effect="smooth", duration=500):
        return self._call("set_bright", [brightness, effect, duration])

    def set_ct_abx(self, kelvin: int, effect="smooth", duration=500):
        return self._call("set_ct_abx", [kelvin, effect, duration])

    def set_rgb(self, rgb: int, effect="smooth", duration=500):
        return self._call("set_rgb", [rgb, effect, duration])

    def set_scene(self, mode: str, value: int, brightness: int):
        """Set light and brightness together, turning the bulb on if necessary."""
        return self._call("set_scene", [mode, value, brightness])

    def toggle(self):
        return self._call("toggle", [])


def _local_addresses():
    """IPv4 address of each network interface, the default route first."""
    addresses = []
    try:
        addresses.append(_default_address())
    except OSError:
        pass
    try:
        addresses += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(addresses) if not ip.startswith("127.")]


def discover_ssdp(timeout=3, stop=None):
    """Real Yeelight discovery protocol. Requires being on the same L2
    broadcast domain as the bulb (won't cross a NAT boundary like WSL2's).

    Yields (ip, port) as each reply arrives. The search goes out on every
    interface: with a VPN or virtual adapter, the default one may be wrong."""
    sockets = []
    seen = set()
    try:
        for address in _local_addresses():
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sockets.append(sock)
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
            except OSError:
                sockets.pop().close()
        if not sockets:
            return
        start = time.monotonic()
        # UDP can get lost, so repeat the search a few times.
        sends = [0, 0.3, 1]
        while (elapsed := time.monotonic() - start) < timeout and not (stop and stop.is_set()):
            if sends and elapsed >= sends[0]:
                sends.pop(0)
                for sock in sockets:
                    try:
                        sock.sendto(SSDP_MSG, (SSDP_ADDR, SSDP_PORT))
                    except OSError:
                        pass
            for sock in select.select(sockets, [], [], 0.1)[0]:
                try:
                    found = _parse_location(sock.recvfrom(2048)[0])
                except (OSError, ValueError):
                    continue
                if found and found not in seen:
                    seen.add(found)
                    yield found
    finally:
        for sock in sockets:
            sock.close()


def _parse_location(data):
    for line in data.decode(errors="replace").split("\r\n"):
        if line.lower().startswith("location:"):
            ip, port = line.split(":", 1)[1].strip().replace("yeelight://", "").split(":")
            return ip, int(port)
    return None


def discover_scan(subnet=None, port=YEELIGHT_PORT, timeout=1.0, workers=128, stop=None):
    """Fallback: probe every host on the /24 for the open control port.

    Yields each IP as soon as it answers."""
    if subnet is None:
        subnet = _guess_local_subnet()
    hosts = queue.SimpleQueue()
    for ip in ipaddress.ip_network(subnet, strict=False).hosts():
        hosts.put(str(ip))
    workers = min(workers, hosts.qsize())
    found = queue.SimpleQueue()

    def work():
        while not (stop and stop.is_set()):
            try:
                ip = hosts.get_nowait()
            except queue.Empty:
                break
            try:
                with socket.create_connection((ip, port), timeout=timeout):
                    found.put(ip)
            except OSError:
                pass
        found.put(None)

    # Unlike an executor's threads, daemon threads never delay the exit.
    for started in range(workers):
        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError:  # Out of threads: the ones running cover the queue.
            if not started:
                raise
            workers = started
            break
    while workers:
        ip = found.get()
        if ip is None:
            workers -= 1
        else:
            yield ip


def _default_address():
    # Connecting a UDP socket only picks the route, it sends nothing.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]


def _guess_local_subnet():
    return f"{_default_address().rpartition('.')[0]}.0/24"


def _answers(address):
    Yeelight(*address).get_prop("power")
    return address


def find_bulb(subnet=None, *, cached=None, scan=True, probe=_answers):
    """Try the cached address, SSDP and a port scan, and return what probe
    returns for the first address where it succeeds."""
    if subnet is not None:
        ipaddress.ip_network(subnet, strict=False)  # Reject a typo right away.
    events = queue.SimpleQueue()
    stop = threading.Event()
    seen = set()
    running = 0
    last_error = None

    def spawn(work):
        nonlocal running
        running += 1

        def run():
            error = None
            try:
                work()
            except Exception as caught:
                error = caught
            events.put(("ended", error))

        threading.Thread(target=run, daemon=True).start()

    def check(address):
        if address in seen:
            return
        seen.add(address)

        def attempt():
            try:
                result = probe(address)
            except Exception:
                seen.discard(address)  # Another source may find it again.
                raise
            events.put(("found", result))

        spawn(attempt)

    def search_ssdp():
        for address in discover_ssdp(stop=stop):
            events.put(("candidate", address))

    def search_ports():
        if not stop.wait(SCAN_DELAY):
            for ip in discover_scan(subnet=subnet, stop=stop):
                events.put(("candidate", (ip, YEELIGHT_PORT)))

    discovering = False
    try:
        if cached is not None:
            check(cached)
        while running or not discovering:
            event = value = None
            if running:
                try:
                    event, value = events.get(timeout=None if discovering else CACHE_HEAD_START)
                except queue.Empty:
                    pass
            if event == "found":
                return value
            if event == "candidate":
                check(value)
            elif event == "ended":
                running -= 1
                last_error = value or last_error
            if not discovering:
                discovering = True
                spawn(search_ssdp)
                if scan:
                    spawn(search_ports)
    finally:
        stop.set()
    raise RuntimeError("No Yeelight bulb found (tried SSDP and port scan)") from last_error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "props", "cron", "on", "off", "toggle"])
    parser.add_argument("--ip", help="skip discovery, use this IP directly")
    parser.add_argument("--subnet", help="subnet to scan, e.g. 192.168.1.0/24")
    args = parser.parse_args()

    if args.ip:
        ip, port = args.ip, YEELIGHT_PORT
    else:
        ip, port = find_bulb(subnet=args.subnet)
        print(f"Found bulb at {ip}:{port}")

    bulb = Yeelight(ip, port)

    if args.action == "status":
        props = bulb.get_all_props()
        print(f"power      = {props['power']}")
        print(f"bright     = {props['bright']}%")
        print(f"color_mode = {props['color_mode']} (1=rgb 2=ct 3=hsv)")
        print(f"model      = {props['model']} (fw {props['fw_ver']})")
    elif args.action == "props":
        for name, value in bulb.get_all_props().items():
            print(f"{name:16s} = {value!r}")
    elif args.action == "cron":
        print(bulb.cron_get())
    elif args.action == "on":
        print(bulb.set_power(True))
    elif args.action == "off":
        print(bulb.set_power(False))
    elif args.action == "toggle":
        print(bulb.toggle())


if __name__ == "__main__":
    main()
