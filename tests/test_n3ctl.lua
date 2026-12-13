-- Runs radio/n3ctl.lua against stand-ins for the EdgeTX functions it uses.
--   lua tests/test_n3ctl.lua            (from the repo root)
local script_path = arg[1] or "radio/n3ctl.lua"

local T = 0
function getTime() return T end
local rx, txlog = "", {}
function serialRead(n) local s = rx:sub(1, n); rx = rx:sub(n + 1); return s end
function serialWrite(s) txlog[#txlog + 1] = s end
function getValue(n)
  if n == "Ptch" then return 0.12 elseif n == "RQly" then return 100 elseif n == "RxBt" then return 3.85 end
  return 0
end
local GV, writes = { 0, 0, 0, 0, 0 }, 0
model = { setGlobalVariable = function(i, fm, v)
  assert(fm == 0 and i >= 0 and i <= 4, "bad GVAR index")
  assert(v >= -1024 and v <= 1024 and v == math.floor(v), "GVAR value out of range: " .. tostring(v))
  GV[i + 1] = v; writes = writes + 1
end }
local FM = "ANGL*"
local OUT = { [0] = 11, 22, 33, 44, 1024 }
local LS = { [1] = true, [2] = false }
function getValue(n)
  if n == "Ptch" then return 0.12 elseif n == "RQly" then return 100 elseif n == "RxBt" then return 3.85
  elseif n == "FM" then return FM elseif n == "Curr" then return 1.5 end
  return 0
end
function getOutputValue(i) return OUT[i] or 0 end
function getLogicalSwitchValue(i) return LS[i] end
INVERS, BLINK = 1, 2
lcd = { clear = function() end, drawText = function(_, _, s) assert(type(s) == "string") end }

local s = dofile(script_path)
s.init()
local function step(dt, data, visible)
  T = T + dt; rx = rx .. (data or ""); writes = 0
  if visible then s.run(0) else s.background() end
end
local function tele() local f = {}; for x in txlog[#txlog]:gmatch("[^,\n]+") do f[#f + 1] = x end; return f end
local passed = 0
local function check(cond, what) assert(cond, what); passed = passed + 1 end

step(5)
check(GV[3] == -1024 and GV[5] == 0, "no command: throttle at bottom, heartbeat still")
check(#tele() == 27 and tele()[1] == "T", "telemetry line has 27 fields")
check(tele()[14] == "1" and tele()[15] == "0", "ctl and alarm from L2 and L3")
check(tele()[16] == "11" and tele()[20] == "1024", "channel outputs CH1-CH5")
check(tele()[21] == "ANGL*" and tele()[22] == "1.5", "flight mode text and current")
FM = "A,B"; step(5); check(tele()[21] == "AB" and #tele() == 27, "commas removed from flight mode")
FM = 0; step(5); check(tele()[21] == "-", "no telemetry: flight mode '-'")

step(5, "S,1,1000,0,0,0\n")
check(GV[1] == 256 and GV[3] == -512 and GV[5] == 100, "full roll scaled by 25 %, mid throttle maps to -50 %, heartbeat steps")

step(5, "S,2,1000,0,0,0\n", true)
check(GV[5] == 200, "run() (screen visible) does the same work")
step(0)
check(GV[5] == 300, "a second call in the same tick still moves the heartbeat")

step(5, "S,3,0,-1000,0,0\nS,4,0,0,1000,-500\nS,5,1")
check(GV[3] == 0 and GV[4] == -128 and tonumber(tele()[3]) == 4, "newest complete line wins")
step(5, "000,0,0,0\n")
check(GV[1] == 256 and tonumber(tele()[3]) == 5, "a line split across reads is joined")

step(5, "garbage\n")
check(tonumber(tele()[13]) == 1, "garbage counted as bad")
local beat = GV[5]
step(5); step(5)
check(GV[5] ~= beat, "still fresh at 150 ms")
beat = GV[5]
step(5)
check(GV[5] == beat and GV[3] == -1024 and GV[1] == 0, "stale after 150 ms: heartbeat stops, outputs neutral")
step(5)
check(writes == 0, "no GVAR writes while stale (the model can save to SD)")

step(5, "S,9,5000,-5000,-5000,0\n")
check(GV[1] == 256 and GV[2] == -256 and GV[3] == -1024, "out-of-range values are clamped")

for i = 1, 25 do step(5, "S," .. (10 + i) .. ",0,0,-1000,0\n") end
check(GV[5] >= -1000 and GV[5] <= 1000, "heartbeat wraps within range")

print(string.format("n3ctl.lua: %d checks passed", passed))
