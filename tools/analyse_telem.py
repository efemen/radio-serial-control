"""Summarise a telem CSV: attitude update rate while tilting, arm switch -> flight mode delay."""
import csv, statistics, sys
rows = list(csv.DictReader(open(sys.argv[1])))
t = lambda r: float(r["mac_t"])
print("lines %d in %.1f s" % (len(rows), t(rows[-1]) - t(rows[0])))
def updates(keys):
    out, prev = [], None
    for r in rows:
        cur = tuple(r[k] for k in keys)
        if prev is not None and cur != prev: out.append(t(r))
        prev = cur
    return out
# Attitude intervals are measured between 5 s and 30 s (the tilting part of voiced_telem.sh).
for name, keys in (("attitude (ptch,roll,yaw)", ("ptch", "roll", "yaw")), ("battery %", ("batpct",)), ("current", ("curr",))):
    u = updates(keys)
    mov = [x for x in u if 5 <= x <= 30]
    if len(mov) > 2:
        iv = [b - a for a, b in zip(mov, mov[1:])]
        print("%-26s %4d changes; while tilting: %.1f per s, interval median %.0f ms, p95 %.0f ms, max %.0f ms"
              % (name, len(u), len(mov) / 25, statistics.median(iv) * 1000, sorted(iv)[int(.95 * (len(iv) - 1))] * 1000, max(iv) * 1000))
    else:
        print("%-26s %4d changes" % (name, len(u)))
prev = None
for r in rows:
    ch5 = r["ch"].split()[4] if r["ch"] else "?"
    cur = (ch5, r["fm"])
    if prev and cur != prev:
        print("  %6.2f s  arm channel %5s  flight mode %s" % (t(r), ch5, r["fm"]))
    prev = cur
