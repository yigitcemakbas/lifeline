"""E8: signalling exchanged between the gateway and one waiting telephone, over real UDP sockets on one computer.
One channel, occupied by another call for 130 s; the waiting user answers once after 40 s, so the reminder is included.
The test telephones omit the session description (SDP), and IP and UDP headers are not counted."""
from common import *
import asyncio
from tests.test_gateway_calls import running
from tests.phones import status
from tests.phones import Phone
async def main():
    sent, got = [], []
    async with running(channels=1) as (gw, net, phone):
        a = await phone("first"); a.call(); await a.connected.wait()
        b = await phone("second"); s0, r0 = b.send, b.datagram_received
        def send(text, to): sent.append(text); s0(text, to)
        def recv(data, addr): got.append(data.decode()); r0(data, addr)
        b.send, b.datagram_received = send, recv
        b.call(); await asyncio.sleep(40); b.tell("1 my dad is not breathing"); await asyncio.sleep(90)
        n = len(sent), len(got); a.hang_up(); await b.connected.wait(); await asyncio.sleep(1)
    name = lambda m: m.split()[0] if status(m) == 0 else f"{status(m)} ({m.split('CSeq:')[1].split()[1]})"
    rows = {}
    for d, l in (("from phone", sent), ("to phone", got)):
        for m in l: k = f"{d}: {name(m)}"; c, s = rows.get(k, (0, 0)); rows[k] = (c + 1, s + len(m.encode()))
    wait = sum(len(m.encode()) for m in sent[:n[0]] + got[:n[1]])
    out = dict(rows=rows, waiting_bytes=wait, waiting_messages=sum(n), total_bytes=sum(len(m.encode()) for m in sent + got), total_messages=len(sent) + len(got), wait_s=130)
    save("e8_signalling", out); print(json.dumps(out, indent=1))
asyncio.run(main())
