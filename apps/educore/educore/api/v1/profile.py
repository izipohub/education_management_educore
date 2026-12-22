"""The signed-in person's own profile (the avatar in the top bar): who they are in EduCore, their photo and their
password. Contact and bank details stay where they are kept: My HR for staff, the student record for students."""

import os
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import get_fullname

PHOTO_TYPES = (".jpg", ".jpeg", ".png")
PHOTO_MB = 2


def _campus_names(names: list[str]) -> list[str]:
	return [frappe.db.get_value("Campus", n, "campus_name") or n for n in names]


@frappe.whitelist(methods=["GET"])
def me() -> dict:
	user = frappe.get_doc("User", frappe.session.user)
	permissions = frappe.get_all("User Permission", filters={"user": user.name, "allow": ("in", ("Campus", "Department"))}, fields=["allow", "for_value"])
	student = frappe.db.get_value("Student", {"user": user.name}, ["name", "student_name", "student_email_id"], as_dict=True)
	employee = frappe.db.get_value("Employee", {"user_id": user.name, "status": "Active"}, ["name", "designation", "department"], as_dict=True)
	return {
		"user": user.name,
		"full_name": user.full_name,
		"email": user.email,
		"user_image": user.user_image,
		"positions": [r.role_profile for r in user.role_profiles],
		"campuses": _campus_names(sorted(p.for_value for p in permissions if p.allow == "Campus")),
		"units": sorted(p.for_value for p in permissions if p.allow == "Department"),
		"student": student,
		"employee": employee,
		"last_login": str(user.last_login) if user.last_login else None,
		"last_password_reset": str(user.last_password_reset_date) if user.last_password_reset_date else None,
	}


@frappe.whitelist(methods=["POST"])
def set_photo() -> dict:
	"""A new photo (multipart, as "file"): JPG or PNG, at most 2 MB"""
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	if not upload or not upload.filename:
		frappe.throw(_("Choose a photo"))
	ext = os.path.splitext(upload.filename)[1].lower()
	if ext not in PHOTO_TYPES:
		frappe.throw(_("Upload a JPG or PNG photo"))
	content = upload.stream.read()
	if not content:
		frappe.throw(_("The file is empty"))
	if len(content) > PHOTO_MB * 1024 * 1024:
		frappe.throw(_("The photo is larger than {0} MB").format(PHOTO_MB))
	user = frappe.session.user
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"photo-{frappe.generate_hash(length=8)}{ext}",
			"attached_to_doctype": "User",
			"attached_to_name": user,
			"attached_to_field": "user_image",
			# private: a photo is personal data; signed-in people see it through photo() below
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("User", user, "user_image", f"/api/method/educore.api.v1.profile.photo?user={quote(user)}&v={file.name}")
	frappe.clear_document_cache("User", user)
	return me()


@frappe.whitelist(methods=["POST"])
def remove_photo() -> dict:
	frappe.db.set_value("User", frappe.session.user, "user_image", None)
	frappe.clear_document_cache("User", frappe.session.user)
	return me()


@frappe.whitelist(methods=["POST"])
def change_password(old_password: str, new_password: str, sign_out_elsewhere: int | str = 0) -> dict:
	"""After the current password; the new one meets the site's password policy. Other devices may be signed out."""
	from frappe.core.doctype.user.user import handle_password_test_fail, test_password_strength
	from frappe.sessions import clear_sessions
	from frappe.utils.password import check_password, update_password

	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Sign in first"), frappe.PermissionError)
	try:
		check_password(user, old_password or "", delete_tracker_cache=False)
	except frappe.AuthenticationError:
		frappe.throw(_("Your current password is not correct"))
	if not new_password or len(new_password) < 8:
		frappe.throw(_("Use at least 8 characters"))
	if new_password == old_password:
		frappe.throw(_("Choose a password different from the current one"))
	feedback = test_password_strength(new_password, old_password=old_password).get("feedback") or {}
	if feedback and not feedback.get("password_policy_validation_passed", True):
		handle_password_test_fail(feedback)
	update_password(user, new_password)
	frappe.db.set_value("User", user, "last_password_reset_date", frappe.utils.today())
	if int(sign_out_elsewhere or 0):
		clear_sessions(user, keep_current=True)
	return {"changed": True, "name": get_fullname(user)}


@frappe.whitelist(methods=["GET"])
def photo(user: str, v: str | None = None):
	"""A staff member's photo, for signed-in people only (the file itself is private)"""
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)
	name = frappe.db.get_value(
		"File",
		{"attached_to_doctype": "User", "attached_to_name": user, "attached_to_field": "user_image", "is_private": 1},
		"name",
		order_by="creation desc",
	)
	if not name:
		frappe.throw(_("No photo"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", name)
	frappe.local.response.filename = file.file_name
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "binary"
