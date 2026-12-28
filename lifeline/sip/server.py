"""Lifeline in the call path: a stateful SIP proxy (RFC 3261) whose calls wait in line.

It sits between the phones' access network and the operator's next SIP server:

    phone ──INVITE──► Lifeline ──INVITE──► next hop ──► the person being called

* A new call becomes a request to the line (`lifeline.line`). If it has to wait, the phone is
  told `182 Queued` and keeps calling: the call is neither refused nor answered.
* The question goes to the phone as a SIP MESSAGE, which is how texts travel on 4G and 5G. Any
  phone that can receive a text can answer.
* When the line decides, the same INVITE goes on to the next hop, and from there this is an
  ordinary proxied call. Voice never passes through Lifeline.
* The channel is freed when the call ends, fails or is cancelled, or when the phone goes silent
  (flat battery, no signal), which no message announces.

Everything that is not a new call or an answer (registration, texts to others, calls already in
progress) passes through untouched. Calls coming from the next hop towards a phone also pass
through: they are not queued.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import re
import secrets
import socket
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from lifeline.line.core import EMERGENCY, SHARED, Ask, Decision, Line, Read
from lifeline.line.store import Talk
from lifeline.sip.message import (
    Message,
    SipError,
    address,
    identity,
    is_number,
    param,
    parse,
    position,
    uri_in,
    user,
)

log = logging.getLogger("lifeline.sip")

Addr = tuple[str, int]
T1 = 0.5  # RFC 3261 round-trip estimate; retransmissions double from here
T2 = 4.0
GIVE_UP = 64 * T1  # no answer at all from the other side
RING_S = 180.0  # longest a call may ring (timer C)
STILL_WAITING_S = 60.0  # repeat 182 so the phone and any proxy keep the call open
# How long a phone has to respond when its turn comes. An idle phone may listen only every
# 2.56 s, so a shorter wait would pass over phones that are in order.
TURN_CHECK_S = 5.0
CHECK_S = 20.0  # how often a phone in a call is checked
CHECK_WAIT_S = 10.0  # how long it has to respond
CHECKS_MISSED = 3  # in a row, before a call is taken to be over
SILENT_CHECK_S = 7.0  # how often a phone that was silent on its turn is tried again
UNREACHED = frozenset({0, 408, 504})  # nothing came back, or a proxy says so for the phone
MAGIC = "z9hG4bK"
OURS = MAGIC + "-ll-"
EMERGENCY_NUMBERS = frozenset({"112", "911", "999"})
# RFC 3312: the phone's side of the connection is reserved already, before the call was allowed on
RESERVED = re.compile(rb"^a=curr:qos\s+local\s+(?:send|recv|sendrecv)\s*$", re.M | re.I)
STATION = re.compile(r"(?:utran-cell-id|cgi|ncgi|nrcgi)-3gpp\s*=\s*\"?([\w-]+)", re.I)
MAX_CALLS_EACH = 3  # calls one caller may have open at once
MAX_CALLS = 50_000  # calls held at once; beyond it only emergency numbers are taken
# The network wants the same call again with something added: a login, another session timer.
ASKS_AGAIN = frozenset({401, 407, 420, 422, 494})
AGAIN_S = 5.0  # how long the channel is kept for that
MAX_AGAIN = 3
NO_ROOM = 503
BUSY = 486  # from a person this ends the call; from an emergency centre it means that it is full
RECEIVE_BUFFER = 4 << 20  # a surge must not overflow the socket while Python is busy
STEADY = time.time() - time.monotonic()


def steady() -> float:
    """The time of day at start plus the time that has passed since. Setting the system clock
    while calls are running must not end them or cost anyone their place."""
    return STEADY + time.monotonic()


@dataclass
class Leg:
    """One call passing through."""

    id: str
    key: str  # the phone's transaction
    invite: Message
    phone: Addr
    tag: str  # our To tag for responses we create ourselves
    branch: str  # ours, towards the next hop
    caller: str
    last: bytes = b""  # latest response sent to the phone
    last_said: int = 0  # its code, if it was ours
    state: str = "waiting"  # waiting -> (checking ->) calling -> up | again | failed
    responds: bool = False  # the phone has answered a request of ours, so silence means something
    told_t: float = 0.0  # when the phone was last told that it is still in line
    reserved: bool = False  # it holds radio resources while it waits, which defeats the purpose
    checked_t: float = 0.0
    missed: int = 0  # checks in a row without a response
    heard: bool = False  # the next hop has responded
    cancelled: bool = False
    cancel_sent: bool = False
    cancel_heard: bool = False
    failed_to_phone: bool = False  # a final failure is being resent until acknowledged
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    done_t: float | None = None
    again: int = 0  # times the network has asked for this call again


class Server(asyncio.DatagramProtocol):
    def __init__(
        self,
        line: Line,
        next_hop: Addr,
        host: str,
        port: int,
        domain: str = "",
        trust_identity: bool = False,
        emergency_numbers: frozenset[str] = EMERGENCY_NUMBERS,
        max_call_s: float = 4 * 3600.0,
        on_read: Callable[[Read], None] | None = None,
        on_up: Callable[[Leg], None] | None = None,
        on_over: Callable[[Leg], None] | None = None,
        clock: Callable[[], float] = steady,
        max_calls: int = MAX_CALLS,
        learn_channels: bool = True,
    ) -> None:
        self.line = line
        self.next_hop = next_hop
        self.host, self.port = host, port
        self.me = f"sip:lifeline@{domain or f'{host}:{port}'}"
        self.trust_identity = trust_identity
        self.emergency_numbers = emergency_numbers
        self.max_call_s = max_call_s
        self.on_read = on_read
        self.on_up = on_up
        self.on_over = on_over
        self.clock = clock
        self.max_calls = max_calls
        self.learn_channels = learn_channels
        self.legs: dict[str, Leg] = {}  # by the phone's transaction
        self.by_id: dict[str, Leg] = {}
        self.by_branch: dict[str, Leg] = {}
        self.by_call_id: dict[str, list[Leg]] = {}  # several, if the call was placed again
        self.given_up: dict[str, float] = {}  # branches of attempts nobody answered in time
        self.asking: dict[str, asyncio.Future[int]] = {}  # our requests to phones
        self.seen: dict[str, tuple[float, bytes]] = {}  # answers already acknowledged
        self.dropped = 0
        self.errors = 0
        self.turned_away = 0
        self.no_answer_since: float | None = None  # the next hop has been silent since then
        self.transport: asyncio.DatagramTransport | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self.reserved_early = 0

    # ------------------------------------------------------------------ transport

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, asyncio.DatagramTransport)
        self.transport = transport
        sock = transport.get_extra_info("socket")
        if sock is not None:
            with contextlib.suppress(OSError):  # the system may allow less
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER)

    def datagram_received(self, data: bytes, addr: Addr) -> None:
        if not data.strip():
            return  # keep-alive
        try:
            msg = parse(data)
            if msg.is_request:
                self._request(msg, (addr[0], addr[1]))
            else:
                self._response(msg)
        except SipError as e:
            self.dropped += 1
            log.debug("dropped message from %s: %s", addr, e)
        except Exception:  # a fault in one message must not reach the other calls
            self.errors += 1
            if self.errors <= 20 or self.errors % 1000 == 0:
                log.exception("could not handle a message from %s", addr)

    def _send(self, data: bytes, addr: Addr) -> None:
        if self.transport is not None and not self.transport.is_closing():
            self.transport.sendto(data, addr)

    def _spawn(self, coro: Coroutine[Any, Any, Any], leg: Leg | None = None) -> None:
        task: asyncio.Task[Any] = asyncio.get_running_loop().create_task(coro)
        owner = leg.tasks if leg else self._tasks
        owner.add(task)
        task.add_done_callback(owner.discard)

    async def _resend(self, data: bytes, addr: Addr, until: Callable[[], bool]) -> bool:
        """Send until acknowledged, doubling the gap. False if nothing came back in time."""
        gap, spent = T1, 0.0
        while spent < GIVE_UP:
            self._send(data, addr)
            await asyncio.sleep(gap)
            if until():
                return True
            spent += gap
            gap = min(2 * gap, T2)
        return False

    async def run(self) -> None:
        """Once a second: follow-up texts, keep-alives, checks and clean-up."""
        loop = asyncio.get_running_loop()
        due = loop.time()
        while True:
            # On a fixed beat: waiting a second after the work is done would make every timer
            # late by the time the work takes, which grows with the number of calls.
            due = max(due + 1.0, loop.time())
            await asyncio.sleep(due - loop.time())
            try:
                self._every_second(self.clock())
            except Exception:  # one bad call must not stop this for everyone else
                log.exception("routine work failed; trying again in a second")

    def _every_second(self, now: float) -> None:
        self.apply(self.line.tick(now))
        self._audit(now)
        for leg in list(self.by_id.values()):
            call = self.line.calls.get(leg.id)
            if leg.state == "waiting" and now - leg.told_t >= STILL_WAITING_S:
                leg.told_t = now
                self._send(leg.last, leg.phone)
            if leg.state == "waiting" and call and call.silent_since is not None:
                if now - call.silent_since > self.line.place:
                    self._fail(leg, 408, "Request Timeout")
                elif now - leg.checked_t >= SILENT_CHECK_S:
                    leg.checked_t = now
                    self._spawn(self._try_again(leg), leg)
            elif leg.state == "up" and call and call.connected is not None:
                if now - call.connected > self.max_call_s:
                    log.warning("%s exceeded the longest call allowed; channel freed", leg.id)
                    self._over(leg, completed=True)
                elif now - leg.checked_t >= CHECK_S:
                    leg.checked_t = now
                    self._spawn(self._check_call(leg), leg)
            elif leg.state == "again" and leg.done_t and now - leg.done_t > AGAIN_S:
                leg.state = "failed"  # it did not come: the channel goes to the next caller
                self.apply(self.line.end(leg.id, now, completed=False))
            elif leg.done_t is not None and now - leg.done_t > GIVE_UP:
                self._drop(leg)
        self.seen = {k: v for k, v in self.seen.items() if now - v[0] < GIVE_UP}
        self.given_up = {k: t for k, t in self.given_up.items() if now - t < GIVE_UP}

    def _audit(self, now: float) -> None:
        """Every channel in use must belong to a call that is still here. Whatever went wrong,
        a lost channel is found within a second instead of staying lost."""
        using = ("checking", "calling", "up", "again")
        for calls in list(self.line.in_use.values()):
            for i in list(calls):
                leg = self.by_id.get(i)
                if leg is None or leg.state not in using:
                    log.error("%s held a channel without a call; freed", i)
                    self.apply(self.line.end(i, now, completed=False))

    # ------------------------------------------------------------------ carrying out decisions

    def apply(self, decisions: list[Decision]) -> None:
        for d in decisions:
            try:
                self._carry_out(d)
            except Exception:  # the other decisions belong to other callers
                self.errors += 1
                log.exception("could not carry out %s", type(d).__name__)

    def _carry_out(self, d: Decision) -> None:
        if isinstance(d, Read):
            if self.on_read:
                self.on_read(d)
            return
        leg = self.by_id.get(d.call)
        if leg is None:
            return
        if isinstance(d, Ask):
            self._spawn(self._ask(leg, d.message))
        elif leg.last_said == 182 and leg.responds:
            leg.state = "checking"
            self._spawn(self._check_turn(leg), leg)
        else:
            self._connect(leg)

    def _connect(self, leg: Leg) -> None:
        """Let the call through: the phone's own INVITE goes on, one hop further."""
        leg.state = "calling"
        out = self._forwarded(leg.invite, leg.branch)
        out.push("Record-Route", f"<sip:{self.host}:{self.port};lr>")
        out.push("Via", self._via(leg.branch))
        self._spawn(self._dial(leg, out.encode()), leg)

    async def _dial(self, leg: Leg, data: bytes) -> None:
        branch = leg.branch
        # A refused call is sent again later as a new attempt; this one must then stop, or the
        # network could connect a call that nobody keeps track of.
        settled = lambda: leg.heard or leg.branch != branch  # noqa: E731
        if not await self._resend(data, self.next_hop, settled):
            if leg.state == "calling" and leg.branch == branch:
                if self.line.active:
                    self._not_taken(leg)
                else:  # switched off: there is no line to go back to
                    self._fail(leg, 408, "Request Timeout")
            return
        await asyncio.sleep(RING_S)
        if leg.state == "calling" and leg.branch == branch:
            self._cancel_onward(leg)
            self._fail(leg, 408, "Request Timeout")

    def _not_taken(self, leg: Leg, refused: bool = False) -> None:
        """The next hop is silent or has no room. That is not the caller's doing: they stay in
        line, and the channel goes to whoever is most urgent now, which may be them again."""
        now = self.clock()
        if leg.cancelled:
            self._fail(leg, 487, "Request Terminated")
            return
        if not refused and self.no_answer_since is None:
            self.no_answer_since = now
            log.error("the next hop does not answer; calls stay in line and are tried again")
        self.by_branch.pop(leg.branch, None)
        self.given_up[leg.branch] = now
        leg.branch = OURS + secrets.token_hex(12)
        self.by_branch[leg.branch] = leg
        leg.state, leg.heard = "waiting", False
        self._say(leg, 182, "Queued")
        leg.told_t = now
        self.apply(self.line.back(leg.id, now, refused))

    async def _check_turn(self, leg: Leg) -> None:
        """Do not spend a free channel on a phone that has gone: whoever is next needs it."""
        there = await self._there(leg, TURN_CHECK_S)
        if leg.state != "checking":
            return  # hung up meanwhile
        if there:
            self._connect(leg)
            return
        log.info("%s: phone silent on its turn; place kept", leg.id)
        leg.state = "waiting"
        leg.checked_t = self.clock()
        self.apply(self.line.silent(leg.id, leg.checked_t))

    async def _try_again(self, leg: Leg) -> None:
        if await self._there(leg, TURN_CHECK_S) and leg.state == "waiting":
            self.apply(self.line.heard(leg.id, self.clock()))

    async def _check_call(self, leg: Leg) -> None:
        """A phone that dies in a call sends no BYE. Its channel must not be lost with it."""
        leg.missed = 0 if await self._there(leg, CHECK_WAIT_S) else leg.missed + 1
        leg.checked_t = self.clock() if not leg.missed else 0.0  # look again at once
        if leg.missed >= CHECKS_MISSED and leg.responds and leg.state == "up":
            log.info("%s: phone gone during the call; channel freed, place kept", leg.id)
            self._over(leg, completed=False)

    async def _there(self, leg: Leg, within: float) -> bool:
        """Any response at all, even a refusal, proves that the phone is there."""
        if await self._to_phone(leg, "OPTIONS", within=within) in UNREACHED:
            return False
        leg.responds = True
        return True

    async def _ask(self, leg: Leg, text: str) -> None:
        if await self._to_phone(leg, "MESSAGE", text) in UNREACHED:
            log.info("%s: question not delivered", leg.id)
        else:
            leg.responds = True

    async def _to_phone(
        self, leg: Leg, method: str, text: str = "", within: float = GIVE_UP
    ) -> int:
        """Send the phone a request of our own. Returns its response code, or 0 for silence."""
        contact = leg.invite.get("contact")
        target = uri_in(contact) if contact else uri_in(leg.invite.get("from"))
        branch = OURS + secrets.token_hex(12)
        msg = Message(
            f"{method} {target} SIP/2.0",
            [
                ("Via", self._via(branch)),
                ("Max-Forwards", "70"),
                ("From", f'"Lifeline" <{self.me}>;tag={secrets.token_hex(6)}'),
                ("To", f"<{uri_in(leg.invite.get('from'))}>"),
                ("Call-ID", secrets.token_hex(16)),
                ("CSeq", f"1 {method}"),
                # the way the call came: an operator's proxy drops what has no route through it
                *[("Route", r) for r in leg.invite.get_all("record-route")],
                *([("Content-Type", "text/plain;charset=UTF-8")] if text else []),
            ],
            text.encode(),
        )
        loop = asyncio.get_running_loop()
        answer = self.asking[branch] = loop.create_future()
        end, gap = loop.time() + within, T1
        try:
            while (left := end - loop.time()) > 0:
                self._send(msg.encode(), leg.phone)
                await asyncio.wait({answer}, timeout=min(gap, left))
                if answer.done():
                    return answer.result()
                gap = min(2 * gap, T2)
            return 0
        finally:
            del self.asking[branch]

    # ------------------------------------------------------------------ requests

    def _request(self, msg: Message, addr: Addr) -> None:
        if msg.method != msg.cseq[1]:
            raise SipError("method and CSeq differ")
        from_core = addr == self.next_hop
        key = self._key(msg)
        if msg.method == "INVITE" and not param(msg.get("to"), "tag") and not from_core:
            leg = self.legs.get(key)
            if leg is not None:
                if leg.last:
                    self._send(leg.last, addr)  # our response was lost
                return
            self._new_call(msg, addr, key)
        elif msg.method == "CANCEL" and key in self.legs:
            self._cancel(self.legs[key], msg, addr)
        elif msg.method == "ACK" and key in self.legs:
            leg = self.legs[key]
            leg.failed_to_phone = False  # the phone has our final failure
        elif msg.method == "MESSAGE" and user(msg.uri) == "lifeline" and not from_core:
            self._answer(msg, addr, key)
        elif msg.method == "OPTIONS" and user(msg.uri) == "lifeline":
            self._note_source(msg, addr)  # is Lifeline there? The proxy before it wants to know
            self._send(self._reply(msg, 200, "OK").encode(), addr)
        else:
            if msg.method == "BYE":
                for leg in list(self.by_call_id.get(msg.call_id, ())):
                    if self._same_people(leg, msg):
                        self._over(leg, completed=True)
            self._pass_on(msg, addr)

    def _new_call(self, msg: Message, addr: Addr, key: str) -> None:
        self._note_source(msg, addr)
        if msg.get("max-forwards") == "0":
            self._send(self._reply(msg, 483, "Too Many Hops").encode(), addr)
            return
        now = self.clock()
        caller = self.caller_of(msg, addr)
        emergency = self.is_emergency(msg)
        before = self._asked_again(msg, caller)
        if before is None:
            if self.line.open_calls(caller) >= MAX_CALLS_EACH and not emergency:
                self._send(self._reply(msg, 486, "Busy Here").encode(), addr)
                return
            if len(self.by_id) >= self.max_calls * (2 if emergency else 1):
                self.turned_away += 1
                full = self._reply(msg, 503, "Service Unavailable")
                full.set("Retry-After", "30")
                self._send(full.encode(), addr)
                return
        leg = Leg(
            id=secrets.token_hex(8),
            key=key,
            invite=msg,
            phone=addr,
            tag=secrets.token_hex(6),
            branch=OURS + secrets.token_hex(12),
            caller=caller,
        )
        self._keep(leg)
        self._say(leg, 100, "Trying")
        if before is not None and self.line.replace(before.id, leg.id, now):
            before.state = "failed"
            leg.again, leg.responds = before.again, before.responds
            self._connect(leg)
            return
        station, cell = self.station_of(msg)
        decisions = self.line.request(leg.id, caller, station, now, emergency, cell, position(msg))
        if self.line.calls[leg.id].state == "waiting":
            self._say(leg, 182, "Queued")
            leg.told_t = now
            if RESERVED.search(msg.body):
                leg.reserved = True
                self.reserved_early += 1
                if self.reserved_early == 1:
                    log.warning(
                        "calls arrive with radio resources already reserved, so holding them "
                        "frees nothing: let Lifeline see the call before the reservation"
                    )
        self.apply(decisions)

    def _keep(self, leg: Leg) -> None:
        self.legs[leg.key] = self.by_id[leg.id] = self.by_branch[leg.branch] = leg
        self.by_call_id.setdefault(leg.invite.call_id, []).append(leg)

    def _asked_again(self, msg: Message, caller: str) -> Leg | None:
        """The call that the network has just asked this phone to place again, if any."""
        tag = param(msg.get("from"), "tag")
        for leg in self.by_call_id.get(msg.call_id, ()):
            same = leg.caller == caller and param(leg.invite.get("from"), "tag") == tag
            if leg.state == "again" and same:
                return leg
        return None

    def resume(self, t: Talk) -> None:
        """Take back a call that was in progress before a restart: its end frees the channel."""
        invite = parse(t.invite)
        key, tag = self._key(invite), secrets.token_hex(6)
        leg = Leg(t.id, key, invite, (t.host, t.port), tag, t.branch, t.caller)
        leg.state, leg.responds, leg.heard = "up", bool(t.responds), True
        leg.checked_t = self.clock()
        self._keep(leg)
        self.line.resume(t.id, t.caller, t.station, t.connected)

    def _cancel(self, leg: Leg, msg: Message, addr: Addr) -> None:
        """The caller hung up before being connected."""
        self._send(self._reply(msg, 200, "OK", leg.tag).encode(), addr)
        if leg.state in ("waiting", "checking"):
            self._fail(leg, 487, "Request Terminated")
        elif leg.state == "calling" and not leg.cancelled:
            leg.cancelled = True
            if leg.heard:
                self._cancel_onward(leg)  # otherwise as soon as the next hop responds

    def _answer(self, msg: Message, addr: Addr, key: str) -> None:
        """A caller tells Lifeline what is wrong, with or without a call in line."""
        if key in self.seen:
            self._send(self.seen[key][1], addr)
            return
        if msg.body and not msg.get("content-type").lower().startswith("text/plain"):
            refusal = self._reply(msg, 415, "Unsupported Media Type")
            refusal.set("Accept", "text/plain")
            self._send(refusal.encode(), addr)
            return
        self._note_source(msg, addr)
        now = self.clock()
        caller = self.caller_of(msg, addr)
        full = caller not in self.line.callers and len(self.line.callers) >= self.max_calls
        self.turned_away += full
        if full or self.line.too_many(caller, now):  # the phone shows: text not delivered
            self._send(self._reply(msg, 503, "Service Unavailable").encode(), addr)
            return
        ok = self._reply(msg, 200, "OK").encode()
        self.seen[key] = (now, ok)
        self._send(ok, addr)
        self.apply(self.line.answer(caller, msg.body.decode(errors="replace"), now))

    def _pass_on(self, msg: Message, addr: Addr) -> None:
        """An ordinary proxy hop for everything Lifeline does not handle."""
        if msg.get("max-forwards") == "0":
            if msg.method != "ACK":
                self._send(self._reply(msg, 483, "Too Many Hops").encode(), addr)
            return
        self._note_source(msg, addr)
        # stateless: the same request always gets the same branch, so retransmissions match
        digest = hashlib.sha256((self._key(msg) + msg.method).encode()).hexdigest()[:24]
        out = self._forwarded(msg, OURS + digest)
        route = out.get("route")
        in_dialog = bool(param(msg.get("to"), "tag"))
        dest = address(uri_in(route)) if route else None
        if dest is None and (in_dialog or addr == self.next_hop):
            dest = address(msg.uri)
        if dest is None:
            dest = self.next_hop
        if dest == (self.host, self.port):
            return  # would loop
        out.push("Via", self._via(OURS + digest))
        self._send(out.encode(), dest)

    # ------------------------------------------------------------------ responses

    def _response(self, msg: Message) -> None:
        branch = param(msg.get("via"), "branch")
        if branch in self.asking:
            if msg.status >= 200 and not self.asking[branch].done():
                self.asking[branch].set_result(msg.status)
            return
        leg = self.by_branch.get(branch)
        if leg is None:
            if branch in self.given_up:
                return  # far too late: this call is in line again or has been placed again
            if branch.startswith(OURS):  # something we passed on
                msg.remove_first("via")
                self._to_via(msg)
            return
        if msg.method == "CANCEL":
            leg.cancel_heard = True
            return
        if msg.method != "INVITE":
            return
        self._call_response(leg, msg)

    def _call_response(self, leg: Leg, msg: Message) -> None:
        leg.heard = True
        code = msg.status
        if self.no_answer_since is not None:
            self.no_answer_since = None
            log.warning("the next hop answers again")
        if code >= 300:
            self._ack_onward(leg, msg)
        if leg.state == "failed":
            return  # already told the phone
        if leg.cancelled and code < 200:
            self._cancel_onward(leg)
        if code == 100:
            return
        learn = self.learn_channels and self.line.active
        call = self.line.calls.get(leg.id)
        busy = code == BUSY and call is not None and call.station == EMERGENCY
        if (code == NO_ROOM or busy) and learn and leg.state == "calling":
            self._not_taken(leg, refused=True)
            return
        msg.remove_first("via")
        leg.last = msg.encode()
        if code < 300:
            if learn:
                self.apply(self.line.taken(leg.id, self.clock()))
            self._send(leg.last, leg.phone)
            if code >= 200 and leg.state != "up":
                leg.state, leg.checked_t = "up", self.clock()
                if self.on_up:
                    self.on_up(leg)
            return
        if code in ASKS_AGAIN and leg.state == "calling" and leg.again < MAX_AGAIN:
            leg.state, leg.done_t, leg.again = "again", self.clock(), leg.again + 1
        else:
            self._finish(leg)
        leg.failed_to_phone = True
        self._spawn(self._resend(leg.last, leg.phone, lambda: not leg.failed_to_phone))

    # ------------------------------------------------------------------ ending calls

    def _fail(self, leg: Leg, code: int, reason: str) -> None:
        """End a call that was never connected."""
        leg.last = self._reply(leg.invite, code, reason, leg.tag).encode()
        self._finish(leg)
        leg.failed_to_phone = True
        self._spawn(self._resend(leg.last, leg.phone, lambda: not leg.failed_to_phone))

    def _finish(self, leg: Leg) -> None:
        was = leg.state
        leg.state = "failed"
        leg.done_t = self.clock()
        if was == "waiting":
            self.apply(self.line.leave(leg.id, leg.done_t))
        else:
            self.apply(self.line.end(leg.id, leg.done_t, completed=False))

    def _over(self, leg: Leg, completed: bool) -> None:
        if leg.state == "up":
            leg.state = "failed"
            leg.done_t = self.clock()
            self.apply(self.line.end(leg.id, leg.done_t, completed))
            if self.on_over:
                self.on_over(leg)

    def _drop(self, leg: Leg) -> None:
        for t in list(leg.tasks):
            t.cancel()
        for table, k in ((self.legs, leg.key), (self.by_id, leg.id), (self.by_branch, leg.branch)):
            if table.get(k) is leg:
                del table[k]
        same = self.by_call_id.get(leg.invite.call_id, [])
        if leg in same:
            same.remove(leg)
        if not same:
            self.by_call_id.pop(leg.invite.call_id, None)

    def _cancel_onward(self, leg: Leg) -> None:
        if leg.cancel_sent:
            return
        leg.cancel_sent = True
        cancel = self._same_transaction(leg, "CANCEL").encode()
        self._spawn(self._resend(cancel, self.next_hop, lambda: leg.cancel_heard), leg)

    def _ack_onward(self, leg: Leg, response: Message) -> None:
        ack = self._same_transaction(leg, "ACK")
        ack.set("To", response.get("to"))
        self._send(ack.encode(), self.next_hop)

    def _same_transaction(self, leg: Leg, method: str) -> Message:
        keep = ("from", "to", "call-id", "route")
        sent = self._forwarded(leg.invite, leg.branch)
        number = leg.invite.cseq[0]
        return Message(
            f"{method} {leg.invite.uri} SIP/2.0",
            [
                ("Via", self._via(leg.branch)),
                ("Max-Forwards", "70"),
                *[(n, v) for n, v in sent.headers if n.lower() in keep],
                ("CSeq", f"{number} {method}"),
            ],
        )

    # ------------------------------------------------------------------ who, where

    def caller_of(self, msg: Message, addr: Addr) -> str:
        """The identity the operator asserts for this phone, if the peer is trusted to do so.
        Otherwise the name the phone gives, tied to the address it calls from: a stranger who
        uses the same name is someone else, and can neither answer nor call in their place."""
        if self.trust_identity:
            return identity(msg.get("p-asserted-identity") or msg.get("from"))
        return f"{identity(msg.get('from'))}|{addr[0]}"

    def station_of(self, msg: Message) -> tuple[str, str]:
        """The station the phone is on, from P-Access-Network-Info, which 4G and 5G phones and
        networks add to every request. What the network added counts before what the phone says.
        Without a trusted network, a cell that the operator has not listed may be invented: its
        calls share one station, and the name is only noted. Cells on the operator's map may
        share a line, for example behind one damaged link."""
        found = msg.get_all("p-access-network-info")
        for value in sorted(found, key=lambda v: "network-provided" not in v.lower()):
            if m := STATION.search(value):
                return self.line_of(m.group(1)), m.group(1)
        return SHARED, ""

    def line_of(self, cell: str) -> str:
        if (map_ := self.line.distances) and (line := map_.station(cell)):
            return line
        if cell == EMERGENCY:  # reached by dialling the number, not by naming the station
            return SHARED
        return cell if self.trust_identity or cell in self.line.channels else SHARED

    def is_emergency(self, msg: Message) -> bool:
        return msg.uri.lower().startswith("urn:service:sos") or (
            user(msg.uri) in self.emergency_numbers
        )

    # ------------------------------------------------------------------ building messages

    def _via(self, branch: str) -> str:
        return f"SIP/2.0/UDP {self.host}:{self.port};branch={branch};rport"

    @staticmethod
    def _key(msg: Message) -> str:
        """Identifies the phone's transaction. ACK and CANCEL carry their INVITE's branch."""
        via = msg.get("via")
        branch = param(via, "branch")
        sent_by = via.split(";")[0].split()[-1].lower()
        if not branch.startswith(MAGIC):  # pre-RFC 3261 phones reuse branches
            branch = f"{msg.call_id}|{msg.cseq[0]}|{param(msg.get('from'), 'tag')}"
        kind = "INVITE" if msg.method in ("ACK", "CANCEL") else msg.method
        return f"{sent_by}|{branch}|{kind}"

    @staticmethod
    def _note_source(msg: Message, addr: Addr) -> None:
        """Record where the request really came from, so responses get through NAT."""
        via = msg.get("via")
        via = re.sub(r";\s*(received|rport)(=[^;]*)?", "", via, flags=re.I)
        msg.set("Via", f"{via};received={addr[0]};rport={addr[1]}")

    def _forwarded(self, msg: Message, branch: str) -> Message:
        out = msg.copy()
        route = out.get("route")
        if route and address(uri_in(route)) == (self.host, self.port):
            out.remove_first("route")
        hops = out.get("max-forwards")
        out.set("Max-Forwards", str(int(hops) - 1) if is_number(hops) else "70")
        return out

    def _reply(self, msg: Message, code: int, reason: str, tag: str = "") -> Message:
        to = msg.get("to")
        if tag and not param(to, "tag"):
            to = f"{to};tag={tag}"
        elif code > 100 and not param(to, "tag"):
            to = f"{to};tag={secrets.token_hex(6)}"
        return Message(
            f"SIP/2.0 {code} {reason}",
            [
                *[("Via", v) for v in msg.get_all("via")],
                ("From", msg.get("from")),
                ("To", to),
                ("Call-ID", msg.call_id),
                ("CSeq", msg.get("cseq")),
            ],
        )

    def _say(self, leg: Leg, code: int, reason: str) -> None:
        reply = self._reply(leg.invite, code, reason, leg.tag if code > 100 else "")
        leg.last, leg.last_said = reply.encode(), code
        self._send(leg.last, leg.phone)

    def _to_via(self, msg: Message) -> None:
        """Send a response back the way its request came."""
        via = msg.get("via")
        if not via:
            return
        sent_by = address(via.split(";")[0].split()[-1])
        received, rport = param(via, "received"), param(via, "rport")
        host = received or (sent_by[0] if sent_by else "")
        port = int(rport) if is_number(rport) else (sent_by[1] if sent_by else 5060)
        if (dest := address(f"{host}:{port}")) and dest != (self.host, self.port):
            self._send(msg.encode(), dest)

    @staticmethod
    def _same_people(leg: Leg, msg: Message) -> bool:
        """Only the two ends of a call can end it."""
        caller_tag = param(leg.invite.get("from"), "tag")
        return caller_tag in (param(msg.get("from"), "tag"), param(msg.get("to"), "tag"))
