"""Integrations, for ICT: connecting Moodle (educore.learning.moodle) and, with single sign-on, letting people sign in to
Moodle with EduCore (educore.learning.moodle_sso). The token is written, never read back."""

import urllib.parse

import frappe
from frappe import _

from educore.learning import moodle, moodle_sso
from educore.institution import money

ICT_ROLES = ("System Manager",)
SSO = "Single sign-on"
FIELDS = ("moodle_enabled", "moodle_url", "sign_in", "campus_categories", "student_role_id", "teacher_role_id", "suspend_leavers")


def _require():
	if not set(frappe.get_roles()) & set(ICT_ROLES):
		frappe.throw(_("Integrations are set up by ICT"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def settings() -> dict:
	_require()
	s = moodle.settings()
	classes = frappe.get_all(
		"Student Group",
		filters={"group_based_on": "Course", "disabled": 0},
		fields=["name", "educore_moodle_course_id", "educore_moodle_synced_on", "educore_moodle_error"],
	)
	return {
		"moodle": {
			**{f: s.get(f) for f in FIELDS if f != "suspend_leavers"},
			# leavers' Moodle accounts suspended once a day (educore.learning.moodle.suspend_leavers)
			"suspend_leavers": 0 if s.get("keep_leavers_active") else 1,
			"has_token": bool(s.get_password("moodle_token", raise_exception=False)),
			"last_sync_on": str(s.last_sync_on) if s.last_sync_on else None,
			"last_sync_result": s.last_sync_result,
		},
		"classes": {
			"total": len(classes),
			"in_moodle": sum(1 for c in classes if c.educore_moodle_course_id and not c.educore_moodle_error),
			"failed": [{"name": c.name, "error": c.educore_moodle_error} for c in classes if c.educore_moodle_error],
		},
		"sign_in_options": ["Single sign-on", "Moodle password"],
		# with single sign-on: what ICT gives Moodle (docs/integrations/moodle.md)
		"sso": moodle_sso.details() if s.sign_in == SSO else None,
	}


@frappe.whitelist(methods=["POST"])
def save(data: dict | str) -> dict:
	_require()
	data = frappe.parse_json(data)
	s = moodle.settings()
	before = (s.moodle_url or "").strip().rstrip("/")
	for field in FIELDS:
		if field == "suspend_leavers":
			if field in data:
				s.keep_leavers_active = 0 if data[field] in (1, "1", True, "true") else 1
		elif field in data:
			s.set(field, data[field])
	if data.get("moodle_token"):
		s.moodle_token = data["moodle_token"].strip()
	url = (s.moodle_url or "").strip().rstrip("/")
	if url and not url.startswith("https://") and not frappe.conf.developer_mode:
		frappe.throw(_("Use the Moodle address with https://"))
	s.moodle_url = url or None
	if s.moodle_enabled and not (s.moodle_url and (data.get("moodle_token") or s.get_password("moodle_token", raise_exception=False))):
		frappe.throw(_("Give the Moodle address and web service token before connecting"))
	s.save(ignore_permissions=True)
	if before and before != (s.moodle_url or ""):
		moodle.forget_user_ids()  # another Moodle site: its users have other ids
	# single sign-on: Moodle a trusted client of EduCore's sign-in, sending people back to its address
	if s.sign_in == SSO and s.moodle_url:
		moodle_sso.ensure_client(s.moodle_url)
	else:
		moodle_sso.remove_client()
	return settings()


@frappe.whitelist(methods=["POST"])
def test(url: str | None = None, token: str | None = None) -> dict:
	"""Try the address and token (those typed, or those saved)"""
	_require()
	try:
		return {"ok": True, **moodle.test_connection(url, token)}
	except Exception as e:
		return {"ok": False, "error": str(e)}


@frappe.whitelist(methods=["POST"])
def sync_now() -> dict:
	"""Sync every class now, in the background"""
	_require()
	if not moodle.settings().moodle_enabled:
		frappe.throw(_("Connect Moodle first"))
	frappe.enqueue("educore.learning.moodle.sync_all", queue="long", job_id="educore-moodle-sync", deduplicate=True, force=True)
	return {"queued": True}


# --- paying online: DPO (educore.finance.online_payments) ------------------------------------------------

PAY_FIELDS = ("enabled", "test_mode", "service_type", "currency", "time_limit_hours", "bank_account")


def _payments() -> dict:
	from educore.finance import online_payments as dpo

	s = dpo.settings()
	return {
		**{f: s.get(f) for f in PAY_FIELDS},
		"has_token": bool(s.get_password("company_token", raise_exception=False)),
		"bank_accounts": frappe.get_all("Bank Account", filters={"is_company_account": 1, "disabled": 0}, pluck="name", order_by="name"),
	}


@frappe.whitelist(methods=["GET"])
def payments() -> dict:
	_require()
	return _payments()


@frappe.whitelist(methods=["POST"])
def save_payments(data: dict | str) -> dict:
	from educore.finance import online_payments as dpo

	data = frappe.parse_json(data)
	s = frappe.get_doc(dpo.SETTINGS)
	finance = bool(set(frappe.get_roles()) & set(dpo.FINANCE_ROLES))
	# the bank account DPO money is booked to, and its currency, are Finance's; the token and test settings ICT's
	money_fields = ("bank_account", "currency")
	changes_money = any(f in data and (data[f] or None) != (s.get(f) or None) for f in money_fields)
	if changes_money and not finance:
		frappe.throw(_("Finance chooses the bank account and currency online payments are booked to"), frappe.PermissionError)
	if not finance or any(f in data and f not in money_fields for f in PAY_FIELDS):
		_require()
	for field in PAY_FIELDS:
		if field in data:
			s.set(field, data[field])
	if data.get("company_token"):
		s.company_token = data["company_token"].strip()
	if s.enabled and not (s.bank_account and (data.get("company_token") or s.get_password("company_token", raise_exception=False))):
		frappe.throw(_("Give the DPO company token and the bank account payments are booked to before switching it on"))
	if s.enabled and not s.service_type:
		frappe.throw(_("Give the service type DPO set up for the university"))
	s.currency = (s.currency or money.currency()).strip().upper()
	dpo.check_currency(s)
	s.save(ignore_permissions=True)
	return _payments()


@frappe.whitelist(methods=["POST"])
def test_payments(company_token: str | None = None, test_mode: int | None = None) -> dict:
	"""Reach DPO with the token typed (or saved): asks about a payment that does not exist, so nothing is charged;
	DPO's answer shows whether it knows the token"""
	from educore.finance import online_payments as dpo

	_require()
	test = dpo.settings().test_mode if test_mode is None else bool(frappe.utils.cint(test_mode))
	try:
		reply = dpo.call("verifyToken", dpo._tag("TransactionToken", "EDUCORE-CONNECTION-TEST"), test=test, token=(company_token or "").strip() or None)
	except dpo.DPOError as e:
		return {"ok": False, "error": str(e)}
	return {"ok": True, "code": reply.get("Result"), "answer": reply.get("ResultExplanation")}


# --- texts: Twilio (educore.sms) ---------------------------------------------------------------------------

SMS_FIELDS = ("enabled", "account_sid", "sender", "country_code")


def _texts() -> dict:
	from educore import sms

	s = sms.settings()
	return {**{f: s.get(f) for f in SMS_FIELDS}, "has_token": bool(s.get_password("auth_token", raise_exception=False))}


@frappe.whitelist(methods=["GET"])
def texts() -> dict:
	_require()
	return _texts()


@frappe.whitelist(methods=["POST"])
def save_texts(data: dict | str) -> dict:
	from educore import sms

	_require()
	data = frappe.parse_json(data)
	s = frappe.get_doc(sms.SETTINGS)
	for field in SMS_FIELDS:
		if field in data:
			s.set(field, (data[field] or "").strip() if isinstance(data[field], str) else data[field])
	if data.get("auth_token"):
		s.auth_token = data["auth_token"].strip()
	if s.enabled and not (s.account_sid and s.sender and (data.get("auth_token") or s.get_password("auth_token", raise_exception=False))):
		frappe.throw(_("Give the Twilio account SID, auth token and the number texts are sent from before switching texts on"))
	s.save(ignore_permissions=True)
	return _texts()


@frappe.whitelist(methods=["POST"])
def test_text(number: str) -> dict:
	"""A test text to the number given, with the saved settings"""
	from educore import sms

	_require()
	to = sms.normalise(number)
	if not to:
		frappe.throw(_("Give a mobile number, such as 081 123 4567 or +264 81 123 4567"))
	s = sms.settings()
	if not (s.account_sid and s.sender and s.get_password("auth_token", raise_exception=False)):
		frappe.throw(_("Save the Twilio settings first"))
	try:
		from educore.admissions.notify import university

		sid = sms.send(to, _("{0}: a test text from EduCore.").format(university()), raise_errors=True)
	except frappe.ValidationError:
		raise
	except Exception as e:
		frappe.throw(_("Twilio could not be reached: {0}").format(type(e).__name__))
	return {"sid": sid, "to": to}


# --- the AI assistant: Ollama (educore.assistant) -------------------------------------------------------------

AI_FIELDS = ("enabled", "base_url", "model", "timeout_seconds", "for_students", "for_staff", "include_own_record", "processor_name")


def _assistant() -> dict:
	from educore import assistant

	s = assistant.settings()
	return {**{f: s.get(f) for f in AI_FIELDS}, "has_key": bool(s.get_password("api_key", raise_exception=False))}


@frappe.whitelist(methods=["GET"])
def assistant_settings() -> dict:
	_require()
	return _assistant()


@frappe.whitelist(methods=["POST"])
def save_assistant(data: dict | str) -> dict:
	from educore import assistant

	_require()
	data = frappe.parse_json(data)
	s = frappe.get_doc(assistant.SETTINGS)
	for field in AI_FIELDS:
		if field in data:
			s.set(field, data[field].strip() if isinstance(data[field], str) else data[field])
	if data.get("api_key"):
		s.api_key = data["api_key"].strip()
	if data.get("clear_key"):
		s.api_key = None
	s.base_url = (s.base_url or "").rstrip("/") or None
	if s.enabled and not (s.base_url and s.model):
		frappe.throw(_("Give the Ollama address and the model before switching the assistant on"))
	s.save(ignore_permissions=True)
	return _assistant()


@frappe.whitelist(methods=["POST"])
def test_assistant() -> dict:
	"""A one-line answer from the saved address and model"""
	from educore import assistant

	_require()
	s = assistant.settings()
	if not (s.base_url and s.model):
		frappe.throw(_("Save the Ollama address and model first"))
	try:
		answer = assistant.chat([{"role": "user", "content": "Reply with the single word: ready"}], temperature=0)
	except assistant.AssistantError as e:
		return {"ok": False, "error": str(e)}
	return {"ok": True, "answer": answer[:200]}


# --- connected systems (educore.learning.events) --------------------------------------------------------

SYSTEM_FIELDS = ("endpoint_name", "enabled", "kind", "url", "events", "receives")


def _system(name: str) -> dict:
	d = frappe.get_doc("Integration Endpoint", name)
	counts = {
		s: frappe.db.count("Integration Event", {"endpoint": name, "status": s}) for s in ("Pending", "Failed")
	}
	return {
		**{f: d.get(f) for f in SYSTEM_FIELDS},
		"name": d.name,
		"has_secret": bool(d.get_password("secret", raise_exception=False)),
		"has_access": bool(d.api_user and frappe.db.get_value("User", d.api_user, "api_key")),
		"last_sent_on": str(d.last_sent_on) if d.last_sent_on else None,
		"last_error": d.last_error,
		"waiting": counts["Pending"],
		"failed": counts["Failed"],
		"kodebook_url": d.get("kodebook_url"),
		"has_kodebook_key": bool(d.get_password("kodebook_key", raise_exception=False)),
		"has_webhook_secret": bool(d.get_password("webhook_secret", raise_exception=False)),
		# where KodeBook's results.released webhook is pointed
		"webhook_url": frappe.utils.get_url(f"/api/method/educore.api.v1.events.kodebook?system={urllib.parse.quote(d.name)}") if d.kind == "KodeBook" else None,
	}


@frappe.whitelist(methods=["GET"])
def systems() -> dict:
	"""The connected systems, and the events EduCore can send them"""
	_require()
	from educore.learning import events

	return {
		"systems": [_system(n) for n in frappe.get_all("Integration Endpoint", pluck="name", order_by="endpoint_name asc")],
		"events": [{"event": k, "label": v} for k, v in events.EVENTS.items()],
		"receive_method": "/api/method/educore.api.v1.events.receive",
	}


@frappe.whitelist(methods=["POST"])
def save_system(data: dict | str) -> dict:
	"""A connected system added or changed; a new one gets its signing secret, shown once"""
	_require()
	from educore.learning import events

	data = frappe.parse_json(data) or {}
	url = (data.get("url") or "").strip()
	if url and not url.startswith("https://"):
		frappe.throw(_("Events are sent to an https address"))
	listed = [e.strip() for e in (data.get("events") or "").splitlines() if e.strip()]
	unknown = [e for e in listed if e not in events.EVENTS]
	if unknown:
		frappe.throw(_("Unknown events: {0}").format(", ".join(unknown)))
	values = {
		"endpoint_name": (data.get("endpoint_name") or "").strip(),
		"enabled": 1 if data.get("enabled") else 0,
		"kind": data.get("kind") or "Other",
		"url": url or None,
		"events": "\n".join(listed) or None,
		"receives": 1 if data.get("receives") else 0,
	}
	kb_url = (data.get("kodebook_url") or "").strip()
	if kb_url and not kb_url.startswith("https://"):
		frappe.throw(_("KodeBook's address starts with https://"))
	if values["kind"] == "KodeBook":
		values["kodebook_url"] = kb_url or None
	# written, never read back
	for field in ("kodebook_key", "webhook_secret"):
		if data.get(field):
			values[field] = data[field].strip()
	secret = None
	if data.get("name"):
		doc = frappe.get_doc("Integration Endpoint", data["name"])
		values.pop("endpoint_name")
		doc.update(values)
		doc.save(ignore_permissions=True)
	else:
		if not values["endpoint_name"]:
			frappe.throw(_("Name the system"))
		secret = frappe.generate_hash(length=40)
		doc = frappe.get_doc({"doctype": "Integration Endpoint", **values, "secret": secret}).insert(ignore_permissions=True)
		from educore.access import audit

		audit.note("Integration Endpoint", doc.name, _("Connected system added"))
	return {**_system(doc.name), "secret": secret}


@frappe.whitelist(methods=["POST"])
def new_secret(name: str) -> dict:
	"""A new signing secret for the system, shown once; the old one stops working"""
	_require()
	doc = frappe.get_doc("Integration Endpoint", name)
	secret = frappe.generate_hash(length=40)
	doc.secret = secret
	doc.save(ignore_permissions=True)
	from educore.access import audit

	audit.note("Integration Endpoint", name, _("New signing secret"))
	return {**_system(name), "secret": secret}


@frappe.whitelist(methods=["POST"])
def issue_access(name: str) -> dict:
	"""The account and API key the system signs in to EduCore with, shown once; issued again, the old key stops working.
	The account has no roles: it can only send events (educore.api.v1.events)."""
	_require()
	doc = frappe.get_doc("Integration Endpoint", name)
	if not doc.api_user or not frappe.db.exists("User", doc.api_user):
		email = f"integration-{frappe.generate_hash(length=10)}@integrations.invalid"
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": doc.endpoint_name[:100], "user_type": "Website User", "send_welcome_email": 0, "enabled": 1}
		)
		user.flags.no_welcome_mail = True
		user.insert(ignore_permissions=True)
		doc.db_set("api_user", user.name)
	user = frappe.get_doc("User", doc.api_user)
	key, secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
	user.api_key, user.api_secret = key, secret
	user.save(ignore_permissions=True)
	from educore.access import audit

	audit.note("Integration Endpoint", name, _("API key issued"))
	return {**_system(name), "api_key": key, "api_secret": secret}


@frappe.whitelist(methods=["POST"])
def test_system(name: str) -> dict:
	"""A test event sent to the system now: whether it answered"""
	_require()
	import json

	from frappe.utils import now_datetime

	from educore.learning import events

	event_id = frappe.generate_hash(length=20)
	payload = json.dumps(
		{"event": "endpoint.test", "version": events.VERSION, "event_id": event_id, "occurred_at": now_datetime().astimezone().isoformat(), "data": {}},
		separators=(",", ":"),
	)
	ev = frappe.get_doc(
		{
			"doctype": "Integration Event",
			"event_id": event_id,
			"endpoint": name,
			"event": "endpoint.test",
			"occurred_at": now_datetime(),
			"payload": payload,
			"status": "Pending",
			# a test is tried once, never again by itself
			"attempts": len(events.RETRY_MINUTES),
		}
	).insert(ignore_permissions=True)
	ok = events.deliver(ev.name)
	ev.reload()
	return {"ok": ok, "response_code": ev.response_code, "error": ev.last_error}


@frappe.whitelist(methods=["GET"])
def deliveries(name: str | None = None, status: str | None = None) -> list[dict]:
	"""The latest events sent, newest first"""
	_require()
	filters = {}
	if name:
		filters["endpoint"] = name
	if status:
		filters["status"] = status
	return frappe.get_all(
		"Integration Event",
		filters=filters,
		fields=["name", "endpoint", "event", "event_id", "status", "attempts", "occurred_at", "sent_on", "next_try_on", "response_code", "last_error"],
		order_by="creation desc",
		limit=100,
	)


@frappe.whitelist(methods=["POST"])
def send_again(name: str) -> dict:
	"""A failed event tried again from the start"""
	_require()
	from educore.learning import events

	ok = events.send_again(name)
	return {"ok": ok, **frappe.db.get_value("Integration Event", name, ["status", "response_code", "last_error"], as_dict=True)}


@frappe.whitelist(methods=["POST"])
def fetch_kodebook(name: str) -> dict:
	"""KodeBook's released grades fetched now"""
	_require()
	from educore.learning import kodebook

	try:
		return kodebook.fetch(name)
	except frappe.ValidationError:
		raise
	except Exception as e:
		frappe.throw(_("KodeBook could not be reached: {0}").format(str(e)[:300]))


# --- OneRoster (educore.learning.oneroster) --------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def oneroster() -> dict:
	"""The years that can be exported, and the connected systems marks can come in from"""
	_require()
	return {
		"years": frappe.get_all("Academic Year", order_by="year_start_date desc", pluck="name", limit=10),
		"systems": frappe.get_all("Integration Endpoint", filters={"enabled": 1}, pluck="name", order_by="endpoint_name asc"),
	}


@frappe.whitelist(methods=["GET"])
def oneroster_export(academic_year: str):
	"""The year's roster and published results as a OneRoster 1.1 bulk CSV zip"""
	_require()
	from educore.learning import oneroster

	content = oneroster.zip_of(oneroster.roster(academic_year))
	frappe.local.response.filename = f"OneRoster {academic_year.replace('/', '-')}.zip"
	frappe.local.response.filecontent = content
	frappe.local.response.type = "binary"


@frappe.whitelist(methods=["POST"])
def oneroster_import(system: str) -> dict:
	"""A learning platform's OneRoster export: its results kept as marks from that system, for lecturers to bring in"""
	_require()
	from educore.learning import oneroster

	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("Choose the OneRoster .zip"))
	content = upload.stream.read(oneroster.MAX_ZIP + 1)
	if len(content) > oneroster.MAX_ZIP:
		frappe.throw(_("The file is larger than 20 MB"))
	return oneroster.take_results(system, content)
