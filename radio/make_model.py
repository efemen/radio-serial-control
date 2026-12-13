#!/usr/bin/env python3
"""Build the N3 CTL model (EdgeTX 2.10 YAML) from the radio's POCKET model.

  make_model.py <model00.yml> <out.yml>

Copies the source model and changes only this:
  - name "N3 CTL"
  - CH1-CH4 get a second mix line: source GV1-GV4, multiplex Replace, switch L2
  - CH8 (SD, Betaflight beeper) is removed so SD is only the hold switch
  - L1 = |d| >= 50 on GV5 (heartbeat from n3ctl.lua), L2 = L1 AND SD down
  - L3 = SD down AND NOT L1 (pilot asks for the Mac but it is not in control):
    SF1 haptic and SF2 warning sound every second while L3 is on
  - GV1-GV5 named, screen 1 = script n3ctl, the old values screen moves to screen 2
"""
import re, sys

HOLD = "SD2"  # SD down


def mix(dest, src, swtch="NONE", mltpx="ADD", name=""):
    return f""" -
   weight: 100
   destCh: {dest}
   srcRaw: {src}
   carryTrim: 0
   mixWarn: 0
   mltpx: {mltpx}
   offset: 0
   swtch: "{swtch}"
   flightModes: 000000000
   delayUp: 0
   delayDown: 0
   speedUp: 0
   speedDown: 0
   name: "{name}"
"""


LOGICAL = f"""logicalSw: 
   0:
      func: FUNC_ADIFFEGREATER
      def: "gv(4),50"
      andsw: "NONE"
      delay: 0
      duration: 0
   1:
      func: FUNC_AND
      def: "L1,{HOLD}"
      andsw: "NONE"
      delay: 0
      duration: 0
   2:
      func: FUNC_AND
      def: "!L1,{HOLD}"
      andsw: "NONE"
      delay: 0
      duration: 0
"""

SPECIAL = """customFn: 
   0:
      swtch: "L3"
      func: HAPTIC
      def: "3,1,1"
   1:
      swtch: "L3"
      func: PLAY_SOUND
      def: "Wrn1,1,1"
"""

GVARS = """gvars: 
   0:
      name: "Rol"
   1:
      name: "Pit"
   2:
      name: "Thr"
   3:
      name: "Yaw"
   4:
      name: "Hb"
"""


def section(text, key):
    """Return (start, end) of a top-level YAML key's block."""
    m = re.search(rf"^{key}:.*\n", text, re.M)
    if not m:
        raise SystemExit(f"no {key} in source model")
    nxt = re.search(r"^[A-Za-z]", text[m.end():], re.M)
    return m.start(), m.end() + (nxt.start() if nxt else len(text) - m.end())


def main(src, dst):
    t = open(src, newline="").read()
    crlf = "\r\n" in t
    t = t.replace("\r\n", "\n")
    assert t.startswith("semver: 2.10"), "made for EdgeTX 2.10 models"
    for k in ("logicalSw", "gvars", "customFn"):
        assert not re.search(rf"^{k}:", t, re.M), f"source already has {k}, check by hand"

    t = t.replace('header: \n   name: "POCKET"', 'header: \n   name: "N3 CTL"', 1)

    # Mixes: keep existing lines, drop CH8 (SD), add Replace lines after CH1-CH4.
    a, b = section(t, "mixData")
    head, *entries = t[a:b].split("\n -\n")
    assert head == "mixData: ", repr(head)
    out = ["mixData: \n"]
    for e in entries:
        dest = int(re.search(r"destCh: (\d+)", e).group(1))
        if dest == 7:
            assert "srcRaw: SD" in e
            continue
        out.append(" -\n" + e.rstrip("\n") + "\n")
        if dest <= 3:
            out.append(mix(dest, f"gv({dest})", swtch="L2", mltpx="REPL", name="Mac"))
    t = t[:a] + "".join(out) + t[b:]

    # Logical switches go after points; gvars after switchWarningState.
    a, b = section(t, "points")
    t = t[:b] + LOGICAL + SPECIAL + t[b:]
    a, b = section(t, "switchWarningState")
    t = t[:b] + GVARS + t[b:]

    # Screens: script first, old screen 0 becomes screen 1.
    a, b = section(t, "screens")
    old = t[a:b]
    assert old.count("\n   0:") == 1 and "\n   1:" not in old, "expected one screen"
    old = old.replace("screens: \n   0:", "   1:", 1)
    new = ('screens: \n   0:\n      type: SCRIPT\n      u: \n         script: \n'
           '            file: "n3ctl"\n' + old)
    t = t[:a] + new + t[b:]

    if crlf:  # EdgeTX writes CRLF; keep it
        t = t.replace("\n", "\r\n")
    open(dst, "w", newline="").write(t)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
