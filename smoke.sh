#!/usr/bin/env bash
# Smoke checks for "Task reminders and overdue tracking" against a running Frappe CRM site.
#
#   BASE_URL            site URL (default http://localhost:8000)
#   SMOKE_USER          login user (default Administrator); tasks are assigned to this user
#   SMOKE_PASSWORD      login password (default admin)
#   SMOKE_BENCH_CMD     command prefix that runs bench for the site, used to run the reminder job,
#                       e.g. "bench --site crm.localhost" or
#                       "docker exec crmb-frappe-1 bash -lc 'cd frappe-bench && bench --site crm.localhost'"
#                       When unset, `bench --site $SMOKE_SITE` is used if bench is on PATH; otherwise
#                       the reminder-job checks are skipped (the job has no HTTP endpoint).
set -euo pipefail
cd "$(dirname "$0")"

BASE_URL="${BASE_URL:-http://localhost:8000}"
BASE_URL="${BASE_URL%/}"
SMOKE_USER="${SMOKE_USER:-Administrator}"
SMOKE_PASSWORD="${SMOKE_PASSWORD:-admin}"
SMOKE_SITE="${SMOKE_SITE:-}"
PY="$(command -v python3 || command -v python || true)"
[ -n "$PY" ] || { echo "FAIL: python3 is required to parse JSON"; exit 1; }

JAR="$(mktemp)"
CREATED_FILE="$(mktemp)" # task names, one per line (create_task runs in a subshell)
FAILURES=0
SETTINGS_TOUCHED=0
ORIGINAL_ENABLED=""

pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; FAILURES=$((FAILURES + 1)); }
check() { # check <description> <expected> <actual>
	if [ "$2" == "$3" ]; then pass "$1 (= $3)"; else fail "$1: expected '$2', got '$3'"; fi
}

# json <python expression on `d`> — reads JSON from stdin
json() { "$PY" -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

api() { # api <METHOD> <path> [json body]
	local method="$1" path="$2" body="${3:-}"
	local args=(-sS -b "$JAR" -c "$JAR" -X "$method" "$BASE_URL$path" -H 'Accept: application/json')
	[ -n "$body" ] && args+=(-H 'Content-Type: application/json' --data "$body")
	curl "${args[@]}"
}

urlencode() { "$PY" -c "import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1]))" "$1"; }

frappe_dt() { # frappe_dt <hours from now> -> "YYYY-MM-DD HH:MM:SS"
	"$PY" -c "import datetime,sys; print((datetime.datetime.now()+datetime.timedelta(hours=float(sys.argv[1]))).strftime('%Y-%m-%d %H:%M:%S'))" "$1"
}

bench_cmd() {
	if [ -n "${SMOKE_BENCH_CMD:-}" ]; then
		echo "$SMOKE_BENCH_CMD"
	elif command -v bench >/dev/null 2>&1 && [ -n "$SMOKE_SITE" ]; then
		echo "bench --site $SMOKE_SITE"
	fi
}

run_reminder_job() {
	eval "$(bench_cmd) execute crm.fcrm.doctype.crm_task.crm_task.send_task_reminders" >/dev/null
}

cleanup() {
	set +e
	if [ "$SETTINGS_TOUCHED" = 1 ]; then
		api PUT "/api/resource/FCRM%20Settings/FCRM%20Settings" "{\"enable_task_reminders\": $ORIGINAL_ENABLED}" >/dev/null
	fi
	while read -r name; do
		[ -n "$name" ] || continue
		for n in $(api GET "/api/resource/CRM%20Notification?limit_page_length=100&filters=$(urlencode "[[\"notification_type_doctype\",\"=\",\"CRM Task\"],[\"notification_type_doc\",\"=\",\"$name\"]]")" | json "' '.join(x['name'] for x in d.get('data', []))"); do
			api DELETE "/api/resource/CRM%20Notification/$n" >/dev/null
		done
		api DELETE "/api/resource/CRM%20Task/$name" >/dev/null
	done <"$CREATED_FILE"
	echo "Cleaned up $(grep -c . "$CREATED_FILE" || true) task(s)"
	rm -f "$JAR" "$CREATED_FILE"
}
trap cleanup EXIT

create_task() { # create_task <json body> -> prints the new task name
	local out name
	out="$(api POST "/api/resource/CRM%20Task" "$1")"
	name="$(echo "$out" | json "d.get('data', {}).get('name', '')" 2>/dev/null || true)"
	if [ -z "$name" ]; then
		echo "FAIL: could not create task: $out" >&2
		exit 1
	fi
	echo "$name" >>"$CREATED_FILE"
	echo "$name"
}

task_field() { api GET "/api/resource/CRM%20Task/$1" | json "d['data'].get('$2') or ''"; }

reminder_count() {
	api GET "/api/resource/CRM%20Notification?limit_page_length=100&filters=$(urlencode "[[\"type\",\"=\",\"Reminder\"],[\"notification_type_doctype\",\"=\",\"CRM Task\"],[\"notification_type_doc\",\"=\",\"$1\"]]")" | json "len(d.get('data', []))"
}

overdue_card_value() {
	api POST "/api/method/crm.api.dashboard.get_chart" \
		"{\"name\": \"overdue_tasks\", \"type\": \"number_chart\", \"user\": \"$SMOKE_USER\"}" | json "d['message']['value']"
}

echo "== Smoke: task reminders and overdue tracking on $BASE_URL"

# --- Login -----------------------------------------------------------------------------------
login="$(api POST /api/method/login "{\"usr\": \"$SMOKE_USER\", \"pwd\": \"$SMOKE_PASSWORD\"}")"
if echo "$login" | grep -q '"Logged In"'; then pass "login as $SMOKE_USER"; else fail "login: $login"; exit 1; fi

settings="$(api GET "/api/resource/FCRM%20Settings/FCRM%20Settings")"
ORIGINAL_ENABLED="$(echo "$settings" | json "int(d['data'].get('enable_task_reminders') or 0)")"
DEFAULT_REMINDER="$(echo "$settings" | json "d['data'].get('default_task_reminder') or ''")"
check "FCRM Settings exposes enable_task_reminders" "1" "$ORIGINAL_ENABLED"
check "FCRM Settings default_task_reminder" "1 hour before" "$DEFAULT_REMINDER"

baseline_card="$(overdue_card_value)"
echo "   overdue card baseline for $SMOKE_USER: $baseline_card"

# --- Data ------------------------------------------------------------------------------------
RUN="smoke-$(date +%s)-$RANDOM"
PAST="$(frappe_dt -50)"
FUTURE="$(frappe_dt 72)"

overdue="$(create_task "{\"title\": \"$RUN overdue\", \"status\": \"Todo\", \"assigned_to\": \"$SMOKE_USER\", \"due_date\": \"$PAST\"}")"
done_past="$(create_task "{\"title\": \"$RUN done\", \"status\": \"Done\", \"assigned_to\": \"$SMOKE_USER\", \"due_date\": \"$PAST\"}")"
# Optional fields omitted (no remind_me, status or priority): the settings default must apply
future="$(create_task "{\"title\": \"$RUN future\", \"assigned_to\": \"$SMOKE_USER\", \"due_date\": \"$FUTURE\"}")"
opted_out="$(create_task "{\"title\": \"$RUN opted out\", \"status\": \"Todo\", \"assigned_to\": \"$SMOKE_USER\", \"due_date\": \"$PAST\", \"remind_me\": \"None\"}")"
at_due="$(create_task "{\"title\": \"$RUN at due\", \"status\": \"Todo\", \"assigned_to\": \"$SMOKE_USER\", \"due_date\": \"$PAST\", \"remind_me\": \"At due time\"}")"
# No due date at all: never overdue, no reminder default
no_due="$(create_task "{\"title\": \"$RUN no due\", \"assigned_to\": \"$SMOKE_USER\"}")"
echo "   created tasks: overdue=$overdue done=$done_past future=$future opted_out=$opted_out at_due=$at_due no_due=$no_due"

check "default reminder applied when remind_me is omitted" "$DEFAULT_REMINDER" "$(task_field "$future" remind_me)"
check "explicit 'None' reminder is kept" "None" "$(task_field "$opted_out" remind_me)"
check "explicit 'At due time' reminder is kept" "At due time" "$(task_field "$at_due" remind_me)"
check "task without a due date gets no reminder" "" "$(task_field "$no_due" remind_me)"
check "reminder_sent_at starts empty" "" "$(task_field "$at_due" reminder_sent_at)"

# --- Overdue list filter (get_data) ----------------------------------------------------------
expected_overdue="$(printf '%s\n' "$overdue" "$opted_out" "$at_due" | sort | tr '\n' ' ')"
created_json="$(cat "$CREATED_FILE" | "$PY" -c "import json,sys; print(json.dumps([l.strip() for l in sys.stdin if l.strip()]))")"

list_names() { # list_names <filters json> <view_type>
	api POST "/api/method/crm.api.doc.get_data" \
		"{\"doctype\": \"CRM Task\", \"filters\": $1, \"order_by\": \"modified desc\", \"page_length\": 500, \"default_filters\": {\"overdue\": 1}, \"view\": {\"view_type\": \"$2\"}, \"column_field\": \"status\", \"title_field\": \"title\"}" |
		"$PY" -c "
import json, sys
d = json.load(sys.stdin)['message']
created = set(json.loads(sys.argv[1]))
if d.get('view_type') == 'kanban':
    rows = [r for c in d['data'] for r in c['data']]
else:
    rows = d['data']
print(' '.join(sorted(str(r['name']) for r in rows if str(r['name']) in created)) + ' ')
" "$created_json"
}

check "get_data overdue (list) returns exactly the overdue tasks" "$expected_overdue" "$(list_names '{}' list)"
check "get_data overdue (kanban) returns exactly the overdue tasks" "$expected_overdue" "$(list_names '{}' kanban)"
check "get_data overdue combined with status=Done returns nothing" " " "$(list_names '{"status": "Done"}' list)"
check "get_data overdue combined with a due_date filter still applies the overdue rule" "$expected_overdue" \
	"$(list_names '{"due_date": [">", "2099-01-01"]}' list)"
all_rows="$(api POST "/api/method/crm.api.doc.get_data" \
	'{"doctype": "CRM Task", "filters": {}, "order_by": "modified desc", "page_length": 500, "view": {"view_type": "list"}}')"
check "get_data without the overdue flag lists every task" "$(grep -c . "$CREATED_FILE")" \
	"$(echo "$all_rows" | "$PY" -c "import json,sys; d=json.load(sys.stdin).get('message') or {}; c=set(json.loads(sys.argv[1])); print(sum(1 for r in d.get('data', []) if str(r['name']) in c))" "$created_json")"

# --- Dashboard card --------------------------------------------------------------------------
check "overdue card counts the 3 new overdue tasks" "$((baseline_card + 3))" "$(overdue_card_value)"
dash="$(api POST "/api/method/crm.api.dashboard.get_dashboard" "{\"user\": \"$SMOKE_USER\"}")"
check "get_dashboard includes the overdue_tasks card with the same count" "$((baseline_card + 3))" \
	"$(echo "$dash" | json "next((i['data']['value'] for i in d['message'] if i['name'] == 'overdue_tasks'), 'missing')")"
check "overdue card links to the overdue Tasks list for the user" \
	"{'name': 'Tasks', 'params': {'viewType': 'list'}, 'query': {'overdue': 1, 'assigned_to': '$SMOKE_USER'}}" \
	"$(echo "$dash" | json "next((i['data'].get('route') for i in d['message'] if i['name'] == 'overdue_tasks'), None)")"

# --- Reminder job ----------------------------------------------------------------------------
if [ -z "$(bench_cmd)" ]; then
	echo "SKIP: reminder job checks — send_task_reminders runs from the scheduler and has no HTTP endpoint;"
	echo "      set SMOKE_BENCH_CMD (or SMOKE_SITE with bench on PATH) to run it via 'bench execute'"
else
	run_reminder_job
	run_reminder_job
	check "exactly one reminder for the 'At due time' task after two runs" "1" "$(reminder_count "$at_due")"
	check "exactly one reminder for the overdue task (default reminder) after two runs" "1" "$(reminder_count "$overdue")"
	check "no reminder for the opted-out task" "0" "$(reminder_count "$opted_out")"
	check "no reminder for the Done task" "0" "$(reminder_count "$done_past")"
	check "no reminder yet for the future task" "0" "$(reminder_count "$future")"
	sent_at="$(task_field "$at_due" reminder_sent_at)"
	if [ -n "$sent_at" ]; then pass "reminder_sent_at set ($sent_at)"; else fail "reminder_sent_at not set"; fi

	# Changing the due date clears reminder_sent_at, so the new reminder fires once
	api PUT "/api/resource/CRM%20Task/$at_due" "{\"due_date\": \"$(frappe_dt -49)\"}" >/dev/null
	check "changing the due date clears reminder_sent_at" "" "$(task_field "$at_due" reminder_sent_at)"
	run_reminder_job
	run_reminder_job
	check "changed due date fires exactly one new reminder" "2" "$(reminder_count "$at_due")"

	# Disabling reminders in settings stops all reminders
	SETTINGS_TOUCHED=1
	api PUT "/api/resource/FCRM%20Settings/FCRM%20Settings" '{"enable_task_reminders": 0}' >/dev/null
	api PUT "/api/resource/CRM%20Task/$at_due" "{\"due_date\": \"$(frappe_dt -48)\"}" >/dev/null
	run_reminder_job
	check "no reminder while reminders are disabled" "2" "$(reminder_count "$at_due")"
	check "reminder_sent_at stays empty while disabled" "" "$(task_field "$at_due" reminder_sent_at)"
	api PUT "/api/resource/FCRM%20Settings/FCRM%20Settings" "{\"enable_task_reminders\": $ORIGINAL_ENABLED}" >/dev/null
	SETTINGS_TOUCHED=0

	notif="$(api GET "/api/method/crm.api.notifications.get_notifications")"
	check "reminder notification routes to the Tasks page when the task has no lead/deal" "Tasks #tasks" \
		"$(echo "$notif" | json "next((n['route_name'] + ' ' + n['hash'] for n in d['message'] if n['type'] == 'Reminder' and str(n['notification_type_doc']) == '$at_due'), 'missing')")"
fi

echo "== $FAILURES failure(s)"
[ "$FAILURES" -eq 0 ]
