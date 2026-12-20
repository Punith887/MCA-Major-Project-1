source readiness2/lib
test -e "$w/activated"; test ! -e "$w/close"
sudo test -f "$stop"
on up -d --no-deps --pull never --no-build restart-broker backend
bind on
bash readiness2/barrier.sh prepared 1020
