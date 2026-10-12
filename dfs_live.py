#!/usr/bin/env python3
"""Nextech DFS force gauge: numeric live stream + CSV/JSONL + optional plot.

Uses the read-only, hardware-validated serial transport in dfs_worker.py.
"""
import argparse
import csv
import datetime as datetime
import json
import pathlib
import re
import sys
import time
import uuid
import dfs_worker as core

PATTERN = re.compile(
    r"^\s*(?P<channel>[A-Za-z]+)\s*:\s*(?P<sign>[+-])?\s*"
    r"(?P<value>(?:\d+(?:\.\d*)?|\.\d+))\s*(?P<unit>\S+)\s*$"
)
FIELDS = ["utc", "elapsed_s", "channel", "value", "unit", "valid",
          "raw_text", "raw_hex", "unsolicited_hex", "bytes"]


def parse_force(raw):
    """Only infer numeric value, channel and native unit from response text."""
    m = PATTERN.fullmatch(core.decode(raw))
    if not m:
        return {"channel": "", "value": None, "unit": "", "valid": False}
    sign = -1 if m.group("sign") == "-" else 1
    return {"channel": m.group("channel"),
            "value": sign * float(m.group("value")),
            "unit": m.group("unit"), "valid": True}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--protocol", default=str(core.HOME / "protocol.json"))
    ap.add_argument("--port", help="Selected gauge serial device if multiple exist")
    ap.add_argument("--mode", choices=["live", "peak_tension", "peak_compression"],
                    default="live")
    ap.add_argument("--count", type=int, default=0, help="0 means continuously")
    ap.add_argument("--interval", type=float, default=0.1, help="Pause between requests")
    ap.add_argument("--output", default=str(core.HOME / "captures"))
    ap.add_argument("--plot", action="store_true", help="Matplotlib live graph (optional)")
    ap.add_argument("--window", type=int, default=120, help="Graph history in samples")
    ap.add_argument("--max-empty", type=int, default=5, help="Stop after N blank replies")
    ap.add_argument("--list", action="store_true", help="List ports without probing them")
    a = ap.parse_args(argv)
    if a.list:
        print(json.dumps({"serial_ports": core.ports()}, indent=2))
        return 0
    if a.count < 0 or a.interval < 0 or a.window < 2 or a.max_empty < 1:
        ap.error("invalid count/interval/window/max-empty")
    profile = core.profile_load(a.protocol)
    if a.mode not in profile.get("read_only_modes", []):
        ap.error("mode is not read-only")
    port, baud, identity, discovery = core.identify(profile, a.port)
    token = profile["commands"][a.mode]

    plt, fig, ax, xs, ys = None, None, None, [], []
    if a.plot:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            ap.error("install matplotlib before using --plot")
        plt.ion()
        fig, ax = plt.subplots()
        plt.show(block=False)

    target = pathlib.Path(a.output).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    tag = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
    cp = target / (tag + ".csv")
    jp = target / (tag + ".jsonl")
    mp = target / (tag + ".manifest.json")
    start, samples, parsed, empty = time.monotonic(), 0, 0, 0
    stopped, error = False, None

    try:
        with cp.open("x", newline="", encoding="utf-8") as fcsv, jp.open("x", encoding="utf-8", buffering=1) as fjson:
            writer = csv.DictWriter(fcsv, fieldnames=FIELDS)
            writer.writeheader()
            with core.Link(port, baud) as dev:
                while not a.count or samples < a.count:
                    pre, raw = dev.query(token, profile.get("timeout_s", 1.8))
                    t = time.monotonic() - start
                    info = parse_force(raw)
                    row = {
                        "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        "elapsed_s": round(t, 5), **info,
                        "raw_text": core.decode(raw), "raw_hex": raw.hex(),
                        "unsolicited_hex": pre.hex(), "bytes": len(raw)
                    }
                    writer.writerow(row)
                    fcsv.flush()
                    fjson.write(json.dumps(row, ensure_ascii=False) + "\n")
                    samples += 1
                    if info["valid"]:
                        parsed += 1
                        print("%8.3fs %s: %+g %s" % (t, info["channel"], info["value"], info["unit"]), flush=True)
                        if ax is not None:
                            xs.append(t)
                            ys.append(info["value"])
                            ax.clear()
                            ax.plot(xs[-a.window:], ys[-a.window:])
                            ax.set_xlabel("Seconds")
                            ax.set_ylabel("Force (" + info["unit"] + ")")
                            fig.canvas.draw_idle()
                            plt.pause(0.001)
                    else:
                        print("%8.3fs UNPARSED %r" % (t, row["raw_text"]), flush=True)
                    empty = empty + 1 if not raw else 0
                    if empty >= a.max_empty:
                        raise RuntimeError("gauge stopped responding")
                    if not a.count or samples < a.count:
                        time.sleep(a.interval)
    except KeyboardInterrupt:
        stopped = True
    except Exception as exc:
        error = str(exc)
    finally:
        manifest = {"schema": "dfs-live-capture/1", "identity": core.decode(identity),
                    "port": port, "baud": baud, "discovery": discovery,
                    "samples": samples, "parsed_samples": parsed, "mode": a.mode,
                    "elapsed_s": round(time.monotonic() - start, 4),
                    "interrupted": stopped, "error": error,
                    "csv": str(cp), "jsonl": str(jp)}
        with mp.open("x", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
    print("CSV: %s\nJSONL: %s\nManifest: %s" % (cp, jp, mp))
    if error:
        print("ERROR: " + error, file=sys.stderr)
        return 2
    return 0 if parsed else 3


if __name__ == "__main__":
    sys.exit(main())
