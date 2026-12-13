"""Serial link to the n3ctl script on an EdgeTX radio (macOS, standard library only).

Mac -> radio:  S,<seq>,<roll>,<pitch>,<thr>,<yaw>\\n   values -1000..1000
Radio -> Mac:  T,<t10ms>,<seq>,<age10ms>,<gap10ms>,<ptch>,<roll>,<yaw>,<rxbt>,<rqly>[,<rxBytes>,<good>,<bad>
               [,<ctl>,<alarm>,<ch1>..<ch5>,<fm>,<curr>,<capa>,<bat%>,<1rss>,<rsnr>,<tpwr>]]\\n
"""
import glob
import os
import select
import termios
import time

PORT_GLOB = "/dev/cu.usbmodem*"


class RadioNotFound(OSError):
    pass


def find_port():
    """Return the first USB modem port, or None."""
    found = sorted(glob.glob(PORT_GLOB))
    return found[0] if found else None


def open_port(path=None):
    """Open the radio's USB serial port raw and non-blocking. Returns (fd, path)."""
    path = path or find_port()
    if path is None:
        raise RadioNotFound("Radio not found: plug it in and choose USB Serial (VCP).")
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    a = termios.tcgetattr(fd)
    a[0] = 0
    a[1] = 0
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[3] = 0
    a[4] = a[5] = termios.B115200  # ignored by USB CDC, set anyway
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd, path


class Link:
    """Sends commands, parses telemetry lines, keeps timing statistics."""

    def __init__(self, fd):
        self.fd = fd
        self.buf = b""
        self.seq = 0
        self.sent = {}       # seq -> send time
        self.rtts = []       # seconds, command sent -> radio reports that seq
        self.gaps = []       # script run gaps, ms
        self.ages = []       # command age seen by the script, ms
        self.lines = 0
        self.bad = 0
        self.last = None     # newest telemetry as a dict
        self.last_rx = None  # time of the newest telemetry line
        self.on_line = None  # optional callback(now, telemetry dict)

    def send(self, roll=0, pitch=0, thr=-1000, yaw=0):
        """Send one command. Values -1000..1000; thr -1000 is the bottom of the allowed range."""
        self.seq = (self.seq + 1) % 100000
        v = [max(-1000, min(1000, int(round(x)))) for x in (roll, pitch, thr, yaw)]
        os.write(self.fd, ("S,%d,%d,%d,%d,%d\n" % (self.seq, *v)).encode())
        self.sent[self.seq] = time.monotonic()
        if len(self.sent) > 500:
            for k in sorted(self.sent)[:250]:
                del self.sent[k]

    def poll(self, timeout):
        """Read what has arrived, waiting up to timeout seconds. Raises OSError if the port is gone."""
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return
        if not data:  # readable but empty: the device went away
            raise OSError(6, "device gone")
        self.buf += data
        now = time.monotonic()
        *lines, self.buf = self.buf.split(b"\n")
        for raw in lines:
            self.handle(raw.decode(errors="replace").strip(), now)

    def handle(self, line, now):
        f = line.split(",")
        if len(f) not in (10, 13, 27) or f[0] != "T":
            if line:
                self.bad += 1
            return
        try:
            _t10, seq, age, gap = (int(x) for x in f[1:5])
            ptch, roll, yaw, rxbt = (float(x) for x in f[5:9])
            rqly = int(f[9])
            rx = [int(x) for x in f[10:13]] or [0, 0, 0]
            extra = {}
            if len(f) == 27:
                extra = dict(ctl=f[13] == "1", alarm=f[14] == "1",
                             ch=[int(x) for x in f[15:20]], fm=f[20], curr=float(f[21]),
                             capa=int(f[22]), batpct=int(f[23]), rss1=int(f[24]),
                             rsnr=int(f[25]), tpwr=int(f[26]))
        except ValueError:
            self.bad += 1
            return
        self.lines += 1
        self.last_rx = now
        self.gaps.append(gap * 10)
        self.ages.append(age * 10)
        if seq in self.sent:
            self.rtts.append(now - self.sent.pop(seq))
        self.last = dict(t10=_t10, seq=seq, age_ms=age * 10, gap_ms=gap * 10, ptch=ptch,
                         roll=roll, yaw=yaw, rxbt=rxbt, rqly=rqly, rx=rx, **extra)
        if self.on_line is not None:
            self.on_line(now, self.last)


class Radio:
    """What other code should use.

        with Radio() as radio:
            radio.send(roll=100)      # call at about 50 Hz while in control
            radio.poll(0.02)
            print(radio.telemetry)    # dict or None; attitude in radians

    Stop calling send() and the radio hands the sticks back within about 0.25 s.
    """

    def __init__(self, path=None):
        self.fd, self.path = open_port(path)
        self.link = Link(self.fd)

    def send(self, roll=0, pitch=0, thr=-1000, yaw=0):
        self.link.send(roll=roll, pitch=pitch, thr=thr, yaw=yaw)

    def poll(self, timeout=0.0):
        self.link.poll(timeout)

    @property
    def telemetry(self):
        return self.link.last

    @property
    def telemetry_age(self):
        """Seconds since the last telemetry line, or None."""
        t = self.link.last_rx
        return None if t is None else time.monotonic() - t

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
