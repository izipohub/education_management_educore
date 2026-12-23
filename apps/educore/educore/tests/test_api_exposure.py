"""What the API lets in without a sign-in: only the methods listed here. A new method open to guests fails this test
until it is added on purpose, with the reason it is safe."""

import importlib
import pkgutil

import frappe
from frappe.tests import IntegrationTestCase

import educore.api.v1

#: the API's methods open to guests, and why each is safe
GUEST_METHODS = {
	"educore.api.v1.apply.register",  # an applicant's account, rate-limited and confirmed by email
	"educore.api.v1.apply.start_registration",  # emails a sign-up code to the address given: POST, rate-limited, capped per address
	"educore.api.v1.apply.options",  # open intakes and entry requirements: published
	"educore.api.v1.documents.verify",  # a scanned code confirms a document: shows only what the paper shows
	"educore.api.v1.policies.policies",  # the public policy register
	"educore.api.v1.policies.policy",
	"educore.api.v1.policies.document",
	"educore.api.v1.pwa.manifest",  # the app's install manifest
	"educore.api.v1.sign_in.options",  # the login page's sign-in choices: provider names only
	"educore.api.v1.sign_in.start",  # redirects to a switched-on provider, back only to a path in EduCore
	"educore.api.v1.events.kodebook",  # KodeBook's webhook: POST, refused unless signed with the connection's secret; only starts a fetch
}


def _guest_methods() -> set[str]:
	for module in pkgutil.iter_modules(educore.api.v1.__path__):
		importlib.import_module(f"educore.api.v1.{module.name}")
	return {f"{fn.__module__}.{fn.__name__}" for fn in frappe.guest_methods if fn.__module__.startswith("educore.api.v1")}


class TestApiExposure(IntegrationTestCase):
	def test_only_the_listed_methods_are_open_to_guests(self):
		found = _guest_methods()
		# the listed ones may have moved: those still open must all be listed
		self.assertEqual(found - GUEST_METHODS, set(), "open to guests and not listed")
