"""Windows integration test using a disposable loopback port, not the game's port."""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from build import setup_msvc


def exercise(server, address, config):
    def send(data):
        server.stdin.write(data + "\n")
        server.stdin.flush()

    for _ in range(50):
        send("status")
        status = server.stdout.readline().strip()
        if status != "starting":
            break
        time.sleep(.02)
    assert status == "TCP ready; no discovery", status
    send("hz")
    assert server.stdout.readline().strip() == "20"
    network = config.read_text()
    config.write_text(network + "\n[collector]\nExportHz=10\n")
    send("hz")
    assert server.stdout.readline().strip() == "10"
    config.write_text(network + "\n[collector]\nExportHz=99\n")
    send("hz")
    assert server.stdout.readline().strip() == "20"
    send('{"id":0}')
    with socket.socket() as slow, socket.create_connection(address, 3) as fast, fast.makefile("rb") as stream:
        slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 512)
        slow.connect(address)
        assert json.loads(stream.readline()) == {"id": 0}
        # Saturate the non-reader while verifying full LF framing on another client.
        payload = "x"*15000
        previous = 0
        for i in range(1, 401):
            send(json.dumps({"id": i, "data": payload}))
            frame = json.loads(stream.readline())
            assert frame["id"] > previous and frame["data"] == payload
            previous = frame["id"]
        assert stream.readline() == b"", "stale connection was not dropped"
    send('{"id":401}')
    with socket.create_connection(address, 3) as again, again.makefile("rb") as stream:
        assert json.loads(stream.readline()) == {"id": 401}
    print("Slow client, 400 large frames, stale timeout and reconnect passed")


if __name__ == "__main__":
    setup_msvc()
    work = ROOT / "build/network-test"
    (work / "dlls").mkdir(parents=True, exist_ok=True)
    exe = work / "dlls/test.exe"
    flags = ["cl", "/nologo", "/EHsc", "/std:c++20", "/O2", "/DNOMINMAX", "/DWIN32_LEAN_AND_MEAN"]
    subprocess.run([*flags, "/c", "/Fohost.obj", ROOT / "tests/server.cpp"],
                   cwd=work / "dlls", check=True)
    subprocess.run([*flags, "host.obj", ROOT / "native/server.cpp", f"/Fe:{exe}", "/link", "ws2_32.lib",
                    "iphlpapi.lib", "ole32.lib", "uuid.lib"], cwd=work / "dlls", check=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        address = s.getsockname()
    config = work / "config.ini"
    config.write_text(
        f"[network]\nBindAddress=127.0.0.1\nTcpPort={address[1]}\nUdpPort=6500\nDiscovery=0\n")
    with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        try:
            exercise(p, address, config)
        finally:
            p.stdin.close()
            try:
                assert p.wait(3) == 0
            except subprocess.TimeoutExpired:
                p.kill()
                raise
