# Nextech DFS Series — live force readings (Python, Jetson, Arduino)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24706838.svg)](https://doi.org/10.5281/zenodo.24706838)

**Citation:** [All versions](https://doi.org/10.5281/zenodo.24706838) · [v1.0.0](https://doi.org/10.5281/zenodo.24706839) · [ORCID](https://orcid.org/0009-0001-5481-9359)


**Verified on real hardware:** a Nextech DFS gauge connected to NVIDIA Jetson AGX Xavier returned the following readings through an FTDI USB-serial interface on **2026-10-12**:

```text
T: + 1.8 N
T: + 1.9 N
T: + 1.9 N
```

The command `python3 dfs_worker.py --mode live --count 3` exited with status **0**. The exact UART responses are in [examples/verified-live-2026-10-12.jsonl](examples/verified-live-2026-10-12.jsonl). Three readings arrived ~0.33 seconds apart (~3 Hz observed request/response rate; not the gauge's internal ADC rate).

## Jetson / Linux — run it

```bash
python3 dfs_worker.py --list
python3 dfs_worker.py --mode live --count 10
python3 dfs_worker.py --mode live --count 100 --interval 0.1
python3 dfs_worker.py --port /dev/serial/by-id/YOUR_GAUGE --mode live --count 30
```

The hardware-verified `dfs_worker.py` is Python 3 and **stdlib-only** (POSIX Linux transport). It dynamically enumerates serial ports, probes the chosen instrument with `!`, requests live force with `l`, prints actual responses, and saves timestamped raw bytes plus capture metadata. If multiple serial devices are present, explicitly select `--port`. No fixed USB serial number, force capacity, port number, reading unit, or output filename. Interrupt with Ctrl+C.

**Additional live viewer:** `python3 dfs_live.py --count 30` writes parsed numeric readings to CSV and raw JSONL; `python3 dfs_live.py` streams continuously; `python3 dfs_live.py --plot` adds a live graph (optional `matplotlib`). This added layer is offline-tested against the real captured packets; it has not yet been validated live against the physical gauge.

## Arduino Mega 2560

See [arduino/DFS_Live_Mega/DFS_Live_Mega.ino](arduino/DFS_Live_Mega/DFS_Live_Mega.ino). The sketch queries device identity, then continually requests live force via Serial1 at 38400 baud, 8N1. It prints received gauge data and timestamps to the Arduino Serial Monitor (115200).

**Hardware distinction:** The working Jetson connection is **USB device to USB host**. Arduino UART pins cannot directly read USB D+/D- wires. The optional gauge **RS-232 output** requires a correctly wired voltage-level transceiver (e.g. MAX3232) and verified instrument connector pinout. The plug's shape alone does **not** establish its wiring. The Arduino example is not yet tested with an actual DFS gauge.

## Documented read-only commands

| Request | Response |
| --- | --- |
| `!` | Instrument identity, capacity, firmware / status |
| `l` | Live force |
| `p` | Peak tension |
| `c` | Peak compression |
| `d` | Stored memory |

Only `!` and `l` are **verified** here. There are no commands for zeroing, calibration, unit switching, resetting, or deleting memory.

**Serial settings:** 38400 baud, 8 data bits, no parity, 1 stop bit, per [Nextech DFS Series User Manual Rev 3.8 (2016)](https://images-na.ssl-images-amazon.com/images/I/91c5Of7waVL.pdf), pp. 10 and 18.

## Offline tests

```bash
python3 -m unittest test_dfs_mock.ProtocolTests test_dfs_worker.TestReader -v
python3 -m unittest discover -s tests -v
```

These cannot replace checking actual force against the gauge display. Do not exceed your gauge's rated force.

**Author:** [Elad Orbach](https://eladorbach.com/) · [GitHub](https://github.com/eladorbach)
