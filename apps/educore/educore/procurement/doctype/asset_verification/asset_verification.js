// The campus's assets, to be checked one by one (educore.procurement.assets)
frappe.ui.form.on("Asset Verification", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.campus) {
			frm.add_custom_button(__("Get the campus's assets"), () =>
				frappe.call("educore.procurement.assets.verification_lines", { campus: frm.doc.campus }).then((r) => {
					frm.clear_table("lines");
					(r.message || []).forEach((line) => frm.add_child("lines", line));
					frm.refresh_field("lines");
				}),
			);
		}
	},
	onload(frm) {
		if (frm.is_new() && !frm.doc.year) frm.set_value("year", new Date().getFullYear());
	},
});
