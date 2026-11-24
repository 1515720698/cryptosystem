#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C
grep -E '^(PRETTY_NAME|VERSION)=' /etc/os-release
uname -m
gcc --version | sed -n '1p'
make --version | sed -n '1p'
gmssl version
openssl version
make -B build/lab-test
file build/lab-test
ldd build/lab-test | grep libgmssl
result=$(./build/lab-test)
printf '%s\n' "$result"
sm3=$(printf abc | openssl dgst -sm3 | awk '{print $NF}')
sm4=$(printf abc | openssl enc -sm4-cbc \
    -K 0123456789abcdeffedcba9876543210 -iv 000102030405060708090a0b0c0d0e0f |
    od -An -v -tx1 | tr -d ' \n')
printf 'OpenSSL SM3(abc): %s\nOpenSSL SM4-CBC(abc): %s\n' "$sm3" "$sm4"
grep -Fqx "SM3(abc): $sm3" <<<"$result"
grep -Fqx "SM4-CBC(abc): $sm4" <<<"$result"
printf 'OpenSSL SM3/SM4 cross-check: PASS\n'
