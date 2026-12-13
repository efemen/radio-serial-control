-- n3ctl: Mac -> radio stick override over USB serial.
-- EdgeTX telemetry script for the RadioMaster Pocket (EdgeTX 2.10.0). The stock
-- Pocket firmware has no Lua mix scripts, so this writes GVARs and the model's
-- mixes read them.
--
-- Copy to /SCRIPTS/TELEMETRY/n3ctl.lua. Model screen 1 = Script "n3ctl".
-- Needs System > Hardware > USB-VCP = LUA, and "USB Serial (VCP)" chosen when plugging in.
--
-- Mac sends lines:  S,<seq>,<roll>,<pitch>,<thr>,<yaw>\n   values -1000..1000
-- Radio sends:      T,<t10ms>,<seq>,<age10ms>,<gap10ms>,<ptch>,<roll>,<yaw>,<rxbt>,<rqly>,<rxBytes>,<good>,<bad>,
--                     <ctl>,<alarm>,<ch1>,<ch2>,<ch3>,<ch4>,<ch5>,<fm>,<curr>,<capa>,<bat%>,<1rss>,<rsnr>,<tpwr>\n
--   ctl = L2 (Mac in control), alarm = L3, chN = channel outputs -1024..1024, fm = flight mode text
--
-- GV1..GV4 = roll, pitch, throttle, yaw (-1024..1024). GV5 = heartbeat.
-- The heartbeat steps every run while commands are fresh and stops when they are not.
-- Logical switch L1 "|d|>=x, GV5, 50" is the watchdog: it also goes false when this
-- script crashes or is unloaded (opening any tool script unloads it).

local STALE = 15               -- 10 ms ticks without a valid command before giving up
local LIM = 50                 -- max roll/pitch/yaw, % of full stick (50 = about 10° of tilt; 13 Dec, was 25)
local THR_LO, THR_HI = -100, 10 -- throttle range the Mac may use, % (-100 = stick bottom; ceiling 49 % after the curve, was 0)

local GV_ROLL, GV_PTCH, GV_THR, GV_YAW, GV_BEAT = 0, 1, 2, 3, 4
local FM = 0

local buf = ""
local seq, roll, pitch, thr, yaw = 0, 0, 0, 0, 0
local lastCmd = -1000
local lastRun = 0
local lastGap = 0
local beat = 0
local gvLast = {}
local out = { 0, 0, -1024, 0 }
local rxBytes, good, bad = 0, 0, 0

local function clamp(v, lo, hi)
  if v < lo then return lo elseif v > hi then return hi end
  return v
end

local function setGv(i, v)
  if gvLast[i] ~= v then
    model.setGlobalVariable(i, FM, v)
    gvLast[i] = v
  end
end

local function tele(name)
  local v = getValue(name)
  if type(v) ~= "number" then return 0 end
  return v
end

local function fmText()
  local v = getValue("FM")
  if type(v) ~= "string" or v == "" then return "-" end
  return (string.gsub(v, "[,\r\n]", ""))
end

local function lsw(i)
  if getLogicalSwitchValue(i) then return 1 end
  return 0
end

local function parse(line)
  local f = {}
  for x in string.gmatch(line, "[^,]+") do f[#f + 1] = x end
  if #f ~= 6 or f[1] ~= "S" then return false end
  local n = {}
  for i = 2, 6 do
    n[i] = tonumber(f[i])
    if n[i] == nil then return false end
  end
  seq = math.floor(n[2])
  roll, pitch = clamp(n[3], -1000, 1000), clamp(n[4], -1000, 1000)
  thr, yaw = clamp(n[5], -1000, 1000), clamp(n[6], -1000, 1000)
  return true
end

local function work()
  local now = getTime()
  lastGap = now - lastRun
  lastRun = now

  -- Drain the receive buffer, keep only the newest complete line.
  for _ = 1, 8 do
    local s = serialRead(64)
    if s == nil or s == "" then break end
    rxBytes = rxBytes + #s
    buf = buf .. s
  end
  local newest = nil
  for line in string.gmatch(buf, "([^\r\n]*)[\r\n]") do
    if line ~= "" then newest = line end
  end
  buf = string.match(buf, "[^\r\n]*$") or ""
  if #buf > 64 then buf = "" end
  if newest ~= nil then
    if parse(newest) then
      lastCmd = now
      good = good + 1
    else
      bad = bad + 1
    end
  end

  local age = now - lastCmd
  local fl = math.floor
  if age <= STALE then
    local k = LIM * 1024 / 100000
    local lo, hi = THR_LO * 1024 / 100, THR_HI * 1024 / 100
    out[1] = fl(roll * k)
    out[2] = fl(pitch * k)
    out[3] = fl(lo + (thr + 1000) * (hi - lo) / 2000)
    out[4] = fl(yaw * k)
    beat = beat + 100
    if beat > 1000 then beat = -1000 end
  else
    out[1], out[2], out[3], out[4] = 0, 0, -1024, 0
  end
  setGv(GV_ROLL, out[1])
  setGv(GV_PTCH, out[2])
  setGv(GV_THR, out[3])
  setGv(GV_YAW, out[4])
  setGv(GV_BEAT, beat)

  serialWrite(string.format("T,%d,%d,%d,%d,%.3f,%.3f,%.3f,%.2f,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%s,%.1f,%d,%d,%d,%d,%d\n",
    fl(now), fl(seq), fl(clamp(age, 0, 9999)), fl(lastGap),
    tele("Ptch"), tele("Roll"), tele("Yaw"), tele("RxBt"), fl(tele("RQly")),
    rxBytes % 1000000, good % 1000000, bad % 1000000,
    lsw(1), lsw(2), getOutputValue(0), getOutputValue(1), getOutputValue(2), getOutputValue(3), getOutputValue(4),
    fmText(), tele("Curr"), fl(tele("Capa")), fl(tele("Bat%")), fl(tele("1RSS")), fl(tele("RSNR")), fl(tele("TPWR"))))
  return age
end

local function init()
  lastRun = getTime()
end

local function background()
  work()
end

local function run(event)
  local age = work()
  lcd.clear()
  lcd.drawText(1, 1, "N3 CTL", INVERS)
  if age <= STALE then
    lcd.drawText(50, 1, "MAC LINK OK")
  else
    lcd.drawText(50, 1, "no Mac", BLINK)
  end
  lcd.drawText(1, 14, string.format("R %5d  P %5d", out[1], out[2]))
  lcd.drawText(1, 24, string.format("T %5d  Y %5d", out[3], out[4]))
  lcd.drawText(1, 36, string.format("age %d ms  gap %d ms", math.floor(clamp(age, 0, 9999) * 10), math.floor(lastGap * 10)))
  lcd.drawText(1, 48, string.format("%s  %s  ok %d", fmText(), lsw(1) == 1 and "MAC" or "pilot", good % 100000))
  return 0
end

return { init = init, background = background, run = run }
