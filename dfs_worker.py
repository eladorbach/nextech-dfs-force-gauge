#!/usr/bin/env python3
"""Dynamic, non-destructive Nextech DFS-series instrument reader (stdlib only)."""
import argparse, datetime, fcntl, glob, json, os, pathlib, re, select, sys, termios, time, uuid

HOME = pathlib.Path(__file__).resolve().parent

def profile_load(path):
    p = json.loads(pathlib.Path(path).read_text())
    if p.get("schema") != "dfs-gauge-protocol/1": raise ValueError("invalid protocol profile")
    cmds = p.get("commands", {})
    if not isinstance(cmds, dict) or "identify" not in cmds: raise ValueError("missing identify command")
    for name, value in cmds.items():
        if not isinstance(value, str) or len(value) != 1 or not value.isascii():
            raise ValueError("invalid command: " + name)
    if not p.get("identity_patterns") or not p.get("baud_candidates"): raise ValueError("incomplete profile")
    return p

def ports():
    """Enumerate live udev links, deduplicating symlinks; no device name/USB ID assumed."""
    result, seen = [], set()
    for pattern in ("/dev/serial/by-id/*", "/dev/ttyUSB*", "/dev/ttyACM*"):
        for path in sorted(glob.glob(pattern)):
            real = os.path.realpath(path)
            if real not in seen and os.path.exists(real):
                seen.add(real)
                result.append(path)
    return result

class Link:
    def __init__(self, path, baud):
        self.path, self.baud, self.fd = path, int(baud), None
    def __enter__(self):
        fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            attrs = termios.tcgetattr(fd)
            baud = getattr(termios, "B" + str(self.baud))
            attrs[0], attrs[1], attrs[3] = 0, 0, 0
            attrs[2] = termios.CLOCAL | termios.CREAD | termios.CS8
            attrs[4], attrs[5] = baud, baud
            attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 0, 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            self.fd = fd
            return self
        except Exception:
            os.close(fd)
            raise
    def __exit__(self, *unused):
        if self.fd is not None: os.close(self.fd)
    def drain(self, timeout, idle=0.16, limit=16384):
        data, deadline, last = bytearray(), time.monotonic() + timeout, None
        while len(data) < limit and time.monotonic() < deadline:
            wait = min(deadline-time.monotonic(), idle if last is not None else timeout)
            if wait <= 0: break
            if select.select([self.fd], [], [], wait)[0]:
                chunk = os.read(self.fd, min(limit-len(data), 2048))
                if chunk: data.extend(chunk); last = time.monotonic()
            elif last is not None: break
        return bytes(data)
    def query(self, token, timeout=1.8):
        # Do not reset/flush device buffers: unsolicited bytes can be useful.
        previous = self.drain(0.05, 0.025)
        os.write(self.fd, token.encode("ascii"))
        return previous, self.drain(timeout)

def decode(raw): return raw.decode("utf-8", "replace").strip("\x00\r\n\t ")
def matched(raw, p):
    text = decode(raw)
    return bool(text and any(re.search(expr, text, re.I) for expr in p["identity_patterns"]))

def identify(p, selected=None):
    candidates = [selected] if selected else ports()
    if not candidates: raise RuntimeError("no serial ports enumerated")
    # A generic FTDI can belong to a printer or motor controller. Do not blindly probe several.
    if len(candidates) > 1 and not selected:
        raise RuntimeError("multiple ports; cannot safely select the force gauge: " + repr(candidates))
    evidence = []
    for port in candidates:
        for speed in p["baud_candidates"]:
            try:
                with Link(port, speed) as ser:
                    pre, response = ser.query(p["commands"]["identify"], p.get("timeout_s", 1.8))
                evidence.append({"port": port, "baud": speed, "raw_hex": response.hex(), "unsolicited_hex": pre.hex()})
                if matched(response, p): return port, speed, response, evidence
            except (OSError, ValueError, AttributeError) as exc:
                evidence.append({"port": port, "baud": speed, "error": str(exc)})
    raise RuntimeError("identity not verified; no force reading attempted: " + json.dumps(evidence))

def run(p, args):
    port, baud, identity, discovery = identify(p, args.port)
    if args.mode not in p.get("read_only_modes", []):
        raise ValueError("requested mode is not read-only in protocol")
    token = p["commands"].get(args.mode)
    if not token: raise ValueError("unsupported read-only mode")
    outdir = pathlib.Path(args.output).expanduser()
    outdir.mkdir(parents=True, exist_ok=True)
    unique = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
    stream = outdir / (unique + ".jsonl")
    meta = outdir / (unique + ".manifest.json")
    captured = 0
    manifest = {"schema":"dfs-gauge-capture/1","identity":decode(identity),
                "port":port,"baud":baud,"discovery":discovery,"mode":args.mode,
                "created_utc":datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        with stream.open("x", encoding="utf-8", buffering=1) as f:
            with Link(port, baud) as ser:
                for i in range(args.count):
                    pre, raw = ser.query(token, p.get("timeout_s", 1.8))
                    row = {"utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
                           "mode":args.mode,"raw_text":decode(raw),"raw_hex":raw.hex(),
                           "unsolicited_hex":pre.hex(),"bytes":len(raw)}
                    f.write(json.dumps(row, ensure_ascii=False)+"\n")
                    print(json.dumps(row, ensure_ascii=False), flush=True)
                    captured += 1
                    if i+1 < args.count: time.sleep(args.interval)
    finally:
        manifest.update({"samples":captured,"complete":captured==args.count,
                         "finished_utc":datetime.datetime.now(datetime.timezone.utc).isoformat()})
        with meta.open("x", encoding="utf-8") as f:
            json.dump(manifest,f,ensure_ascii=False,indent=2)
            f.write("\n")
    print(json.dumps({"capture":str(stream),"manifest":str(meta),"samples":captured}))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--protocol", default=str(HOME/"protocol.json"))
    ap.add_argument("--port", help="override if more than one candidate exists")
    ap.add_argument("--mode", choices=("live","peak_tension","peak_compression","memory"), default="live")
    ap.add_argument("--count", type=int, default=12)
    ap.add_argument("--interval", type=float, default=0.1)
    ap.add_argument("--output", default=str(HOME/"captures"))
    ap.add_argument("--list", action="store_true", help="list ports without opening them")
    args=ap.parse_args()
    if args.list: print(json.dumps({"serial_ports":ports()},indent=2)); return 0
    if not 1 <= args.count <= 100000 or not 0 <= args.interval <= 3600:
        ap.error("invalid count/interval")
    try: run(profile_load(args.protocol),args); return 0
    except Exception as e: print("ERROR: "+str(e),file=sys.stderr); return 2

if __name__=="__main__": sys.exit(main())
