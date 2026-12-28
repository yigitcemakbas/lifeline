"""Place real calls through Lifeline with phone software other people wrote.

Runs the actual gateway with the live AI. baresip and PJSIP phones call through it, and another
PJSIP phone picks up. There is one channel, so everyone but the first has to wait.

    brew install baresip pjproject        # or your system's packages
    python scripts/check_phones.py        # about 90 seconds; needs GROQ_API_KEY

Checks that calls are held and not refused, that callers are asked and can answer, that the same
calls connect in order of urgency, that a text sent before the call counts, and that phones that
die do not take a channel with them.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

GATEWAY, CALLEE, API = 5070, 5090, 8061
MODULES = [Path(p) for p in ("/opt/homebrew", "/usr/local", "/usr")]


def own_address() -> str:
    """baresip will not call over loopback. Connecting a UDP socket sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))
        return str(s.getsockname()[0])


IP = own_address()


def baresip_modules() -> Path:
    found = [m for p in MODULES for m in p.glob("lib/**/baresip/modules") if m.is_dir()]
    if not found:
        raise SystemExit("baresip's modules were not found")
    return found[0]


class Phone:
    """A baresip phone, driven through its control port."""

    def __init__(self, name: str, n: int, home: Path) -> None:
        self.name, self.port, self.control = name, 6100 + 10 * n, 7100 + n
        self.home = home / name
        self.log = ""
        self.events: list[str] = []

    async def start(self) -> None:
        self.home.mkdir()
        (self.home / "config").write_text(
            f"sip_listen {IP}:{self.port}\nmodule_path {baresip_modules()}\n"
            "audio_player aubridge,x\naudio_source ausine,300\naudio_alert aubridge,y\n"
            "module g711.so\nmodule ausine.so\nmodule aubridge.so\n"
            "module_app account.so\nmodule_app contact.so\nmodule_app menu.so\n"
            f"module_app ctrl_tcp.so\nctrl_tcp_listen 127.0.0.1:{self.control}\n"
        )
        (self.home / "accounts").write_text(
            f"<sip:{self.name}@{IP}:{self.port}>;regint=0;"
            f'outbound="sip:{IP}:{GATEWAY};lr";audio_codecs=PCMU\n'
        )
        (self.home / "contacts").write_text(f'"Lifeline" <sip:lifeline@{IP}:{GATEWAY}>\n')
        self.process = await asyncio.create_subprocess_exec(
            *("baresip", "-4", "-c", "-s", "-f", str(self.home)),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self._tasks = [asyncio.create_task(self._read_log())]
        for _ in range(80):
            try:
                self.r, self.w = await asyncio.open_connection("127.0.0.1", self.control)
                break
            except OSError:
                await asyncio.sleep(0.1)
        else:
            raise SystemExit(f"baresip did not start:\n{self.log[-800:]}")
        self._tasks.append(asyncio.create_task(self._read_events()))
        self.do("contact_next")

    async def _read_log(self) -> None:
        assert self.process.stdout
        while chunk := await self.process.stdout.read(4096):
            self.log += chunk.decode(errors="replace")

    async def _read_events(self) -> None:
        while True:
            try:
                size = int((await self.r.readuntil(b":"))[:-1])
                event = json.loads((await self.r.readexactly(size + 1))[:-1])
            except (asyncio.IncompleteReadError, ConnectionError):
                return
            self.events.append(str(event.get("type", "")))

    def do(self, command: str, params: str = "") -> None:
        body = json.dumps({"command": command, "params": params}).encode()
        self.w.write(b"%d:%s," % (len(body), body))

    def call(self) -> None:
        self.do("dial", f"sip:help@{IP}:{CALLEE}")

    def text(self, words: str) -> None:
        self.do("message", words)

    @property
    def talking(self) -> int:
        """How many times a call has connected."""
        return self.events.count("CALL_ESTABLISHED")

    def die(self) -> None:
        """A flat battery: nobody is told."""
        if self.process.returncode is None:
            self.process.kill()


def view() -> dict[str, Any]:
    with urllib.request.urlopen(f"http://127.0.0.1:{API}/line", timeout=5) as r:
        return dict(json.load(r))


async def until(check: Callable[[], Any], within: float, what: str) -> float:
    start = time.monotonic()
    while not check():
        if time.monotonic() - start > within:
            raise SystemExit(f"FAILED: {what} (waited {within:.0f} s)")
        await asyncio.sleep(0.05)
    took = time.monotonic() - start
    print(f"  ok  {what} ({took:.1f} s)")
    return took


def gateway_up() -> bool:
    try:
        return bool(view())
    except OSError:
        return False


async def main() -> int:
    if missing := [x for x in ("baresip", "pjsua") if not shutil.which(x)]:
        print(f"install {' and '.join(missing)} first; see the top of this file", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        names = ("anna", "wifi", "ben", "cara", "dan", "eve")
        phones = [Phone(n, i, home) for i, n in enumerate(names)]
        anna, wifi, ben, cara, dan, eve = phones
        quiet = {"stdout": asyncio.subprocess.DEVNULL, "stderr": asyncio.subprocess.DEVNULL}
        callee = await asyncio.create_subprocess_exec(
            *("pjsua", "--null-audio", "--auto-answer=200", f"--local-port={CALLEE}", "--no-tcp"),
            *(f"--ip-addr={IP}", f"--bound-addr={IP}"),
            stdin=asyncio.subprocess.PIPE,
            **quiet,
        )
        gateway = await asyncio.create_subprocess_exec(
            *(sys.executable, "-m", "lifeline.gateway", "--listen", f"{IP}:{GATEWAY}"),
            *("--next-hop", f"{IP}:{CALLEE}", "--channels", "1", "--popup-wait", "5"),
            *("--api", f"127.0.0.1:{API}"),
        )
        try:
            await until(gateway_up, 15, "gateway started")
            await asyncio.gather(*(p.start() for p in phones))
            anna.call()
            await until(lambda: anna.talking, 8, "anna connects at once: there is room")
            eve.text("1 the stairs have collapsed and I am trapped")
            await until(lambda: view()["places_without_call"], 5, "eve only writes: place saved")
            for p in (wifi, ben, cara, dan):
                p.call()
                await until(lambda p=p: "182 Queued" in p.log, 5, f"{p.name} is held in line")
                await until(lambda p=p: "What is wrong?" in p.log, 5, f"{p.name} is asked")
            wifi.text("1 my wifi is down and I need it for work")
            cara.text("my husband has crushing pain in his chest")
            await until(lambda: view()["ai"]["answers_read"] >= 3, 30, "the live AI read all three")
            await until(lambda: "still in line" in ben.log, 10, "ben, who said nothing, is texted")
            wifi.die()
            print("  --  wifi's phone dies while waiting")
            anna.do("hangup")
            await until(lambda: cara.talking, 5, "cara called third and connects first: chest pain")
            eve.call()
            await until(lambda: "182 Queued" in eve.log, 5, "eve's call gets through and is held")
            cara.do("hangup")
            await until(
                lambda: eve.talking, 5, "eve called last and connects next: the text counted"
            )
            if "What is wrong?" in eve.log:
                raise SystemExit("FAILED: eve was asked although the text had said it")
            eve.do("hangup")
            await until(lambda: ben.talking, 9, "ben connects: the dead phone is passed over")
            ben.die()
            print("  --  ben's phone dies during the call")
            await until(lambda: dan.talking, 80, "dan gets the channel ben's phone never gave back")
            if view()["dropped_messages"]:
                raise SystemExit("FAILED: the gateway could not read some messages")
            print("All real-phone checks passed.")
            return 0
        finally:
            for p in phones:
                if hasattr(p, "process"):
                    p.die()
            for process in (gateway, callee):
                if process.returncode is None:
                    process.terminate()
                    await process.wait()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
