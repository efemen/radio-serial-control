"""Talk to the n3ctl script on the RadioMaster Pocket over USB serial.

Run as `python3 -m radio_serial_control ...` or `n3radio ...` after `pip install -e .`

  n3radio listen            print telemetry and how evenly the script runs
  n3radio neutral [secs]    send centred sticks, throttle at ThrLo
  n3radio wave AXIS [secs]  slow sine on roll|pitch|thr|yaw, for the channel monitor
  n3radio failsafe [secs]   roll sine that survives cable pulls; logs when the link
                            and the script stop and come back (default 300 s)

Commands go out at 50 Hz. Ctrl-C stops sending; the radio gives up after 150 ms.
Standard library only. Props off for anything but `listen`.
"""
import math, os, statistics, sys, time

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
