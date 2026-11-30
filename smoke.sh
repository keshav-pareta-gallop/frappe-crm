#!/usr/bin/env bash
# Smoke checks for the "Stale deals" Dashboard card (story 7bafbf55).
# Usage: BASE_URL=http://host:port [SMOKE_USER=..] [SMOKE_PASSWORD=..] ./smoke.sh
set -euo pipefail
cd "$(dirname "$0")"

BASE=${BASE_URL:?BASE_URL must be set}
BASE=${BASE%/}
USR=${SMOKE_USER:-Administrator}
PWD_=${SMOKE_PASSWORD:-admin}

JAR=$(mktemp)
OUT=$(mktemp)
trap 'rm -f "$JAR" "$OUT"' EXIT

FAILS=0
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; FAILS=$((FAILS + 1)); }
skip() { echo "SKIP: $*"; }

# json <python expression on `d`> — reads JSON from stdin
json() { python3 -c "import json,sys; d=json.load(sys.stdin); r=($1); print(json.dumps(r) if not isinstance(r,str) else r)"; }

# req METHOD PATH [curl args...] -> body on stdout, non-2xx => exit 1
req() {
	local method=$1 path=$2
	shift 2
	local code
	code=$(curl -sS -o "$OUT" -w '%{http_code}' -b "$JAR" -c "$JAR" -X "$method" \
		-H 'Accept: application/json' "$@" "$BASE$path") || {
		echo "request failed: $method $path" >&2
		return 1
	}
	if [[ $code != 2* ]]; then
		echo "HTTP $code for $method $path: $(head -c 600 "$OUT")" >&2
		return 1
	fi
	cat "$OUT"
}

echo "== Stale deals smoke against $BASE as $USR"

# --- login ------------------------------------------------------------------
req POST /api/method/login --data-urlencode "usr=$USR" --data-urlencode "pwd=$PWD_" >/dev/null ||
	{ echo "FAIL: login"; exit 1; }
pass "login as $USR"

# --- statuses ---------------------------------------------------------------
statuses=$(req GET "/api/resource/CRM%20Deal%20Status?fields=%5B%22name%22,%22type%22%5D&limit_page_length=0")
OPEN_STATUS=$(echo "$statuses" | json "next((s['name'] for s in d['data'] if (s.get('type') or 'Open') not in ('Won','Lost')), '')")
WON_STATUS=$(echo "$statuses" | json "next((s['name'] for s in d['data'] if s.get('type')=='Won'), '')")
if [[ -z $OPEN_STATUS || -z $WON_STATUS ]]; then
	echo "FAIL: need an open and a Won CRM Deal Status (got open='$OPEN_STATUS' won='$WON_STATUS')"
	exit 1
fi
echo "using open status '$OPEN_STATUS', won status '$WON_STATUS'"

# --- data -------------------------------------------------------------------
TAG="smoke-stale-$(date +%s)-$RANDOM"
TODAY=$(date +%Y-%m-%d)
new_deal() {
	local status=$1 extra=${2:-}
	req POST /api/resource/CRM%20Deal -H 'Content-Type: application/json' \
		--data "{\"status\":\"$status\",\"deal_owner\":\"$USR\",\"expected_deal_value\":1000,\"expected_closure_date\":\"$TODAY\",\"probability\":10,\"first_name\":\"$TAG\"$extra}" |
		json "d['data']['name']"
}
OPEN_DEAL=$(new_deal "$OPEN_STATUS") || { echo "FAIL: create open deal"; exit 1; }
WON_DEAL=$(new_deal "$WON_STATUS") || { echo "FAIL: create won deal"; exit 1; }
echo "created open deal $OPEN_DEAL and won deal $WON_DEAL"

# --- backdating (needs DB access) ---------------------------------------------
if [ -f /workspace/.gallop/preview-env.json ]; then
	set -a
	eval "$(node -e "const d=require('/workspace/.gallop/preview-env.json')['backend']||{};for(const[k,v]of Object.entries(d))process.stdout.write('export '+k+'='+\"'\"+String(v).split(\"'\").join(\"'\\\\''\")+\"'\"+'\n')" 2>/dev/null)" || true
	set +a
fi
MYSQL=$(command -v mariadb || command -v mysql || true)
BACKDATED=0
if [[ -n $MYSQL && -n ${APP_DB_NAME:-} ]]; then
	if "$MYSQL" -h "${APP_DB_HOST:-127.0.0.1}" -P "${APP_DB_PORT:-3306}" -u "${APP_DB_USER:-root}" \
		"-p${APP_DB_PASSWORD:-}" "$APP_DB_NAME" -e "
		UPDATE \`tabCRM Deal\` SET creation = NOW() - INTERVAL 20 DAY WHERE name IN ('$OPEN_DEAL','$WON_DEAL');
		UPDATE \`tabCRM Status Change Log\` SET from_date = NOW() - INTERVAL 20 DAY
			WHERE parenttype='CRM Deal' AND parent IN ('$OPEN_DEAL','$WON_DEAL');
		UPDATE \`tabFCRM Note\` SET creation = NOW() - INTERVAL 20 DAY, modified = NOW() - INTERVAL 20 DAY
			WHERE reference_doctype='CRM Deal' AND reference_docname IN ('$OPEN_DEAL','$WON_DEAL');
		UPDATE \`tabCRM Task\` SET creation = NOW() - INTERVAL 20 DAY, modified = NOW() - INTERVAL 20 DAY
			WHERE reference_doctype='CRM Deal' AND reference_docname IN ('$OPEN_DEAL','$WON_DEAL');
		UPDATE \`tabComment\` SET creation = NOW() - INTERVAL 20 DAY
			WHERE reference_doctype='CRM Deal' AND reference_name IN ('$OPEN_DEAL','$WON_DEAL');
	"; then
		BACKDATED=1
		echo "backdated $OPEN_DEAL and $WON_DEAL by 20 days"
	else
		echo "NOTICE: backdating SQL failed"
	fi
else
	echo "NOTICE: no DB client/credentials; stale-positive checks will be skipped"
fi

# --- (a)/(b) get_dashboard ------------------------------------------------------
card_value() { # $1 = dashboard JSON
	echo "$1" | json "[i for i in d['message'] if i.get('name')=='stale_deals'][0]['data']['value']"
}
check_dashboard() { # $1 = label, rest = curl args
	local label=$1
	shift
	local dash
	if ! dash=$(req GET /api/method/crm.api.dashboard.get_dashboard "$@"); then
		fail "(b) get_dashboard $label returned an error"
		return
	fi
	local ok
	ok=$(echo "$dash" | json "(lambda c: len(c)==1 and c[0].get('type')=='number_chart' and (c[0].get('data') or {}).get('title')=='Stale deals' and type((c[0].get('data') or {}).get('value')) is int and 'delta' not in (c[0].get('data') or {}))([i for i in d['message'] if i.get('name')=='stale_deals'])")
	if [[ $ok == true ]]; then
		pass "(a) get_dashboard $label has stale_deals number_chart 'Stale deals' value=$(card_value "$dash")"
	else
		fail "(a) get_dashboard $label stale_deals item wrong: $(echo "$dash" | json "[i for i in d['message'] if i.get('name')=='stale_deals']")"
	fi
	# (f) existing cards keep working
	local others
	others=$(echo "$dash" | json "all(((next(i for i in d['message'] if i['name']==n).get('data') or {}).get('value') is not None) for n in ('total_leads','ongoing_deals','won_deals'))" 2>/dev/null || echo false)
	if [[ $others == true ]]; then
		pass "(f) get_dashboard $label total_leads/ongoing_deals/won_deals return data"
	else
		fail "(f) get_dashboard $label existing cards missing data"
	fi
	LAST_DASH=$dash
}

LAST_DASH=""
check_dashboard "(no user)"
DASH_ALL=$LAST_DASH
check_dashboard "(user=$USR)" -G --data-urlencode "user=$USR"
DASH_USER=$LAST_DASH
check_dashboard "(date range given)" -G --data-urlencode "from_date=2000-01-01" --data-urlencode "to_date=2000-01-31"

# get_chart dispatch also serves the card
if chart=$(req GET /api/method/crm.api.dashboard.get_chart -G --data-urlencode "name=stale_deals" --data-urlencode "type=number_chart") &&
	[[ $(echo "$chart" | json "d['message'].get('title')=='Stale deals'") == true ]]; then
	pass "get_chart name=stale_deals returns the card"
else
	fail "get_chart name=stale_deals"
fi

# --- (c)/(d)/(e) get_stale_deal_names -------------------------------------------
names_for() { # $@ = curl args
	req GET /api/method/crm.api.dashboard.get_stale_deal_names "$@" | json "d['message']"
}
NAMES_ALL=$(names_for) || { fail "(c) get_stale_deal_names (no user) errored"; NAMES_ALL='[]'; }
NAMES_USER=$(names_for -G --data-urlencode "user=$USR") || { fail "(c) get_stale_deal_names user errored"; NAMES_USER='[]'; }

for pair in "no user|$NAMES_ALL|$DASH_ALL" "user=$USR|$NAMES_USER|$DASH_USER"; do
	IFS='|' read -r label names dash <<<"$pair"
	n=$(echo "$names" | json "len(d) if isinstance(d,list) else -1")
	v=$(card_value "$dash" 2>/dev/null || echo "?")
	if [[ $n == "$v" ]]; then
		pass "(c) get_stale_deal_names ($label) length $n == card value $v"
	else
		fail "(c) get_stale_deal_names ($label) length $n != card value $v"
	fi
done

in_list() { echo "$1" | json "'$2' in d"; }
if [[ $(in_list "$NAMES_ALL" "$WON_DEAL") == false && $(in_list "$NAMES_USER" "$WON_DEAL") == false ]]; then
	pass "(d) Won deal $WON_DEAL is not in the stale list"
else
	fail "(d) Won deal $WON_DEAL is in the stale list"
fi

if [[ $BACKDATED == 1 ]]; then
	if [[ $(in_list "$NAMES_ALL" "$OPEN_DEAL") == true && $(in_list "$NAMES_USER" "$OPEN_DEAL") == true ]]; then
		pass "(e) backdated open deal $OPEN_DEAL is stale"
	else
		fail "(e) backdated open deal $OPEN_DEAL missing from stale list"
	fi
	req POST /api/resource/FCRM%20Note -H 'Content-Type: application/json' \
		--data "{\"title\":\"$TAG\",\"content\":\"follow-up\",\"reference_doctype\":\"CRM Deal\",\"reference_docname\":\"$OPEN_DEAL\"}" >/dev/null ||
		fail "(e) could not add note"
	after=$(names_for) || after='[]'
	if [[ $(in_list "$after" "$OPEN_DEAL") == false ]]; then
		pass "(e) after a new note, $OPEN_DEAL is no longer stale"
	else
		fail "(e) $OPEN_DEAL still stale after a new note"
	fi
	dash_after=$(req GET /api/method/crm.api.dashboard.get_dashboard) || dash_after=""
	n_after=$(echo "$after" | json "len(d)")
	v_after=$(card_value "$dash_after" 2>/dev/null || echo "?")
	if [[ $n_after == "$v_after" ]]; then
		pass "(c) after note: list length $n_after == card value $v_after"
	else
		fail "(c) after note: list length $n_after != card value $v_after"
	fi
else
	if [[ $(in_list "$NAMES_ALL" "$OPEN_DEAL") == false ]]; then
		pass "(e) freshly created open deal $OPEN_DEAL is not stale"
	else
		fail "(e) freshly created open deal $OPEN_DEAL is counted as stale"
	fi
	skip "(e) stale-positive / note-clears-staleness checks (no DB access to backdate)"
fi

echo "== done: $FAILS failure(s)"
[[ $FAILS -eq 0 ]]
