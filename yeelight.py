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
import concurrent.futures
import ipaddress
import json
import socket
import time

YEELIGHT_PORT = 55443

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
            with socket.create_connection((self.ip, self.port), timeout=5) as s:
                s.sendall(payload.encode())
                s.settimeout(5)
                data = s.recv(4096)
            if data:
                return json.loads(data.decode())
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

    def toggle(self):
        return self._call("toggle", [])


def discover_ssdp(timeout=3):
    """Real Yeelight discovery protocol. Requires being on the same L2
    broadcast domain as the bulb (won't cross a NAT boundary like WSL2's)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(timeout)
    found = []
    try:
        sock.sendto(SSDP_MSG, (SSDP_ADDR, SSDP_PORT))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data, _ = sock.recvfrom(2048)
            except socket.timeout:
                break
            text = data.decode(errors="replace")
            for line in text.split("\r\n"):
                if line.lower().startswith("location:"):
                    loc = line.split(":", 1)[1].strip().replace("yeelight://", "")
                    ip, port = loc.split(":")
                    found.append((ip, int(port)))
    finally:
        sock.close()
    return found


def discover_scan(subnet=None, port=YEELIGHT_PORT, timeout=1.0, workers=50):
    """Fallback: probe every host on the /24 for the open control port."""
    if subnet is None:
        subnet = _guess_local_subnet()
    network = ipaddress.ip_network(subnet, strict=False)

    def check(ip):
        ip = str(ip)
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return ip
        except OSError:
            return None

    found = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for result in ex.map(check, network.hosts()):
            if result:
                found.append(result)
    return found


def _guess_local_subnet():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(2)
    try:
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
    finally:
        s.close()
    parts = local_ip.split(".")
    return f"{'.'.join(parts[:3])}.0/24"


def find_bulb(subnet=None):
    for ip, port in discover_ssdp():
        return ip, port
    for ip in discover_scan(subnet=subnet):
        return ip, YEELIGHT_PORT
    raise RuntimeError("No Yeelight bulb found (tried SSDP and port scan)")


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
