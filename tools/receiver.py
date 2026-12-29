"""Watch a Rivals II game PC on a trusted IPv4 LAN. Python 3.10+, no dependencies."""
import argparse
import ipaddress
import json
import socket
import sys
import time


def discover(port, timeout):
    deadline = time.monotonic() + timeout
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        udp.bind(("", port))
        while time.monotonic() < deadline:
            udp.settimeout(max(.01, deadline - time.monotonic()))
            data, (source, _) = udp.recvfrom(512)
            parts = data.decode("utf-8", "replace").split(":")
            if len(parts) != 3 or parts[0] != "roa2_game_data_hook" or parts[2] != source:
                continue
            if ipaddress.IPv4Address(source).is_private:
                print(f"Discovered {parts[1]!r} at {source}", file=sys.stderr)
                return source
    raise TimeoutError("No announcement received")


def frames(host, port, timeout=4):
    with socket.create_connection((host, port), timeout=timeout) as sock, sock.makefile("rb") as stream:
        while True:
            line = stream.readline(16385)
            if not line:
                raise ConnectionError("Feed closed")
            if len(line) > 16384 or not line.endswith(b"\n"):
                raise ValueError("Oversized or incomplete snapshot")
            snapshot = json.loads(line.decode("utf-8"))
            if not isinstance(snapshot, dict) or not isinstance(snapshot.get("players"), list):
                raise ValueError("Unexpected snapshot format")
            yield snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", nargs="?", help="Game PC IPv4 address (default: UDP discovery)")
    parser.add_argument("--port", type=int, default=4343)
    parser.add_argument("--udp", type=int, default=6500)
    parser.add_argument("--once", action="store_true", help="Read one snapshot or exit on error")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    while True:
        try:
            host = args.host or discover(args.udp, 5)
            for snapshot in frames(host, args.port):
                print(json.dumps(snapshot, ensure_ascii=False), flush=True)
                if args.once:
                    return
        except (OSError, ValueError) as exc:
            print(f"Feed unavailable: {exc}", file=sys.stderr)
            if args.once:
                raise SystemExit(1)
            time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
