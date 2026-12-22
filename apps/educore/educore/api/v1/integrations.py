"""Integrations, for ICT: connecting Moodle (educore.learning.moodle) and, with single sign-on, letting people sign in to
Moodle with EduCore (educore.learning.moodle_sso). The token is written, never read back."""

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
