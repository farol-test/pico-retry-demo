"""Run the Farol Test lost-acknowledgement regression on a virtual UART."""
import argparse
import json

import protocol
from virtual_link import VirtualLink


def evaluate(fault=None):
    """Run the same BIN-LOST-ACK check for either controller variant."""
    case = "lost_ack"
    link = VirtualLink(protocol.Module, case)
    observed = protocol.run(case, link, fault)
    expected = protocol.SCENARIOS[case]
    differences = {
        key: {"expected": value, "observed": observed[key]}
        for key, value in expected.items()
        if observed[key] != value
    }
    return {
        "requirement": "BIN-LOST-ACK",
        "mode": "desktop-virtual-uart",
        "fault": fault,
        "passed": not differences,
        "sequences": [
            bytes.fromhex(row["hex"])[3] for row in link.trace if row["direction"] == "tx"
        ],
        "result": observed,
        "differences": differences,
        "uart_trace": link.trace,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fault", choices=["retry_new_seq"])
    args = parser.parse_args()
    evidence = evaluate(args.fault)
    print(json.dumps(evidence, indent=2))
    return 0 if evidence["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
