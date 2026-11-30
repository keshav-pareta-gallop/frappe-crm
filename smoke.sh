#!/usr/bin/env bash
# Smoke checks for the "Stale deals" Dashboard card.
# Usage: BASE_URL=http://host:port ./smoke.sh   (SMOKE_USER / SMOKE_PASSWORD optional)
set -euo pipefail
cd "$(dirname "$0")"

: "${BASE_URL:?BASE_URL must be set}"
BASE_URL="${BASE_URL%/}"
SMOKE_USER="${SMOKE_USER:-Administrator}"
SMOKE_PASSWORD="${SMOKE_PASSWORD:-admin}"

JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT

FAILURES=0
pass() { echo "PASS: $1"; }
fail() {
	echo "FAIL: $1"
	FAILURES=$((FAILURES + 1))
}
check() {
	# check "<description>" <python expression over `d` (the parsed JSON message)> "<json>"
	local desc="$1" expr="$2" json="$3"
	if python3 -c "import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if ($expr) else 1)" "$json"; then
		pass "$desc"
	else
		fail "$desc (got: ${json:0:300})"
	fi
}
message() { python3 -c "import json,sys; print(json.dumps(json.load(sys.stdin).get('message')))"; }
api_get() {
	# api_get <path> [curl -G --data-urlencode args...]
	local path="$1"
	shift
	curl -fsS -b "$JAR" -G "$BASE_URL$path" "$@"
}
create_deal() {
	curl -fsS -b "$JAR" -X POST "$BASE_URL/api/resource/CRM%20Deal" \
		-H 'Content-Type: application/json' -d "$1" |
		python3 -c "import json,sys; print(json.load(sys.stdin)['data']['name'])"
}
stale_count() {
	# stale_count [user]
	local args=(--data-urlencode name=stale_deals --data-urlencode type=number_chart)
	[ -n "${1:-}" ] && args+=(--data-urlencode "user=$1")
	api_get /api/method/crm.api.dashboard.get_chart "${args[@]}" | python3 -c "import json,sys; print(json.load(sys.stdin)['message']['value'])"
}
stale_names() {
	local args=()
	[ -n "${1:-}" ] && args+=(--data-urlencode "user=$1")
	api_get /api/method/crm.api.dashboard.get_stale_deal_names ${args[@]+"${args[@]}"} | message
}

echo "== Login as $SMOKE_USER at $BASE_URL"
curl -fsS -c "$JAR" -X POST "$BASE_URL/api/method/login" \
	--data-urlencode "usr=$SMOKE_USER" --data-urlencode "pwd=$SMOKE_PASSWORD" >/dev/null
pass "login"

echo "== Create test data"
OPEN_DEAL="$(create_deal "{\"deal_owner\": \"$SMOKE_USER\"}")"
pass "created open deal $OPEN_DEAL (status defaults to the first open status)"
WON_STATUS="$(api_get "/api/resource/CRM%20Deal%20Status" --data-urlencode 'filters=[["type","=","Won"]]' |
	python3 -c "import json,sys; d=json.load(sys.stdin)['data']; print(d[0]['name'] if d else '')")"
WON_DEAL=""
if [ -n "$WON_STATUS" ]; then
	WON_DEAL="$(create_deal "{\"deal_owner\": \"$SMOKE_USER\", \"status\": \"$WON_STATUS\"}")"
	pass "created won deal $WON_DEAL ($WON_STATUS)"
fi

echo "== Stale deals card through get_chart (no user, dates omitted)"
CARD="$(api_get /api/method/crm.api.dashboard.get_chart --data-urlencode name=stale_deals --data-urlencode type=number_chart | message)"
check "title is 'Stale deals'" "d['title'] == 'Stale deals'" "$CARD"
check "value is an integer" "isinstance(d['value'], int) and not isinstance(d['value'], bool)" "$CARD"
check "no delta" "'delta' not in d" "$CARD"
check "route opens Deals with stale=1" "d['route']['name'] == 'Deals' and int(d['route']['query']['stale']) == 1" "$CARD"
check "route carries no user when none is given" "'user' not in d['route']['query']" "$CARD"

echo "== Stale deals card through get_chart (user=$SMOKE_USER)"
CARD_USER="$(api_get /api/method/crm.api.dashboard.get_chart --data-urlencode name=stale_deals --data-urlencode type=number_chart --data-urlencode "user=$SMOKE_USER" | message)"
check "title is 'Stale deals'" "d['title'] == 'Stale deals'" "$CARD_USER"
check "value is an integer" "isinstance(d['value'], int) and not isinstance(d['value'], bool)" "$CARD_USER"
check "no delta" "'delta' not in d" "$CARD_USER"
check "route carries stale=1 and the user" "d['route']['name'] == 'Deals' and int(d['route']['query']['stale']) == 1 and d['route']['query']['user'] == '$SMOKE_USER'" "$CARD_USER"

echo "== get_stale_deal_names matches the card count"
COUNT_ALL="$(stale_count)"
COUNT_USER="$(stale_count "$SMOKE_USER")"
NAMES_ALL="$(stale_names)"
NAMES_USER="$(stale_names "$SMOKE_USER")"
check "names (no user) length == card value ($COUNT_ALL)" "len(d) == $COUNT_ALL" "$NAMES_ALL"
check "names (user) length == card value ($COUNT_USER)" "len(d) == $COUNT_USER" "$NAMES_USER"
check "just-created deal $OPEN_DEAL is not stale" "'$OPEN_DEAL' not in d" "$NAMES_ALL"

echo "== Backdate deals 30 days through the database (optional)"
set -a
if [ -f /workspace/.gallop/preview-env.json ]; then eval "$(node -e "const d=require('/workspace/.gallop/preview-env.json')['backend']||{};for(const[k,v]of Object.entries(d))process.stdout.write('export '+k+'='+\"'\"+String(v).split(\"'\").join(\"'\\\\''\")+\"'\"+'\n')" 2>/dev/null)"; fi
set +a

run_sql() {
	# run_sql <mysql sql> <postgres sql>; returns 1 when no usable client/credentials
	local url="${DATABASE_URL:-}"
	case "$url" in
	mysql://* | mariadb://*)
		command -v mysql >/dev/null || return 1
		python3 - "$url" "$1" <<'PY'
import subprocess, sys
from urllib.parse import urlparse, unquote
u = urlparse(sys.argv[1])
cmd = ["mysql", "-h", u.hostname or "127.0.0.1", "-P", str(u.port or 3306), "-u", unquote(u.username or "root"), u.path.lstrip("/"), "-e", sys.argv[2]]
env = {"MYSQL_PWD": unquote(u.password or "")}
import os
sys.exit(subprocess.call(cmd, env={**os.environ, **env}))
PY
		;;
	postgres://* | postgresql://*)
		command -v psql >/dev/null || return 1
		psql "$url" -v ON_ERROR_STOP=1 -qc "$2"
		;;
	*)
		return 1
		;;
	esac
}

backdate() {
	local name="$1"
	run_sql \
		"UPDATE \`tabCRM Deal\` SET creation = NOW() - INTERVAL 30 DAY WHERE name = '$name'; UPDATE \`tabCRM Status Change Log\` SET from_date = NOW() - INTERVAL 30 DAY WHERE parenttype = 'CRM Deal' AND parent = '$name';" \
		"UPDATE \"tabCRM Deal\" SET creation = NOW() - INTERVAL '30 days' WHERE name = '$name'; UPDATE \"tabCRM Status Change Log\" SET from_date = NOW() - INTERVAL '30 days' WHERE parenttype = 'CRM Deal' AND parent = '$name';"
}

if backdate "$OPEN_DEAL"; then
	NEW_COUNT_ALL="$(stale_count)"
	NEW_COUNT_USER="$(stale_count "$SMOKE_USER")"
	NEW_NAMES_USER="$(stale_names "$SMOKE_USER")"
	check "backdated open deal $OPEN_DEAL is now stale" "'$OPEN_DEAL' in d" "$NEW_NAMES_USER"
	check "count (no user) went up by 1" "$NEW_COUNT_ALL == $COUNT_ALL + 1" "null"
	check "count (user) went up by 1" "$NEW_COUNT_USER == $COUNT_USER + 1" "null"
	check "names (user) length == card value" "len(d) == $NEW_COUNT_USER" "$NEW_NAMES_USER"
	if [ -n "$WON_DEAL" ] && backdate "$WON_DEAL"; then
		AFTER_WON="$(stale_count "$SMOKE_USER")"
		check "backdated won deal $WON_DEAL stays excluded" "'$WON_DEAL' not in d and $AFTER_WON == $NEW_COUNT_USER" "$(stale_names "$SMOKE_USER")"
	fi
else
	echo "SKIP: no database credentials or client available; backdating checks skipped"
fi

echo "== Existing dashboard cards still work"
DASH="$(api_get /api/method/crm.api.dashboard.get_dashboard | message)"
for card in total_leads ongoing_deals won_deals stale_deals; do
	check "get_dashboard returns $card with data" "any(i.get('name') == '$card' and i.get('data') for i in d)" "$DASH"
done

echo
if [ "$FAILURES" -gt 0 ]; then
	echo "$FAILURES check(s) failed"
	exit 1
fi
echo "All checks passed"
