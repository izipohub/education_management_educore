import frappe
from frappe.tests import IntegrationTestCase

from educore.access import demo_users, roles


class TestRolesAndPositions(IntegrationTestCase):
	def test_every_role_a_position_uses_exists(self):
		roles.sync()
		for position, position_roles in roles.all_positions().items():
			for role in position_roles:
				self.assertTrue(frappe.db.exists("Role", role), f"{position}: role {role} missing")

	def test_creates_educores_roles_with_their_desk_access(self):
		roles.sync()
		self.assertEqual(frappe.db.get_value("Role", "Faculty Officer", "desk_access"), 1)
		self.assertEqual(frappe.db.get_value("Role", "Applicant", "desk_access"), 0)

	def test_a_position_the_university_changed_is_kept_unless_it_follows_educore(self):
		from educore.institution import rules

		frappe.db.savepoint("positions_test")
		self.addCleanup(frappe.db.rollback, save_point="positions_test")
		roles.sync()
		profile = frappe.get_doc("Role Profile", "Registrar")
		profile.roles = [r for r in profile.roles if r.role != "Education Manager"]
		profile.append("roles", {"role": "System Manager"})
		profile.save(ignore_permissions=True)
		changed = {r.role for r in profile.roles}
		roles.sync()
		self.assertEqual({r.role for r in frappe.get_doc("Role Profile", "Registrar").roles}, changed)  # the university's
		frappe.db.set_single_value(rules.DOCTYPE, "positions_follow_educore", 1)
		roles.sync()
		synced = {r.role for r in frappe.get_doc("Role Profile", "Registrar").roles}
		self.assertEqual(synced, set(roles.all_positions()["Registrar"]))

	def test_a_permission_the_university_changed_is_kept(self):
		from educore.setup import permissions

		frappe.db.savepoint("perms_test")
		self.addCleanup(frappe.db.rollback, save_point="perms_test")
		permissions.sync()
		doctype, role = permissions.READ_ACCESS[0]
		row = frappe.db.get_value("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0})
		frappe.db.set_value("Custom DocPerm", row, "report", 0)  # the university took the report right away
		permissions.sync()
		self.assertEqual(frappe.db.get_value("Custom DocPerm", row, "report"), 0)
		self.assertEqual(frappe.db.get_value("Custom DocPerm", row, "read"), 1)

	def test_a_user_with_two_positions_gets_both_sets_of_roles(self):
		roles.sync()
		email = "hod-lecturer-test@educore.localhost"
		if frappe.db.exists("User", email):
			frappe.delete_doc("User", email, force=True)
		# as the seed scripts do, so Frappe's 60-new-users-an-hour throttle cannot fail the test
		frappe.flags.in_import = True
		try:
			user = demo_users.new_user(
				email=email,
				first_name="Test",
				last_name="",
				password="Campus-Demo-2026",
				positions=["Head of Department", "Lecturer"],
			)
		finally:
			frappe.flags.in_import = False
		user_roles = set(frappe.get_roles(user.name))
		self.assertTrue({"Head of Department", "Lecturer", "Instructor", "University Staff"} <= user_roles)
		# ERPNext gives Employee and Employee Self Service only once HR links an Employee record
		self.assertNotIn("Employee", user_roles)
		self.assertEqual(user.user_type, "System User")
		frappe.delete_doc("User", email, force=True)

	def test_scoped_users_see_only_their_campus_and_unit(self):
		from educore.access import test_users

		if not frappe.db.exists("User", "registry-officer.osh@educore.localhost"):
			self.skipTest("run educore.access.test_users.create first")
		self.assertEqual(len(test_users.plan()), 80)
		cases = {
			("registry-officer.osh", "Campus"): {"Oshakati Campus"},
			("registry-officer.whk-osh", "Campus"): {"Oshakati Campus", "Windhoek Campus"},
			("head-of-department.comp", "Department"): {"Department of Computing - EDU"},
			(
				"dean.fst",
				"Department",
			): {
				"Faculty of Science and Technology - EDU",
				"Department of Computing - EDU",
				"Department of Mathematics and Statistics - EDU",
			},
		}
		try:
			for (login, doctype), expected in cases.items():
				frappe.set_user(f"{login}@educore.localhost")
				self.assertEqual(set(frappe.get_list(doctype, pluck="name")), expected, login)
		finally:
			frappe.set_user("Administrator")

	def test_demo_user_emails(self):
		self.assertEqual(demo_users.email_for("Faculty Officer"), "faculty-officer@educore.localhost")
		self.assertEqual(demo_users.email_for("Vice-Chancellor"), "vice-chancellor@educore.localhost")

	def test_a_portal_login_is_never_a_staff_or_student_login(self):
		from educore.access import portal_logins

		frappe.db.savepoint("portal_test")
		self.addCleanup(frappe.db.rollback, save_point="portal_test")
		staff = frappe.db.get_value("Has Role", {"role": "University Staff", "parenttype": "User", "parent": ("not in", ("Administrator",))}, "parent")
		if staff:
			frappe.db.set_value("User", staff, "enabled", 0)  # a leaver in the grace days
			self.assertRaises(frappe.ValidationError, portal_logins.give, staff, "A guardian", "Guardian")
			self.assertEqual(frappe.db.get_value("User", staff, "enabled"), 0)
		email = portal_logins.give("new.guardian@example.com", "New Guardian", "Guardian")
		self.assertIn("Guardian", [r.role_profile for r in frappe.get_doc("User", email).role_profiles])
