#!/usr/bin/env bash
# Smoke checks for "Task reminders and overdue tracking" against a running Frappe CRM site.
#   BASE_URL        site root, e.g. http://crm.test:8000 (required)
#   ADMIN_USER      default Administrator (must be a System Manager)
#   ADMIN_PASSWORD  default admin
set -euo pipefail

BASE_URL="${BASE_URL:?BASE_URL must point to a running Frappe CRM site}"
BASE_URL="${BASE_URL%/}"
ADMIN_USER="${ADMIN_USER:-Administrator}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"

WORK="$(mktemp -d)"
JAR="$WORK/cookies.txt"
FAILURES=0
CREATED_TASKS=()
ORIG_ENABLE=""
ORIG_DEFAULT=""
SUFFIX="$(date +%s)-$$"

pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; FAILURES=$((FAILURES + 1)); }

# json <expr> : evaluate a python expression against the JSON on stdin (bound to `d`)
json() { python3 -c 'import json,sys; d=json.load(sys.stdin); r=eval(sys.argv[1]); print("" if r is None else r)' "$1"; }
urlenc() { python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"; }

api() { # api METHOD PATH [JSON_BODY]
	local method="$1" path="$2" body="${3:-}"
	if [ -n "$body" ]; then
		curl -sS -b "$JAR" -c "$JAR" -X "$method" -H 'Content-Type: application/json' \
			-H 'Accept: application/json' --data "$body" "$BASE_URL$path" || echo '{"exc_type":"curl request failed"}'
	else
		curl -sS -b "$JAR" -c "$JAR" -X "$method" -H 'Accept: application/json' "$BASE_URL$path" ||
			echo '{"exc_type":"curl request failed"}'
	fi
}

set_setting() { # set_setting FIELD VALUE
	api POST /api/method/frappe.client.set_value \
		"$(python3 -c 'import json,sys; print(json.dumps({"doctype":"FCRM Settings","name":"FCRM Settings","fieldname":sys.argv[1],"value":sys.argv[2]}))' "$1" "$2")" >/dev/null
}

count_reminders() { # count_reminders TASK_NAME
	local filters
	filters="$(python3 -c 'import json,sys; print(json.dumps({"type":"Reminder","notification_type_doctype":"CRM Task","notification_type_doc":sys.argv[1]}))' "$1")"
	api GET "/api/method/frappe.client.get_count?doctype=$(urlenc 'CRM Notification')&filters=$(urlenc "$filters")" | json 'd.get("message")'
}

cleanup() {
	set +e
	for t in "${CREATED_TASKS[@]:-}"; do
		[ -z "$t" ] && continue
		local filters names
		filters="$(python3 -c 'import json,sys; print(json.dumps({"notification_type_doctype":"CRM Task","notification_type_doc":sys.argv[1]}))' "$t")"
		names="$(api GET "/api/resource/$(urlenc 'CRM Notification')?filters=$(urlenc "$filters")&limit_page_length=0" |
			json '"\n".join(r["name"] for r in d.get("data", []))' 2>/dev/null)"
		for n in $names; do api DELETE "/api/resource/$(urlenc 'CRM Notification')/$(urlenc "$n")" >/dev/null; done
		api DELETE "/api/resource/$(urlenc 'CRM Task')/$(urlenc "$t")" >/dev/null
	done
	[ -n "$ORIG_ENABLE" ] && set_setting enable_task_reminders "$ORIG_ENABLE"
	[ -n "$ORIG_DEFAULT" ] && set_setting default_task_reminder "$ORIG_DEFAULT"
	echo "Cleaned up ${#CREATED_TASKS[@]} task(s) and their notifications; settings restored."
	rm -rf "$WORK"
}
trap cleanup EXIT

fmt_dt() { # fmt_dt DAYS_OFFSET -> 'YYYY-MM-DD HH:MM:SS'
	python3 -c 'import datetime,sys; print((datetime.datetime.now()+datetime.timedelta(days=int(sys.argv[1]))).strftime("%Y-%m-%d %H:%M:%S"))' "$1"
}

create_task() { # create_task JSON -> task name
	local out name
	out="$(api POST "/api/resource/$(urlenc 'CRM Task')" "$1")"
	name="$(echo "$out" | json 'd.get("data", {}).get("name")' 2>/dev/null || true)"
	if [ -z "$name" ]; then
		echo "Task creation failed: $out" >&2
		return 1
	fi
	CREATED_TASKS+=("$name")
	echo "$name"
}

echo "== Smoke: task reminders & overdue tracking @ $BASE_URL"

# 1. Login
login="$(curl -sS -c "$JAR" -X POST -H 'Content-Type: application/json' \
	--data "$(python3 -c 'import json,sys; print(json.dumps({"usr":sys.argv[1],"pwd":sys.argv[2]}))' "$ADMIN_USER" "$ADMIN_PASSWORD")" \
	"$BASE_URL/api/method/login" 2>&1 || true)"
if echo "$login" | grep -q '"message"'; then pass "login as $ADMIN_USER"; else
	fail "login as $ADMIN_USER: $login"
	exit 1
fi

# 2. Schema: settings fields
settings="$(api GET "/api/resource/$(urlenc 'FCRM Settings')/$(urlenc 'FCRM Settings')")"
ORIG_ENABLE="$(echo "$settings" | json 'd["data"].get("enable_task_reminders")' 2>/dev/null || true)"
ORIG_DEFAULT="$(echo "$settings" | json 'd["data"].get("default_task_reminder")' 2>/dev/null || true)"
if echo "$settings" | json '"enable_task_reminders" in d["data"] and "default_task_reminder" in d["data"]' | grep -q True; then
	pass "FCRM Settings has enable_task_reminders ($ORIG_ENABLE) and default_task_reminder ($ORIG_DEFAULT)"
else
	fail "FCRM Settings is missing the reminder fields"
fi
[ "$ORIG_ENABLE" = "1" ] || set_setting enable_task_reminders 1
[ "$ORIG_DEFAULT" = "1 hour before" ] || set_setting default_task_reminder "1 hour before"
echo "  (reminders enabled, default reminder = 1 hour before for this run)"

# 3. Seed tasks
OVERDUE="$(create_task "$(python3 -c 'import json,sys; print(json.dumps({"title":"E2E Task smoke overdue "+sys.argv[1],"status":"Todo","priority":"Low","due_date":sys.argv[2],"assigned_to":sys.argv[3],"remind_before":"None"}))' "$SUFFIX" "$(fmt_dt -1)" "$ADMIN_USER")")"
pass "created overdue task $OVERDUE (due yesterday, Todo, remind None)"

# remind_before deliberately omitted -> default must apply
DEFAULTED="$(create_task "$(python3 -c 'import json,sys; print(json.dumps({"title":"E2E Task smoke default "+sys.argv[1],"status":"Todo","priority":"Low","due_date":sys.argv[2]}))' "$SUFFIX" "$(fmt_dt 7)")")"
task="$(api GET "/api/resource/$(urlenc 'CRM Task')/$DEFAULTED")"
if echo "$task" | json '"remind_before" in d["data"] and "reminder_sent_at" not in [k for k in d["data"] if d["data"][k]]' | grep -q True; then
	pass "CRM Task has remind_before; reminder_sent_at empty on new task"
else
	fail "CRM Task schema/fresh state wrong: $task"
fi
rb="$(echo "$task" | json 'd["data"].get("remind_before")')"
if [ "$rb" = "1 hour before" ]; then pass "omitted remind_before + future due date -> default '1 hour before'"; else
	fail "expected default remind_before '1 hour before', got '$rb'"
fi

DUE="$(create_task "$(python3 -c 'import json,sys; print(json.dumps({"title":"E2E Task smoke at due "+sys.argv[1],"status":"Todo","priority":"Low","due_date":sys.argv[2],"assigned_to":sys.argv[3],"remind_before":"At due time"}))' "$SUFFIX" "$(fmt_dt -2)" "$ADMIN_USER")")"
pass "created past-due task $DUE (remind 'At due time', assigned to $ADMIN_USER)"

# 4. Reminder job: exactly once
for run in 1 2; do
	out="$(api POST /api/method/crm.fcrm.doctype.crm_task.crm_task.send_task_reminders)"
	if echo "$out" | grep -q '"exc_type"'; then fail "send_task_reminders run $run raised: $out"; fi
	c="$(count_reminders "$DUE")"
	if [ "$c" = "1" ]; then pass "after job run $run: exactly 1 Reminder notification for $DUE"; else
		fail "after job run $run: expected 1 Reminder for $DUE, got '$c'"
	fi
done
c="$(count_reminders "$OVERDUE")"
if [ "$c" = "0" ]; then pass "task with remind_before=None got no reminder"; else fail "remind None task got $c reminders"; fi
sent="$(api GET "/api/resource/$(urlenc 'CRM Task')/$DUE" | json 'd["data"].get("reminder_sent_at")')"
if [ -n "$sent" ]; then pass "reminder_sent_at set on $DUE ($sent)"; else fail "reminder_sent_at not set on $DUE"; fi

# 5. Dashboard overdue card
chart="$(api GET "/api/method/crm.api.dashboard.get_chart?name=overdue_tasks&type=number_chart")"
val="$(echo "$chart" | json 'd["message"].get("value")' 2>/dev/null || true)"
title="$(echo "$chart" | json 'd["message"].get("title")' 2>/dev/null || true)"
if [ -n "$val" ] && [ "$val" -ge 2 ] 2>/dev/null; then pass "get_chart(overdue_tasks) '$title' value=$val (>= 2 seeded)"; else
	fail "get_chart(overdue_tasks) expected value >= 2, got: $chart"
fi
chart_u="$(api GET "/api/method/crm.api.dashboard.get_chart?name=overdue_tasks&type=number_chart&user=$(urlenc "$ADMIN_USER")")"
val_u="$(echo "$chart_u" | json 'd["message"].get("value")' 2>/dev/null || true)"
if [ -n "$val_u" ] && [ "$val_u" -ge 2 ] && [ "$val_u" -le "$val" ] 2>/dev/null; then
	pass "get_chart(overdue_tasks, user=$ADMIN_USER) value=$val_u (2..$val)"
else
	fail "user-filtered overdue count wrong: $chart_u"
fi

# 6. Notifications API
notif="$(api GET /api/method/crm.api.notifications.get_notifications)"
check="$(echo "$notif" | python3 -c 'import json,sys
d=json.load(sys.stdin)["message"]; t=sys.argv[1]
m=[n for n in d if n.get("type")=="Reminder" and n.get("task_name")==t]
print("ok" if len(m)==1 and m[0].get("hash")=="#tasks" and "is due at" in (m[0].get("notification_text") or "") else "bad %r" % m)' "$DUE" 2>&1 || true)"
if [ "$check" = "ok" ]; then pass "get_notifications returns the Reminder with hash '#tasks' and task_name=$DUE"; else
	fail "get_notifications reminder check: $check"
fi

echo "== Done: $FAILURES failure(s)"
[ "$FAILURES" -eq 0 ]
