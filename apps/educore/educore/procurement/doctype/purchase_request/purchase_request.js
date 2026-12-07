// Procurement buys from an approved request: quotations, then the purchase order (educore.procurement.orders)
frappe.ui.form.on("Purchase Request", {
	refresh(frm) {
		frm.disable_save();
		const buyer = frappe.user.has_role("Purchase Manager") || frappe.user.has_role("Purchase User");
		if (!buyer || !["Approved", "Ordered"].includes(frm.doc.status)) return;
		const start = (doctype) =>
			frappe.new_doc(doctype, { educore_purchase_request: frm.doc.name, schedule_date: frm.doc.needed_by || undefined });
		frm.add_custom_button(__("Request for Quotation"), () => start("Request for Quotation"), __("Buy"));
		frm.add_custom_button(__("Supplier Quotation"), () => start("Supplier Quotation"), __("Buy"));
		frm.add_custom_button(__("Purchase Order"), () => start("Purchase Order"), __("Buy"));
		frm.dashboard.set_headline(
			__("{0} needed. Orders and quotations name this request.", [__(frm.doc.quotes_needed)]),
		);
		if (frm.doc.quotes_needed === "Bid committee") {
			frm.add_custom_button(__("Bid committee resolution"), () =>
				frappe.prompt(
					[
						{ fieldname: "reference", fieldtype: "Data", label: __("Resolution reference"), reqd: 1 },
						{ fieldname: "resolved_on", fieldtype: "Date", label: __("Resolved on"), reqd: 1 },
						{ fieldname: "title", fieldtype: "Data", label: __("Title (if not yet recorded)") },
					],
					(v) =>
						frappe
							.call("educore.api.v1.purchase_requests.bid_resolution", { name: frm.doc.name, ...v })
							.then(() => frappe.show_alert({ message: __("Resolution tied to this request"), indicator: "green" })),
					__("The bid committee's resolution"),
				),
			);
		}
		if (frm.doc.status === "Approved") {
			frm.add_custom_button(__("Close without buying"), () =>
				frappe.prompt({ fieldname: "note", fieldtype: "Small Text", label: __("Why (the requester reads it)"), reqd: 1 }, (v) =>
					frappe.call("educore.api.v1.purchase_requests.close", { name: frm.doc.name, note: v.note }).then(() => frm.reload_doc()),
				),
			);
		}
	},
});
