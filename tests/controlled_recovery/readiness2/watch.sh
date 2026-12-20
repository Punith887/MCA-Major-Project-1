source readiness2/lib
trap 'bash readiness2/restore.sh' EXIT
limit=$(cat "$w/prep-limit")
while true; do
 test ! -e "$w/close" || break
 if test -s "$w/end"; then limit=$(($(cat "$w/end")-190)); fi
 (( $(date +%s)<limit )) || break
 if test -e "$w/ready"; then
  if sudo test -e "$stop"; then break; fi
  test -S "$w/socket/docker.sock" || break
  kill -0 "$(cat "$w/observer.pid")" 2>/dev/null || break
 else
  kill -0 "$(cat "$w/setup.pid")" 2>/dev/null || break
 fi
 sleep 2
done
