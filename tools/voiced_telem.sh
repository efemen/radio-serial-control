#!/bin/zsh
# Hands-on telemetry run with spoken Turkish cues (macOS voice "Yelda"), Mac listening only.
#   tools/voiced_telem.sh <label> [out_dir]      e.g. tools/voiced_telem.sh A-250Hz-1to2 ~/Code/dji-n3-live/private/telemetry
# Cues: 0 s keep still, 3 s keep tilting/turning, 25 s let go and arm (props off!), 31 s disarm, 37 s done.
# Then: python3 tools/analyse_telem.py <csv>
cd "${0:A:h}/.."
OUT_DIR=${2:-.}
OUT=$OUT_DIR/telem-$(date +%Y-%m-%d)-$1.csv
rm -f $OUT
S() { say -v Yelda "$1"; }
( S "Kayıt başlıyor. Drone'u sabit tut."; sleep 3
  S "Şimdi drone'u sürekli eğ ve döndür."; sleep 22
  S "Dur. Drone'u bırak. Şimdi arm et."; sleep 6
  S "Disarm et."; sleep 6
  S "Bitti. Kayıt tamamlandı." ) &
python3 -m radio_serial_control telem 46 $OUT
wait
echo $OUT
