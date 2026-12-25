"""How EduCore is running, for ICT: each check says ok, warn or fail, with what to do when it is not ok.

Checks what a university's ICT would otherwise find out from complaints: the scheduler (fee matching, Moodle,
reminders) running, background queues not backing up, jobs and errors in the last day, the latest backup, email
waiting or failing, and connected systems not receiving events. Read only; each check stands alone, so one that
cannot be read is shown as such and the others still are.
"""

import glob
import os

import frappe
from frappe import _
from frappe.utils import add_to_date, now_datetime

OK, WARN, FAIL = "ok", "warn", "fail"
#: a backup older than this is a warning; twice this, a failure
BACKUP_HOURS = 26
QUEUE_WARN = 500


def _check(key: str, label: str, fn) -> dict:
	try:
		status, value, advice = fn()
	except Exception as e:
		status, value, advice = WARN, _("Could not be read"), str(e)[:200]
	return {"key": key, "label": label, "status": status, "value": value, "advice": advice if status != OK else None}


def _scheduler():
	from frappe.utils.scheduler import is_scheduler_inactive

	if is_scheduler_inactive():
		return FAIL, _("Stopped"), _("Fee matching, Moodle sync and reminders wait: run bench enable-scheduler and check the scheduler process")
	last = frappe.db.get_value("Scheduled Job Log", {}, "creation", order_by="creation desc")
	if not last:
		return WARN, _("No jobs run yet"), _("Check that the scheduler process is running")
	if last < add_to_date(now_datetime(), hours=-1):
		return FAIL, _("Last job {0}").format(frappe.utils.pretty_date(last)), _("The scheduler is on but not running jobs: restart the scheduler process")
	return OK, _("Running, last job {0}").format(frappe.utils.pretty_date(last)), None


def _failed_jobs():
	since = add_to_date(now_datetime(), hours=-24)
	failed = frappe.db.count("Scheduled Job Log", {"status": "Failed", "creation": (">", since)})
	if failed:
		jobs = frappe.get_all(
			"Scheduled Job Log", filters={"status": "Failed", "creation": (">", since)}, pluck="scheduled_job_type", distinct=True, limit=5
		)
		return WARN, _("{0} failed in the last day").format(failed), _("Failing: {0}. Their errors are in the Scheduled Job Log").format(", ".join(jobs))
	return OK, _("None failed in the last day"), None


def _queues():
	from frappe.utils.background_jobs import get_queues

	waiting = failed = 0
	for q in get_queues():
		waiting += q.count
		failed += q.failed_job_registry.count
	if waiting > QUEUE_WARN:
		return WARN, _("{0} waiting").format(waiting), _("Background work is backing up: add workers or check for a stuck job")
	if failed:
		return WARN, _("{0} waiting, {1} failed").format(waiting, failed), _("Failed background jobs are listed in RQ Job")
	return OK, _("{0} waiting").format(waiting), None


def _errors():
	since = add_to_date(now_datetime(), hours=-24)
	count = frappe.db.count("Error Log", {"creation": (">", since)})
	if count >= 50:
		return FAIL, _("{0} in the last day").format(count), _("Many errors: read the Error Log for what repeats")
	if count:
		return WARN, _("{0} in the last day").format(count), _("Read the Error Log")
	return OK, _("None in the last day"), None


def _backup():
	files = glob.glob(os.path.join(frappe.get_site_path("private", "backups"), "*-database.sql.gz"))
	if not files:
		return FAIL, _("No backup on this server"), _("Set up daily backups (System Settings or bench backup) and keep a copy off this server")
	newest = max(files, key=os.path.getmtime)
	hours = (now_datetime().timestamp() - os.path.getmtime(newest)) / 3600
	label = _("Latest {0} hours ago").format(int(hours))
	if hours > 2 * BACKUP_HOURS:
		return FAIL, label, _("Backups have stopped: check the scheduler and disk space")
	if hours > BACKUP_HOURS:
		return WARN, label, _("Yesterday's backup is missing")
	return OK, label, None


def _email():
	since = add_to_date(now_datetime(), hours=-24)
	errors = frappe.db.count("Email Queue", {"status": "Error", "creation": (">", since)})
	waiting = frappe.db.count("Email Queue", {"status": "Not Sent", "creation": ("<", add_to_date(now_datetime(), hours=-1))})
	if errors:
		return WARN, _("{0} not sent in the last day").format(errors), _("Check the outgoing email account in Email Account")
	if waiting:
		return WARN, _("{0} waiting over an hour").format(waiting), _("Email is not going out: check the outgoing email account and the scheduler")
	return OK, _("Going out"), None


def _connected():
	failed = frappe.db.count("Integration Event", {"status": "Failed"})
	stuck = frappe.db.count("Integration Event", {"status": "Pending", "next_try_on": ("<", add_to_date(now_datetime(), hours=-1))})
	if failed:
		return WARN, _("{0} events not received").format(failed), _("Integrations, Connected systems: send them again once the system is back")
	if stuck:
		return WARN, _("{0} events waiting over an hour").format(stuck), _("Check that the scheduler is running")
	return OK, _("All received"), None


def _moodle():
	from educore.learning import moodle

	s = moodle.settings()
	if not s.moodle_enabled:
		return OK, _("Not connected"), None
	if s.last_sync_on and s.last_sync_on < add_to_date(now_datetime(), hours=-3):
		return WARN, _("Last sync {0}").format(frappe.utils.pretty_date(s.last_sync_on)), _("The hourly sync has not run: check the scheduler")
	if s.last_sync_result and "fail" in (s.last_sync_result or "").lower():
		return WARN, s.last_sync_result[:120], _("Integrations, Moodle: the classes that failed are listed there")
	return OK, _("Synced {0}").format(frappe.utils.pretty_date(s.last_sync_on)) if s.last_sync_on else _("Connected"), None


CHECKS = (
	("scheduler", "Scheduler", _scheduler),
	("jobs", "Scheduled jobs", _failed_jobs),
	("queues", "Background queues", _queues),
	("errors", "Errors", _errors),
	("backup", "Backups", _backup),
	("email", "Email", _email),
	("connected", "Connected systems", _connected),
	("moodle", "Moodle", _moodle),
)


def report() -> dict:
	checks = [_check(key, _(label), fn) for key, label, fn in CHECKS]
	worst = FAIL if any(c["status"] == FAIL for c in checks) else WARN if any(c["status"] == WARN for c in checks) else OK
	versions = {app: frappe.get_attr(f"{app}.__version__") for app in frappe.get_installed_apps() if _has_version(app)}
	return {"status": worst, "checks": checks, "versions": versions, "checked_on": str(now_datetime())}


def _has_version(app: str) -> bool:
	try:
		frappe.get_attr(f"{app}.__version__")
		return True
	except Exception:
		return False
