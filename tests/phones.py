"""Phones that place and take real SIP calls over UDP, for testing the gateway end to end.

Written separately from `lifeline.sip`, on purpose: they build and read messages their own way,
so a mistake in the server's SIP cannot be cancelled out by the same mistake here. They follow
RFC 3261 for what a phone must do: resend until heard, acknowledge, use the route it was given.
"""

from __future__ import annotations

import asyncio
import itertools
import random
import re

_ids = itertools.count(1)
RESEND = (0.0, 0.5, 1.0, 2.0, 4.0, 4.0, 4.0, 4.0, 4.0, 4.0)  # RFC 3261 timers E and G


def head(msg: str, name: str) -> list[str]:
    lines = msg.split("\r\n\r\n")[0].split("\r\n")[1:]
    return [v.strip() for n, _, v in (x.partition(":") for x in lines) if n.lower() == name.lower()]


def status(msg: str) -> int:
    m = re.match(r"SIP/2\.0 (\d+)", msg)
    return int(m.group(1)) if m else 0


def hop(uri: str) -> tuple[str, int]:
    m = re.search(r"@?(\d+\.\d+\.\d+\.\d+):(\d+)", uri)
    assert m, uri
    return m.group(1), int(m.group(2))


class Endpoint(asyncio.DatagramProtocol):
    def __init__(self, name: str, loss: float = 0.0, seed: int = 0) -> None:
        self.name = name
        self.loss = loss
        self.rng = random.Random(f"{name}{seed}")
        self.log: list[str] = []

    async def open(self) -> None:
        loop = asyncio.get_running_loop()
        self.t, _ = await loop.create_datagram_endpoint(lambda: self, local_addr=("127.0.0.1", 0))
        self.host, self.port = self.t.get_extra_info("sockname")

    def close(self) -> None:
        self.t.close()

    def lose_signal(self) -> None:
        """Nothing gets in or out, and nobody is told: a flat battery or no coverage."""
        self.usual_loss, self.loss = self.loss, 1.1

    def regain_signal(self) -> None:
        self.loss = self.usual_loss

    def send(self, text: str, to: tuple[str, int]) -> None:
        if self.rng.random() >= self.loss:
            self.t.sendto(text.encode(), to)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if self.rng.random() < self.loss:
            return
        msg = data.decode()
        self.log.append(msg)
        self.on(msg, addr)

    def on(self, msg: str, addr: tuple[str, int]) -> None:
        raise NotImplementedError

    def reply(self, req: str, line: str, to_tag: str = "", extra: str = "", body: str = "") -> str:
        to = head(req, "To")[0]
        if to_tag and ";tag=" not in to:
            to += f";tag={to_tag}"
        lines = [f"SIP/2.0 {line}"]
        lines += [f"Via: {v}" for v in head(req, "Via")]
        lines += [f"Record-Route: {v}" for v in head(req, "Record-Route")]
        lines += [f"From: {head(req, 'From')[0]}", f"To: {to}"]
        lines += [f"Call-ID: {head(req, 'Call-ID')[0]}", f"CSeq: {head(req, 'CSeq')[0]}"]
        return "\r\n".join(lines) + f"\r\n{extra}Content-Length: {len(body)}\r\n\r\n{body}"


class Phone(Endpoint):
    """Places calls through the gateway and answers its question."""

    def __init__(
        self,
        name: str,
        gateway: tuple[str, int],
        station: str = "cell-1",
        says: str | None = None,
        loss: float = 0.0,
    ) -> None:
        super().__init__(name, loss)
        self.gateway = gateway
        self.station = station
        self.says = says
        self.statuses: list[int] = []
        self.questions: list[str] = []
        self.connected = asyncio.Event()
        self.finished = asyncio.Event()
        self.asked = asyncio.Event()
        self.connected_at: float | None = None
        self.acks: set[str] = set()
        self.answers_checks = True
        self.checked = 0
        self.lifeline = "sip:lifeline@gateway"  # the number people can write to
        self.tag, self.call_id = "none", ""  # until the first call

    @property
    def uri(self) -> str:
        return f"sip:{self.name}@phones.example"

    def _request(self, method: str, uri: str, seq: int, **kw: str) -> str:
        lines = [
            f"{method} {uri} SIP/2.0",
            f"Via: SIP/2.0/UDP {self.host}:{self.port};branch={kw['branch']};rport",
            "Max-Forwards: 70",
            *[f"Route: {r}" for r in kw.get("routes", "").split("|") if r],
            f"From: <{self.uri}>;tag={self.tag}",
            f"To: {kw.get('to', f'<{uri}>')}",
            f"Call-ID: {kw.get('call_id', self.call_id)}",
            f"CSeq: {seq} {method}",
            f"Contact: <sip:{self.name}@{self.host}:{self.port}>",
            f"P-Access-Network-Info: 3GPP-E-UTRAN-FDD; utran-cell-id-3gpp={self.station}",
        ]
        body = kw.get("body", "")
        if body:
            lines.append("Content-Type: text/plain")
        lines.append(f"Content-Length: {len(body.encode())}")
        return "\r\n".join(lines) + "\r\n\r\n" + body

    def call(self, to: str = "sip:help@home.example") -> None:
        n = next(_ids)
        self.tag, self.call_id = f"p{n}", f"call-{n}@{self.name}"
        self.branch, self.to = f"z9hG4bKph{n}", to
        self.connected.clear()
        self.finished.clear()
        self.statuses = []
        self.invite = self._request("INVITE", to, 1, branch=self.branch)
        self._dial = asyncio.get_running_loop().create_task(self._until_heard())

    async def _until_heard(self) -> None:
        gap = 0.5
        while not self.statuses and gap < 32:
            self.send(self.invite, self.gateway)
            await asyncio.sleep(gap)
            gap *= 2

    def hang_up(self) -> None:
        """Before the call connects: CANCEL. After: BYE along the route it was given."""
        if not self.connected.is_set():
            self._repeat(self._request("CANCEL", self.to, 1, branch=self.branch), self.gateway)
            return
        self._bye = self._request(
            "BYE",
            self.remote,
            2,
            branch=f"z9hG4bKbye{next(_ids)}",
            to=self.to_header,
            routes="|".join(self.routes),
        )
        self._repeat(self._bye, hop(self.routes[0]))

    def _repeat(self, msg: str, to: tuple[str, int]) -> None:
        async def go() -> None:
            for gap in RESEND:
                await asyncio.sleep(gap)
                if self.finished.is_set():
                    return
                self.send(msg, to)

        self._rep = asyncio.get_running_loop().create_task(go())

    def tell(self, text: str) -> None:
        """Answer the question: an ordinary text to the number it came from."""
        n = next(_ids)
        msg = self._request(
            "MESSAGE",
            self.lifeline,
            1,
            branch=f"z9hG4bKm{n}",
            call_id=f"msg-{n}",
            body=text,
        )
        self.told = msg

        async def go() -> None:
            for gap in RESEND:
                await asyncio.sleep(gap)
                if any(status(m) == 200 and f"msg-{n}" in m for m in self.log):
                    return
                self.send(msg, self.gateway)

        self._tell = asyncio.get_running_loop().create_task(go())

    def on(self, msg: str, addr: tuple[str, int]) -> None:
        if msg.startswith("MESSAGE "):
            self.send(self.reply(msg, "200 OK", "m"), addr)
            if (cid := head(msg, "Call-ID")[0]) not in self.acks:
                self.acks.add(cid)
                self.questions.append(msg.split("\r\n\r\n", 1)[1])
                self.lifeline = re.search(r"<(.*?)>", head(msg, "From")[0]).group(1)  # type: ignore[union-attr]
                self.asked.set()
                if self.says is not None:
                    self.tell(self.says)
                    self.says = None
            return
        if msg.startswith("OPTIONS "):
            self.checked += 1
            if self.answers_checks:
                self.send(self.reply(msg, "200 OK", "o"), addr)
            return
        if msg.startswith("BYE "):
            self.send(self.reply(msg, "200 OK"), addr)
            self.finished.set()
            return
        if head(msg, "Call-ID")[0] != self.call_id:
            return
        seq = head(msg, "CSeq")[0]
        if seq.endswith("BYE"):
            self.finished.set()
        if not seq.endswith("INVITE"):
            return
        code = status(msg)
        self.statuses.append(code)
        if 200 <= code < 300:
            self.remote = re.search(r"<(.*?)>", head(msg, "Contact")[0]).group(1)  # type: ignore[union-attr]
            self.routes = head(msg, "Record-Route")[::-1]
            self.to_header = head(msg, "To")[0]
            ack = self._request(
                "ACK",
                self.remote,
                1,
                branch=f"z9hG4bKack{next(_ids)}",
                to=self.to_header,
                routes="|".join(self.routes),
            )
            self.send(ack, hop(self.routes[0]))
            if not self.connected.is_set():
                self.connected_at = asyncio.get_running_loop().time()
                self.connected.set()
        elif code >= 300:
            ack = self._request("ACK", self.to, 1, branch=self.branch, to=head(msg, "To")[0])
            self.send(ack, self.gateway)
            self.finished.set()


class Network(Endpoint):
    """Everything behind the gateway: rings, answers, and can be busy."""

    def __init__(self, loss: float = 0.0, answer: str = "200 OK", ring: float = 0.0) -> None:
        super().__init__("network", loss)
        self.answer = answer
        self.ring = ring
        self.invites: list[str] = []  # Call-IDs in the order they arrived
        self.live: set[str] = set()
        self.peak = 0
        self.other: list[str] = []
        self.acked: set[str] = set()
        self.dialogs: dict[str, tuple[str, tuple[str, int]]] = {}

    def on(self, msg: str, addr: tuple[str, int]) -> None:
        cid = head(msg, "Call-ID")[0]
        method = msg.split(" ", 1)[0]
        if method == "INVITE":
            if cid not in self.invites:
                self.invites.append(cid)
                self.dialogs[cid] = (msg, addr)
                asyncio.get_running_loop().create_task(self._take(cid, msg, addr))
        elif method == "ACK":
            self.acked.add(cid)
        elif method == "BYE":
            self.live.discard(cid)
            self.send(self.reply(msg, "200 OK"), addr)
        elif method == "CANCEL":
            self.send(self.reply(msg, "200 OK", "c"), addr)
            if cid not in self.acked and cid not in self.live:
                self._final(cid, "487 Request Terminated")
        elif not method.startswith("SIP/2.0"):
            self.other.append(msg)
            self.send(self.reply(msg, "200 OK", "o"), addr)

    async def _take(self, cid: str, msg: str, addr: tuple[str, int]) -> None:
        self.send(self.reply(msg, "180 Ringing", "net"), addr)
        await asyncio.sleep(self.ring)
        if cid in self.acked or any(
            m.startswith("CANCEL") and head(m, "Call-ID")[0] == cid for m in self.log
        ):
            return
        if self.answer.startswith("2"):
            self.live.add(cid)
            self.peak = max(self.peak, len(self.live))
        self._final(cid, self.answer)

    def _final(self, cid: str, line: str) -> None:
        msg, addr = self.dialogs[cid]
        contact = f"Contact: <sip:help@{self.host}:{self.port}>\r\n"

        async def go() -> None:
            for gap in RESEND:
                await asyncio.sleep(gap)
                if cid in self.acked:
                    return
                self.send(self.reply(msg, line, "net", contact), addr)

        asyncio.get_running_loop().create_task(go())

    def hang_up(self, cid: str) -> None:
        """The person called ends the call."""
        msg, _ = self.dialogs[cid]
        routes = head(msg, "Record-Route")
        target = re.search(r"<(.*?)>", head(msg, "Contact")[0]).group(1)  # type: ignore[union-attr]
        bye = "\r\n".join(
            [
                f"BYE {target} SIP/2.0",
                f"Via: SIP/2.0/UDP {self.host}:{self.port};branch=z9hG4bKnb{next(_ids)}",
                "Max-Forwards: 70",
                *[f"Route: {r}" for r in routes],
                f"From: {head(msg, 'To')[0]};tag=net",
                f"To: {head(msg, 'From')[0]}",
                f"Call-ID: {cid}",
                "CSeq: 1 BYE",
                "Content-Length: 0",
            ]
        )
        self.live.discard(cid)
        self.send(bye + "\r\n\r\n", hop(routes[0]))
