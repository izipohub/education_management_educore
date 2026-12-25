"""Signing in with the university's own accounts (educore.access.sign_in): the login page's providers, the start of a
sign-in, and ICT's setup."""

import frappe
from frappe import _

from educore.access import sign_in

ICT_ROLES = ("System Manager",)


def _require():
	if not set(frappe.get_roles()) & set(ICT_ROLES):
		frappe.throw(_("Sign-in is set up by ICT"), frappe.PermissionError)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def options() -> dict:
	"""The login page's choices: the university's providers switched on, and whether passwords are still taken"""
	return sign_in.login_page()


@frappe.whitelist(allow_guest=True, methods=["GET"])
def start(provider: str, redirect: str | None = None):
	"""Off to the provider to sign in; it sends the browser back signed in"""
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = sign_in.start_url(provider, redirect)


@frappe.whitelist(methods=["GET"])
def settings() -> dict:
	_require()
	return {
		"providers": sign_in.settings(),
		"domains": "\n".join(sign_in.domains()),
		"password_sign_in_off": 1 if frappe.db.get_single_value("Institution Settings", "password_sign_in_off") else 0,
	}


@frappe.whitelist(methods=["POST"])
def save_provider(provider: str, data: dict | str) -> dict:
	_require()
	return sign_in.save(provider, frappe.parse_json(data) or {})


@frappe.whitelist(methods=["POST"])
def save_rules(domains: str | None = None, password_sign_in_off: int | str = 0) -> dict:
	"""Which accounts the provider admits, and whether passwords are switched off"""
	_require()
	listed = [d.strip().lower().lstrip("@") for d in (domains or "").splitlines() if d.strip()]
	for d in listed:
		if "." not in d or not all(c.isalnum() or c in "-." for c in d):
			frappe.throw(_("{0} is not an email domain").format(d))
	off = 1 if frappe.utils.cint(password_sign_in_off) else 0
	if off and not sign_in.enabled():
		frappe.throw(_("Switch on a sign-in provider before switching passwords off"))
	frappe.db.set_single_value("Institution Settings", {"sign_in_domains": "\n".join(listed) or None, "password_sign_in_off": off})
	from educore.access import audit

	audit.note(
		"Institution Settings",
		"Institution Settings",
		_("Sign-in rules: passwords {0}; domains {1}").format(_("off") if off else _("on"), ", ".join(listed) or _("any")),
	)
	return settings()
