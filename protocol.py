"""Farol invented lab-counter protocol, for wired UART interoperability testing.

Frame = A7 5C | payload length | sequence | opcode | payload | CRC high, low.
Lengths are 0..24. CRC-16/CCITT-FALSE covers length through payload, not sync.
There is one outstanding request at a time; each request sequence is unique
within a session except for its retry. The peer caches its last response.
The sole valid command increments a disposable RAM-only sample count.
"""

SYNC = b"\xa7\x5c"
MAX_PAYLOAD = 24
HEADER = 5
CRC_SIZE = 2
SAMPLE = 0x10
ACK = 0x80
NACK = 0x81
UNSUPPORTED = 1
SEQ = 37
TIMEOUT_MS = 140
MAX_ATTEMPTS = 2

SCENARIOS = {
    # These are behavior assertions, not a declaration that all transactions succeed.
    "clean": dict(status="ack", attempts=1, sample_count=1, bad_crc=0, bad_length=0),
    "fragmented": dict(status="ack", attempts=1, sample_count=1, bad_crc=0, bad_length=0),
    "noise": dict(status="ack", attempts=1, sample_count=1, bad_crc=0, bad_length=0, noise_bytes=3),
    "wrong_length": dict(status="ack", attempts=1, sample_count=1, bad_crc=0, bad_length=1),
    "bad_crc": dict(status="ack", attempts=1, sample_count=1, bad_crc=1, bad_length=0),
    "lost_ack": dict(status="ack", attempts=2, sample_count=1, bad_crc=0, bad_length=0),
    "timeout": dict(status="timeout", attempts=2, sample_count=None, bad_crc=0, bad_length=0),
    "unsupported": dict(status="nack", attempts=1, sample_count=None, reason=UNSUPPORTED,
                        bad_crc=0, bad_length=0),
}


def crc16(data):
    crc = 0xFFFF
    for value in data:
        crc ^= value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1021 if crc & 0x8000 else 0)) & 0xFFFF
    return crc


def encode(seq, op, payload=b""):
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too long")
    body = bytes((len(payload), seq, op)) + payload
    crc = crc16(body)
    return SYNC + body + bytes((crc >> 8, crc & 0xFF))


class Parser:
    def __init__(self):
        self.buf = bytearray()
        self.bad_crc = 0
        self.bad_length = 0
        self.noise_bytes = 0

    def feed(self, data):
        """Return all complete frames; carry a partial frame across reads."""
        frames = []
        # Process in bounded blocks even if a transport hands us a large read.
        for start in range(0, len(data), 32):
            self.buf.extend(data[start:start + 32])
            while True:
                pos = -1
                for i in range(len(self.buf) - 1):
                    if self.buf[i] == SYNC[0] and self.buf[i + 1] == SYNC[1]:
                        pos = i
                        break
                if pos < 0:
                    keep = 1 if self.buf and self.buf[-1] == SYNC[0] else 0
                    self.noise_bytes += len(self.buf) - keep
                    if keep:
                        self.buf = bytearray(SYNC[:1])
                    else:
                        self.buf = bytearray()
                    break
                if pos:
                    self.noise_bytes += pos
                    self.buf = bytearray(self.buf[pos:])
                if len(self.buf) < 3:
                    break
                length = self.buf[2]
                if length > MAX_PAYLOAD:
                    self.bad_length += 1
                    self.buf = bytearray(self.buf[2:])
                    continue
                total = HEADER + length + CRC_SIZE
                if len(self.buf) < total:
                    break
                body = self.buf[2:total - CRC_SIZE]
                check = (self.buf[total - 2] << 8) | self.buf[total - 1]
                if crc16(body) != check:
                    self.bad_crc += 1
                    self.buf = bytearray(self.buf[2:])
                    continue
                frames.append((self.buf[3], self.buf[4], bytes(self.buf[HEADER:total - CRC_SIZE])))
                self.buf = bytearray(self.buf[total:])
        return frames


class Module:
    """Pico B's wired-UART peer, also executable in the virtual bench."""

    def __init__(self, case, now_ms):
        if case not in SCENARIOS:
            raise ValueError("unknown scenario")
        self.case = case
        self.parser = Parser()
        self.samples = 0
        self.last_request = None
        self.last_reply = None
        self.ack_dropped = False
        self.pending = []

    def receive(self, data, now_ms):
        outward = []
        for seq, op, payload in self.parser.feed(data):
            if self.case == "timeout":
                continue
            request = (seq, op, payload)
            if request == self.last_request:
                outward.append(self.last_reply)
                continue
            if op != SAMPLE or payload:
                reply = encode(seq, NACK, bytes((UNSUPPORTED,)))
            else:
                self.samples = (self.samples + 1) & 0xFF
                reply = encode(seq, ACK, bytes((self.samples,)))
            self.last_request = request
            self.last_reply = reply
            if self.case == "lost_ack" and op == SAMPLE and not self.ack_dropped:
                # The command took effect. Only the return ACK is lost.
                self.ack_dropped = True
                continue
            if self.case == "fragmented":
                outward.append(reply[:1])
                self.pending.append((now_ms + 12, reply[1:4]))
                self.pending.append((now_ms + 24, reply[4:]))
            elif self.case == "noise":
                outward.extend((b"\x00\x1c\x00", reply))
            elif self.case == "wrong_length":
                outward.extend((SYNC + bytes((MAX_PAYLOAD + 1,)), reply))
            elif self.case == "bad_crc":
                outward.extend((reply[:-1] + bytes((reply[-1] ^ 1,)), reply))
            else:
                outward.append(reply)
        return outward

    def tick(self, now_ms):
        due = []
        later = []
        for when, chunk in self.pending:
            if now_ms >= when:
                due.append(chunk)
            else:
                later.append((when, chunk))
        self.pending = later
        return due


def run(case, link, fault=None):
    """Controller transaction; link provides write, read(timeout_ms), now."""
    if case not in SCENARIOS:
        raise ValueError("unknown scenario")
    if fault not in (None, "retry_new_seq"):
        raise ValueError("unknown controller fault")
    parser = Parser()
    request_op = 0x35 if case == "unsupported" else SAMPLE
    status = "timeout"
    sample_count = None
    reason = None
    attempts = 0
    for attempt in range(1, MAX_ATTEMPTS + 1):
        attempts = attempt
        deadline = link.now() + TIMEOUT_MS
        # A retry normally keeps its original transaction identity. The
        # virtual-only demo variant deliberately assigns a fresh identity.
        expected_seq = SEQ
        if fault == "retry_new_seq" and attempt > 1:
            expected_seq = (SEQ + attempt - 1) & 0xFF
        link.write(encode(expected_seq, request_op))
        while True:
            left = deadline - link.now()
            if left <= 0:
                break
            data = link.read(left)
            if not data:
                break
            for seq, op, payload in parser.feed(data):
                if seq != expected_seq or len(payload) != 1:
                    continue
                if op == ACK:
                    status = "ack"
                    sample_count = payload[0]
                    break
                if op == NACK:
                    status = "nack"
                    reason = payload[0]
                    break
            if status != "timeout":
                break
        if status != "timeout":
            break
        # A partial response from a closed attempt cannot complete the next one.
        parser.buf = bytearray()
    return dict(status=status, attempts=attempts, sample_count=sample_count,
                reason=reason, bad_crc=parser.bad_crc, bad_length=parser.bad_length,
                noise_bytes=parser.noise_bytes)
