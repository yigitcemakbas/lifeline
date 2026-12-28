# The 5G network of experiment E25

Everything runs in containers on one computer. No radio equipment and no SIM card is involved.

```
baresip telephones ─ UERANSIM handsets ─ simulated radio cell ─ Open5GS core ─ Kamailio (edge) ─ Lifeline ─ Kamailio (registrar)
```

| File | Purpose |
|---|---|
| `Dockerfile` | Image `lifeline-5g-phones` with Kamailio, baresip and Python. The published run used Debian trixie with Kamailio 6.0.1, baresip 1.1.0 and SIPp 3.7.3. |
| `up.sh`, `down.sh` | Start and remove the containers. All of them are named `l5g-…` and use the network `lifeline5g` (172.30.0.0/24). |
| `core.sh` | Configuration and start of the Open5GS functions |
| `edge.cfg`, `registrar.cfg` | The two SIP proxies |
| `lifeline_child.py` | The gateway with its language model, which needs a key from Groq in the file `.env` of the main folder |
| `agent.py`, `handsets.py` | The telephones |

The subscriber key in `up.sh` is the public test key of Open5GS and UERANSIM, and the operator interface uses the token `test`. Neither protects anything.

[`failure_two_seconds.json`](failure_two_seconds.json) contains 15 trials of the failed cell in which the gateway waited 2 seconds instead of 5 for the response of a telephone (`TURN_CHECK_S` and `SILENT_CHECK_S` in [`server.py`](../../lifeline/sip/server.py) were 2 and 5 instead of 5 and 7). The first five trials do not record whether a telephone was passed over.

The versions were Open5GS 2.7.2, UERANSIM 3.2.6 and MongoDB 7.0. UERANSIM reproduces the signalling of a radio cell and not the radio waves, and the two proxies are not a complete IP Multimedia Subsystem.
