"""Signing in with the university's own accounts: Microsoft (Entra ID / Microsoft 365), Google Workspace or Keycloak.

Built on Frappe's social login (Social Login Key, frappe.utils.oauth): ICT gives the provider's client ID and secret on
the Integrations screen and registers EduCore's redirect address with the provider. The login page then offers
"Continue with Microsoft" and the like. Only people who already have an EduCore account sign in this way: new
accounts are never made from the provider (students and staff are made by EduCore), and, where the university lists
its email domains, only accounts in those domains are admitted. The university can switch passwords off so that
everyone signs in through its provider; System Managers keep their password, for when the provider is down.

Moodle (educore.learning.moodle_sso) and other systems that sign in with EduCore then follow the same account.
"""

from urllib.parse import urlencode

import frappe
from frappe import _

from educore.institution import rules

#: our name -> (Frappe's provider preset, the Social Login Key's name, the button's words)
PROVIDERS = {
	"microsoft": ("Office 365", "office_365", "Microsoft"),
	"google": ("Google", "google", "Google"),
	"keycloak": ("Keycloak", "keycloak", "the university account"),
}
ADMINS = ("System Manager", "Administrator")


def _key(kind: str) -> str:
	if kind not in PROVIDERS:
		frappe.throw(_("Unknown sign-in provider {0}").format(kind))
	return PROVIDERS[kind][1]


def enabled() -> list[dict]:
	"""The providers switched on, for the login page"""
	out = []
	for kind, (_preset, key, label) in PROVIDERS.items():
		if frappe.db.get_value("Social Login Key", key, "enable_social_login"):
			out.append({"provider": kind, "label": label})
	return out


def domains() -> list[str]:
	return [d.strip().lower().lstrip("@") for d in (rules.text("sign_in_domains") or "").splitlines() if d.strip()]


def passwords_off() -> bool:
	return rules.on("password_sign_in_off") and bool(enabled())


def start_url(kind: str, redirect: str | None) -> str:
	"""Where the browser goes to sign in with the provider; it comes back signed in, to redirect"""
	from frappe.utils.oauth import get_oauth2_authorize_url

	key = _key(kind)
	if not frappe.db.get_value("Social Login Key", key, "enable_social_login"):
		frappe.throw(_("Signing in with {0} is not switched on").format(PROVIDERS[kind][2]))
	# only a path in EduCore itself, never another site
	path = redirect if redirect and redirect.startswith("/") and not redirect.startswith("//") and "\\" not in redirect else "/"
	return get_oauth2_authorize_url(key, frappe.utils.get_url(path))


def on_social_login(user: str, provider: str, claims: dict):
	"""on_social_login hook: an account outside the university's domains is refused before it is signed in"""
	allowed = domains()
	if not allowed:
		return
	email = (claims.get("email") or claims.get("upn") or claims.get("unique_name") or user or "").lower()
	if email.rsplit("@", 1)[-1] not in allowed:
		from werkzeug.exceptions import HTTPException
		from werkzeug.utils import redirect

		# back to the login page, which says why, before any session is made
		raise HTTPException(response=redirect("/login?sign_in=refused", 302))


def block_passwords():
	"""before_request hook: with passwords switched off, a password sign-in is refused (System Managers excepted)"""
	request = getattr(frappe, "request", None)
	if not request or request.method != "POST" or request.path.rstrip("/") != "/api/method/login":
		return
	if not passwords_off():
		return
	usr = (frappe.form_dict.get("usr") or "").strip()
	user = frappe.utils.get_user_by_email(usr) if usr else None
	user = user or (usr if usr and frappe.db.exists("User", usr) else None)
	if user and (user == "Administrator" or set(frappe.get_roles(user)) & set(ADMINS)):
		return
	frappe.throw(_("Sign in with your university account"), frappe.AuthenticationError)


# --- ICT -------------------------------------------------------------------------------------------------


def settings() -> list[dict]:
	out = []
	for kind, (preset, key, label) in PROVIDERS.items():
		doc = frappe.get_doc("Social Login Key", key) if frappe.db.exists("Social Login Key", key) else None
		redirect = _preset(preset)["redirect_url"]
		out.append(
			{
				"provider": kind,
				"label": label,
				"enabled": bool(doc and doc.enable_social_login),
				"client_id": doc.client_id if doc else None,
				"has_secret": bool(doc and doc.get_password("client_secret", raise_exception=False)),
				"tenant": _tenant(doc) if kind == "microsoft" else None,
				"base_url": doc.base_url if doc and kind == "keycloak" else None,
				# registered with the provider as the redirect (reply) address
				"redirect_uri": frappe.utils.get_url(redirect),
			}
		)
	return out


def _preset(preset: str) -> dict:
	sk = frappe.new_doc("Social Login Key")
	return sk.get_social_login_provider(preset)


def _tenant(doc) -> str | None:
	url = (doc.authorize_url or "") if doc else ""
	part = url.removeprefix("https://login.microsoftonline.com/").split("/", 1)[0]
	return None if not part or part == "common" else part


def save(kind: str, data: dict) -> dict:
	"""A provider set up or changed; the secret is written, never read back"""
	key = _key(kind)
	preset = PROVIDERS[kind][0]
	doc = frappe.get_doc("Social Login Key", key) if frappe.db.exists("Social Login Key", key) else frappe.new_doc("Social Login Key")
	if doc.is_new():
		doc.social_login_provider = preset
		doc.get_social_login_provider(preset, initialize=True)
	enable = 1 if data.get("enabled") else 0
	doc.client_id = (data.get("client_id") or "").strip() or doc.client_id
	if data.get("client_secret"):
		doc.client_secret = data["client_secret"].strip()
	if kind == "microsoft":
		tenant = (data.get("tenant") or "").strip() or "common"
		if not all(c.isalnum() or c in "-." for c in tenant):
			frappe.throw(_("The tenant is the directory's ID or domain"))
		doc.authorize_url = f"https://login.microsoftonline.com/{tenant}/oauth2/authorize"
		doc.access_token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/token"
	if kind == "keycloak":
		base = (data.get("base_url") or "").strip().rstrip("/")
		if base and not base.startswith("https://"):
			frappe.throw(_("The Keycloak realm's address starts with https://"))
		if base:
			doc.base_url = base
		if enable and not doc.base_url:
			frappe.throw(_("Give the Keycloak realm's address, e.g. https://id.example.edu/realms/university"))
	# accounts are made by EduCore, never from the provider
	doc.sign_ups = "Deny"
	doc.enable_social_login = enable
	doc.save(ignore_permissions=True)
	from educore.access import audit

	audit.note("Social Login Key", doc.name, _("Sign-in with {0} {1}").format(PROVIDERS[kind][2], _("switched on") if enable else _("switched off")))
	return next(s for s in settings() if s["provider"] == kind)


def login_page() -> dict:
	"""What the login page offers: the providers, and whether passwords are still taken"""
	return {
		"providers": [{**p, "url": "/api/method/educore.api.v1.sign_in.start?" + urlencode({"provider": p["provider"]})} for p in enabled()],
		"passwords": not passwords_off(),
	}
