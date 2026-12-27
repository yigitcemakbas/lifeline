"""SIP messages (RFC 3261): just enough parsing to route calls, and nothing guessed.

Header order and unknown headers are preserved, so a message passes through unchanged except
for what a proxy must add or remove. Malformed input raises `SipError`; the server drops it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

COMPACT = {
    "v": "via",
    "f": "from",
    "t": "to",
    "m": "contact",
    "i": "call-id",
    "k": "supported",
    "l": "content-length",
    "c": "content-type",
    "s": "subject",
}
LISTS = frozenset({"via", "route", "record-route"})  # split "a, b" into separate headers
MAX_BYTES = 65_535


class SipError(ValueError):
    pass


def _split_list(value: str) -> list[str]:
    """Split on commas outside quotes and angle brackets."""
    out, depth, quoted, cur = [], 0, False, ""
    for ch in value:
        if ch == '"':
            quoted = not quoted
        elif not quoted and ch in "<>":
            depth += 1 if ch == "<" else -1
        if ch == "," and not quoted and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [x for x in [*out, cur.strip()] if x]


@dataclass
class Message:
    start: str
    headers: list[tuple[str, str]] = field(default_factory=list)
    body: bytes = b""

    # ------------------------------------------------------------------ start line

    @property
    def is_request(self) -> bool:
        return not self.start.startswith("SIP/2.0 ")

    @property
    def method(self) -> str:
        """The request's method, or the method a response belongs to."""
        return self.start.split(" ", 1)[0] if self.is_request else self.cseq[1]

    @property
    def uri(self) -> str:
        return self.start.split(" ")[1]

    @property
    def status(self) -> int:
        return int(self.start.split(" ")[1])

    # ------------------------------------------------------------------ headers

    def get_all(self, name: str) -> list[str]:
        return [v for n, v in self.headers if n.lower() == name]

    def get(self, name: str) -> str:
        return next(iter(self.get_all(name)), "")

    def remove_first(self, name: str) -> str:
        for i, (n, v) in enumerate(self.headers):
            if n.lower() == name:
                del self.headers[i]
                return v
        return ""

    def set(self, name: str, value: str) -> None:
        """Replace the first header of this name in place, or append it."""
        for i, (n, _) in enumerate(self.headers):
            if n.lower() == name.lower():
                self.headers[i] = (n, value)
                return
        self.headers.append((name, value))

    def push(self, name: str, value: str) -> None:
        self.headers.insert(0, (name, value))

    @property
    def cseq(self) -> tuple[int, str]:
        m = re.fullmatch(r"(\d{1,10})\s+([A-Z]+)", self.get("cseq"))
        if not m:
            raise SipError("bad CSeq")
        return int(m.group(1)), m.group(2)

    @property
    def call_id(self) -> str:
        return self.get("call-id")

    def copy(self) -> Message:
        return Message(self.start, list(self.headers), self.body)

    def encode(self) -> bytes:
        head = [self.start]
        head += [f"{n}: {v}" for n, v in self.headers if n.lower() != "content-length"]
        head.append(f"Content-Length: {len(self.body)}")
        return ("\r\n".join(head) + "\r\n\r\n").encode() + self.body


def parse(data: bytes) -> Message:
    if len(data) > MAX_BYTES:
        raise SipError("too long")
    head, sep, body = data.partition(b"\r\n\r\n")
    if not sep:
        raise SipError("no end of headers")
    try:
        text = head.decode()
    except UnicodeDecodeError as e:
        raise SipError("not UTF-8") from e
    lines = re.sub(r"\r\n[ \t]+", " ", text).split("\r\n")
    if any(ch in line for line in lines for ch in "\r\n\0"):
        raise SipError("stray line break")  # could smuggle a header past us
    start = lines[0]
    if not re.fullmatch(r"SIP/2\.0 [1-6]\d\d( .*)?|[A-Z]{1,20} \S+ SIP/2\.0", start):
        raise SipError("bad start line")
    headers: list[tuple[str, str]] = []
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        name, value = name.strip(), value.strip()
        if not colon or not re.fullmatch(r"[A-Za-z0-9.!%*_+`'~-]+", name):
            raise SipError("bad header")
        full = COMPACT.get(name.lower(), name)
        if full.lower() in LISTS:
            headers += [(full, v) for v in _split_list(value)]
        else:
            headers.append((full, value))
    msg = Message(start, headers, body)
    for need in ("via", "from", "to", "call-id"):
        if not msg.get(need):
            raise SipError(f"no {need}")
    msg.cseq  # noqa: B018 - validates
    if not re.match(r"SIP ?/ ?2\.0 ?/ ?\w+ +[^\s;,]", msg.get("via")):
        raise SipError("bad via")
    if length := msg.get("content-length"):
        if not is_number(length) or int(length) > len(body):
            raise SipError("bad Content-Length")
        msg.body = body[: int(length)]
    return msg


# --------------------------------------------------------------------------- values


def is_number(value: str) -> bool:
    """`isdigit` alone also accepts characters such as a superscript 2, which `int` refuses."""
    return value.isascii() and value.isdigit() and len(value) <= 10


def param(value: str, name: str) -> str:
    """A header parameter: param('<sip:a@b>;tag=x', 'tag') -> 'x'. URI parameters inside
    angle brackets are not header parameters."""
    tail = value.rsplit(">", 1)[-1] if ">" in value else value
    m = re.search(rf";\s*{re.escape(name)}\s*=\s*(\"[^\"]*\"|[^;,\s]+)", tail, re.I)
    return m.group(1).strip('"') if m else ""


def uri_in(value: str) -> str:
    """The URI of a name-addr or addr-spec header value."""
    m = re.search(r"<([^>]+)>", value)
    return m.group(1) if m else value.split(";")[0].strip()


def identity(value: str) -> str:
    """A stable name for whoever a URI points at: 'sip:ann@Home.example;x=1' ->
    'sip:ann@home.example'. One phone may call as sip:+4477...@ims.example and text as
    tel:+44-77..., so an international number is always written as 'tel:+4477...'."""
    uri = uri_in(value)
    number = re.sub(r"[-.()]", "", user(uri))
    if re.fullmatch(r"\+[0-9]{5,15}", number):
        return f"tel:{number}"
    uri = uri.split(";")[0].split("?")[0]
    scheme, _, rest = uri.partition(":")
    name, at, host = rest.partition("@")
    return f"{scheme.lower()}:{name}{at}{host.lower()}"


_PIDF = re.compile(rb"application/pidf\+xml", re.I)
_POS = re.compile(
    rb"<(?:\w{1,20}:)?pos\b[^<>]{0,200}>\s*(-?\d{1,3}(?:\.\d{1,15})?)\s+(-?\d{1,3}(?:\.\d{1,15})?)[\s<]"
)


def position(msg: Message) -> tuple[float, float] | None:
    """Latitude and longitude from a location object sent with the call (RFC 6442, RFC 5491).
    Only the one element is looked for: the XML of strangers is not parsed."""
    if not msg.get("geolocation") or not (
        _PIDF.search(msg.body) or _PIDF.search(msg.get("content-type").encode())
    ):
        return None
    found = _POS.search(msg.body)
    if found is None:
        return None
    lat, lon = float(found[1]), float(found[2])
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def user(uri: str) -> str:
    """Who or what number: '112' for sip:112@home, tel:112 and sip:112;phone-context=+44@home."""
    scheme, _, rest = uri.partition(":")
    if scheme.lower() == "tel":
        return rest.split(";")[0]
    return re.split(r"[;:]", rest.split("@")[0])[0] if "@" in rest else ""


def address(uri: str, default_port: int = 5060) -> tuple[str, int] | None:
    """IP address and port of a SIP URI or Via sent-by; None if it is not an IP literal."""
    rest = re.split(r"[;?]", re.sub(r"^sips?:", "", uri, flags=re.I))[0].split("@")[-1]
    m = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?", rest.strip())
    if not m or any(int(x) > 255 for x in m.group(1).split(".")):
        return None
    port = int(m.group(2) or default_port)
    return (m.group(1), port) if 0 < port < 65536 else None
