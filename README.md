# Farol Test: when a UART retry counts twice

A small, runnable excerpt of the [Farol Test demo](https://faroltest.dk/bench/).
The wire protocol is fictional. Everything runs on your desktop using a virtual
clock and an in-memory UART. No hardware, serial port, credentials, or additional
Python packages are needed.

## Run it

With Python 3.10 or later, from the repository directory:

```sh
python3 demo.py
python3 demo.py --fault retry_new_seq
python3 -m unittest -v
```

The first run exits 0. The second intentionally exits 1. Both print JSON with
the requirement ID, the observed result and a hex trace. The unit tests verify
both outcomes; they should both pass.

| Controller | Sent sequences | Expected sample count | Observed |
| --- | --- | --- | --- |
| Correct | 37, 37 | 1 | 1 (pass) |
| Deliberately buggy | 37, 38 | 1 | 2 (fail) |

**BIN-LOST-ACK:** If the module applies a sample command but its acknowledgement
is lost, the retry must not apply the command again. The module caches the
response to the last identical request; it can send that response again without
incrementing its RAM-only sample counter. If the controller changes the
sequence on retry, the module sees a new request and increments again.

Start in `demo.py` for the assertion and evidence. `protocol.py` implements the
two ends of the invented protocol; `virtual_link.py` models the wire. The virtual
timestamps are not hardware timing measurements.
