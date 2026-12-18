def wire(trace, direction, now, data):
    if len(trace) < 80:
        trace.append({"t_ms": now, "direction": direction,
                      "hex": data[:128].hex(), "bytes": len(data)})

class VirtualLink:
    def __init__(self, module_factory, case):
        self.clock = 0
        self.module = module_factory(case, 0)
        self.queue = []
        self.trace = []

    def now(self):
        return self.clock

    def _enqueue(self, chunks):
        self.queue.extend(chunk for chunk in chunks if chunk)

    def write(self, payload):
        wire(self.trace, "tx", self.clock, payload)
        # Deliver request bytes in bounded pieces; protocol parsing cannot
        # assume a write will be a single read on the other endpoint.
        for start in range(0, len(payload), 7):
            self._enqueue(self.module.receive(payload[start:start+7], self.clock))

    def read(self, timeout_ms):
        end = self.clock + max(0, int(timeout_ms))
        while True:
            self._enqueue(self.module.tick(self.clock))
            if self.queue:
                first = self.queue.pop(0)
                wire(self.trace, "rx", self.clock, first)
                self.clock += 1
                return first
            if self.clock >= end:
                return b""
            self.clock += 1
