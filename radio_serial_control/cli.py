"""Talk to the n3ctl script on the RadioMaster Pocket over USB serial.

Run as `python3 -m radio_serial_control ...` or `n3radio ...` after `pip install -e .`

  n3radio listen            print telemetry and how evenly the script runs
  n3radio neutral [secs]    send centred sticks, throttle at ThrLo
  n3radio wave AXIS [secs]  slow sine on roll|pitch|thr|yaw, for the channel monitor
  n3radio telem [secs] [csv]  listen only; how often each telemetry value really changes,
                            every line saved to csv (default 60 s, telem-<time>.csv)
  n3radio failsafe [secs]   roll sine that survives cable pulls; logs when the link
                            and the script stop and come back (default 300 s)

Commands go out at 50 Hz. Ctrl-C stops sending; the radio gives up after 150 ms.
Standard library only. Props off for anything but `listen`.
"""
import math, os, signal, statistics, sys, time

from .link import Link, RadioNotFound, find_port, open_port

RATE_HZ = 50
AXES = ("roll", "pitch", "thr", "yaw")


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p / 100 * len(xs)))] if xs else float("nan")


def report(link, secs):
    print()
    print("telemetry lines: %d in %.1f s (%.1f/s), unreadable: %d"
          % (link.lines, secs, link.lines / max(secs, 1e-9), link.bad))
    if link.gaps:
        g = link.gaps[1:] or link.gaps
        print("script run gap ms: median %d, p95 %d, max %d"
              % (statistics.median(g), pct(g, 95), max(g)))
        print("runs with gap > 90 ms (watchdog would flicker): %d"
              % sum(1 for x in g if x > 90))
    if link.rtts:
        r = [x * 1000 for x in link.rtts]
        print("command -> radio -> back, ms: median %.0f, p95 %.0f, max %.0f  (n=%d)"
              % (statistics.median(r), pct(r, 95), max(r), len(r)))


def main():
    args = sys.argv[1:]
    if args and args[0] == "telem":
        return telem(float(args[1]) if len(args) > 1 else 60.0, args[2] if len(args) > 2 else None)
    if args and args[0] == "failsafe":
        return failsafe(float(args[1]) if len(args) > 1 else 300.0)
    if not args or args[0] not in ("listen", "neutral", "wave"):
        sys.exit(__doc__)
    mode = args[0]
    axis = None
    if mode == "wave":
        if len(args) < 2 or args[1] not in AXES:
            sys.exit("wave needs an axis: " + " ".join(AXES))
        axis = args[1]
        args = args[1:]
    secs = float(args[1]) if len(args) > 1 else 20.0

    try:
        fd, path = open_port(os.environ.get("N3RADIO_PORT"))
    except RadioNotFound as e:
        sys.exit(str(e))
    print("radio on", path, "-", mode, axis or "", "for %.0f s, Ctrl-C to stop" % secs)
    link = Link(fd)
    t0 = time.monotonic()
    next_send = t0
    next_print = t0 + 0.5
    try:
        while True:
            now = time.monotonic()
            if now - t0 >= secs:
                break
            if mode != "listen" and now >= next_send:
                cmd = dict(roll=0, pitch=0, thr=-1000, yaw=0)
                if mode == "wave":
                    cmd[axis] = 1000 * math.sin(2 * math.pi * 0.25 * (now - t0))
                link.send(**cmd)
                next_send += 1.0 / RATE_HZ
                if next_send < now:
                    next_send = now + 1.0 / RATE_HZ
            link.poll(max(0.0, min(next_send, next_print) - time.monotonic()))
            if time.monotonic() >= next_print and link.last:
                d = link.last
                print("\rseq %5d  age %3d ms  gap %3d ms  ptch %+6.2f roll %+6.2f yaw %+6.2f"
                      "  bat %5.2f V  lq %3d  radio got %d B, %d ok, %d bad   "
                      % (d["seq"], d["age_ms"], d["gap_ms"], d["ptch"], d["roll"],
                         d["yaw"], d["rxbt"], d["rqly"], *d["rx"]), end="", flush=True)
                next_print += 0.5
    except KeyboardInterrupt:
        pass
    finally:
        os.close(fd)
    if link.lines == 0:
        print("\nNo telemetry. Check: model N3 CTL selected, USB-VCP = LUA,"
              " and USB Serial (VCP) chosen when plugging in.")
    report(link, time.monotonic() - t0)


TELEM_FIELDS = ("ptch", "roll", "yaw", "rxbt", "rqly", "fm", "curr", "capa", "batpct",
                "rss1", "rsnr", "tpwr", "ctl", "alarm")


def telem(secs, csv_path=None):
    """Listen only. Report how often each value changes, since the script repeats stale ones."""
    import csv
    try:
        fd, path = open_port(os.environ.get("N3RADIO_PORT"))
    except RadioNotFound as e:
        sys.exit(str(e))
    csv_path = csv_path or time.strftime("telem-%Y%m%d-%H%M%S.csv")
    link = Link(fd)
    changes = {k: [] for k in TELEM_FIELDS}   # Mac times at which the value changed
    seen = {k: set() for k in ("fm",)}
    prev = {}
    rows = []

    def on_line(now, d):
        # mac_wall: the Mac's clock (Unix seconds), so other logs (video, cues) can be lined up.
        rows.append(dict(mac_t=round(now - t0, 4), mac_wall=round(time.time() - (time.monotonic() - now), 4),
                         t10=d["t10"], seq=d["seq"], gap_ms=d["gap_ms"],
                         ch=" ".join(map(str, d.get("ch", []))),
                         **{k: d.get(k) for k in TELEM_FIELDS}))
        for k in TELEM_FIELDS:
            v = d.get(k)
            if k in prev and v != prev[k]:
                changes[k].append(now)
            prev[k] = v
        if "fm" in d:
            seen["fm"].add(d["fm"])

    link.on_line = on_line

    # Stop cleanly (and save) on Ctrl-C or SIGTERM, also when started in the background by a script,
    # where the shell makes SIGINT ignored.
    def _stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    print("telemetry from %s for %.0f s, saving to %s. Ctrl-C to stop." % (path, secs, csv_path))
    t0 = time.monotonic()
    next_print = t0 + 0.5
    try:
        while time.monotonic() - t0 < secs:
            link.poll(0.05)
            if time.monotonic() >= next_print and link.last:
                d = link.last
                print("\r%-6s ptch %+6.2f roll %+6.2f yaw %+6.2f  bat %4.2f V %3s %%  %4.1f A  lq %3d  rss %4s  %s   "
                      % (d.get("fm", "?"), d["ptch"], d["roll"], d["yaw"], d["rxbt"], d.get("batpct", "?"),
                         d.get("curr", 0.0), d["rqly"], d.get("rss1", "?"), "MAC" if d.get("ctl") else "pilot"),
                      end="", flush=True)
                next_print += 0.5
    except KeyboardInterrupt:
        pass
    finally:
        os.close(fd)
    took = time.monotonic() - t0
    if rows:
        with open(csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print("\n\n%d lines in %.1f s (%.1f/s), saved to %s" % (len(rows), took, len(rows) / max(took, 1e-9), csv_path))
    if not rows or "fm" not in link.last:
        print("Old script on the radio? It does not send flight mode and the other new fields.")
    print("\nHow often each value changed (a still drone changes less; rock it gently):")
    print("  %-7s %8s %10s %12s" % ("value", "changes", "per s", "longest same"))
    for k in TELEM_FIELDS:
        c = changes[k]
        if not c:
            print("  %-7s %8d %10s %12s" % (k, 0, "-", "whole run"))
            continue
        gaps = [b - a for a, b in zip([t0] + c, c + [t0 + took])]
        print("  %-7s %8d %10.1f %10.2f s" % (k, len(c), len(c) / took, max(gaps)))
    if seen["fm"]:
        print("\nflight modes seen:", ", ".join(sorted(seen["fm"])))


def failsafe(secs):
    """Keep commanding a roll sine through cable pulls and script reloads, and log events."""
    t0 = time.monotonic()
    events = []

    def event(msg):
        line = "%6.1f s  %s  %s" % (time.monotonic() - t0, time.strftime("%H:%M:%S"), msg)
        events.append(line)
        print("\n" + line, flush=True)

    path = os.environ.get("N3RADIO_PORT")
    fd, link, quiet = None, None, False
    next_send = t0
    print("failsafe test for %.0f s, Ctrl-C to stop. Hold SD down." % secs)
    try:
        while time.monotonic() - t0 < secs:
            if fd is None:
                port = path or find_port()
                if not port or not os.path.exists(port):
                    time.sleep(0.2)
                    continue
                try:
                    fd, used = open_port(port)
                except OSError:
                    time.sleep(0.2)
                    continue
                link = Link(fd)
                quiet = False
                event("port open (%s), sending roll sine" % used)
                next_send = time.monotonic()
            now = time.monotonic()
            try:
                if now >= next_send:
                    link.send(roll=1000 * math.sin(2 * math.pi * 0.25 * (now - t0)))
                    next_send = max(next_send + 1.0 / RATE_HZ, now)
                link.poll(max(0.0, next_send - time.monotonic()))
            except OSError as e:
                event("PORT LOST (%s): cable pulled? commands stopped" % e.strerror)
                try:
                    os.close(fd)
                except OSError:
                    pass
                fd = None
                continue
            last = link.last_rx
            if last is not None:
                if not quiet and time.monotonic() - last > 0.3:
                    quiet = True
                    event("telemetry STOPPED but port open: script not running (tool open?)")
                elif quiet and time.monotonic() - last < 0.1:
                    quiet = False
                    event("telemetry back, script running; radio sees command age %d ms"
                          % link.last["age_ms"])
    except KeyboardInterrupt:
        pass
    finally:
        if fd is not None:
            os.close(fd)
    print("\n\nTimeline:")
    print("\n".join(events) if events else "(no events)")


if __name__ == "__main__":
    main()
