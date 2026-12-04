#!/bin/sh
set -eu
PATH=/usr/bin:/bin
export PATH
here=${0%/*}
case "${1:-}" in
    --help|-h)
        printf 'Usage: ./desk read PATH | list | search QUERY | verify CODE\n'
        exit 0
        ;;
    list) [ "$#" -eq 1 ] ;;
    read|search|verify) [ "$#" -eq 2 ] ;;
    *) printf 'Run ./desk --help\n' >&2; exit 2 ;;
esac
pending=$(mktemp "$here/.desk/req-XXXXXXXX") || exit 1
trap 'rm -f "$pending.tmp" "$pending" "$response"' EXIT
response=${pending%/*}/res-${pending##*/req-}
printf '%s\n%s' "$1" "${2:-}" > "$pending.tmp"
mv "$pending.tmp" "$pending"
attempt=0
while [ "$attempt" -lt 200 ]; do
    if [ -f "$response" ]; then
        {
            read -r status
            cat
        } < "$response"
        exit "$status"
    fi
    attempt=$((attempt + 1))
    sleep 0.05
done
printf '手順書の応答を受け取れませんでした。\n' >&2
exit 1
