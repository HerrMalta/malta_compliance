// Payments of income tax, provisional tax and Class 2 contributions due in a year (docs/income-tax.md). "Pay" on a
// row and the button "Record Payment" book open rows as paid with one Journal Entry (tax/payment.py).
frappe.query_reports["Tax Payments Malta"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "year",
			label: __("Year"),
			fieldtype: "Int",
			reqd: 1,
			default: new Date().getFullYear(),
		},
		{
			fieldname: "as_of",
			label: __("Late Additions as of"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		if (column.fieldname !== "pay") {
			return default_formatter(value, row, column, data);
		}
		if (!payable(data)) {
			return "";
		}
		return `<button class="btn btn-xs btn-default mc-pay" data-key="${frappe.utils.escape_html(
			data.pay_key
		)}">${__("Pay")}</button>`;
	},
	onload(report) {
		report.page.add_inner_button(__("Record Payment"), () => record_payment(report));
		$(report.page.wrapper)
			.off("click.mc_pay")
			.on("click.mc_pay", ".mc-pay", (event) => {
				event.preventDefault();
				event.stopPropagation();
				record_payment(report, $(event.currentTarget).attr("data-key"));
			});
	},
};

function payable(row) {
	return Boolean(row && row.pay_key && row.pay_company && flt(row.open) > 0);
}

// Dialog for the open rows booked under one company: those of the clicked row's company, else of the report's.
function record_payment(report, key) {
	const open = (report.data || []).filter(payable);
	const clicked = key ? open.find((row) => row.pay_key === key) : null;
	const company = clicked ? clicked.pay_company : report.get_filter_value("company");
	const rows = open.filter((row) => row.pay_company === company);
	if (!rows.length) {
		frappe.msgprint(__("The report shows no open payment booked under {0}.", [company]));
		return;
	}
	frappe
		.call({ method: "malta_compliance.tax.payment.payment_accounts", args: { company } })
		.then((r) => {
			const accounts = r.message.accounts || [];
			if (!accounts.length) {
				frappe.msgprint(__("{0} has no bank, cash or Drawings account.", [company]));
				return;
			}
			show_dialog(report, company, rows, key, accounts, r.message.default);
		});
}

function show_dialog(report, company, rows, key, accounts, default_account) {
	const dialog = new frappe.ui.Dialog({
		title: __("Record Payment: {0}", [company]),
		size: "large",
		fields: [
			{
				fieldname: "posting_date",
				fieldtype: "Date",
				label: __("Payment Date"),
				reqd: 1,
				default: frappe.datetime.get_today(),
				description: __("The day the money left the account"),
			},
			{
				fieldname: "paid_from",
				fieldtype: "Select",
				label: __("Paid From"),
				reqd: 1,
				options: accounts,
				default: default_account,
				description: __("A bank or cash account, or Drawings for a payment from private money"),
			},
			{ fieldtype: "Column Break" },
			{
				fieldname: "reference",
				fieldtype: "Data",
				label: __("Reference"),
				description: __("The reference of the transfer; empty: the names of the payments"),
			},
			{ fieldtype: "Section Break", label: __("Payments") },
			{ fieldname: "rows", fieldtype: "HTML" },
			{
				fieldtype: "HTML",
				options: `<p class="text-muted small">${__(
					"Tick the payments made with one transfer. Provisional tax and the balance of the tax are booked on 3210, Class 2 on 3220, each with its kind. The report applies the payments of a kind to the instalment or period due first. A bank payment is matched with its unreconciled statement line of the same amount within five days, if there is exactly one."
				)}</p>`,
			},
		],
		primary_action_label: __("Book Payment"),
		primary_action(values) {
			const chosen = picked_rows(dialog).filter((row) => row.amount > 0);
			if (!chosen.length) {
				frappe.msgprint(__("Tick at least one payment with an amount."));
				return;
			}
			frappe
				.call({
					method: "malta_compliance.tax.payment.record",
					args: {
						company: report.get_filter_value("company"),
						year: report.get_filter_value("year"),
						rows: chosen,
						paid_from: values.paid_from,
						posting_date: values.posting_date,
						reference: values.reference || null,
					},
					freeze: true,
					freeze_message: __("Booking the payment"),
				})
				.then((r) => {
					dialog.hide();
					const result = r.message;
					const lines = [
						__("Journal Entry {0} booked and submitted.", [
							frappe.utils.get_form_link("Journal Entry", result.journal_entry, true),
						]),
					];
					if (result.bank_transaction) {
						lines.push(
							__("Matched with the bank statement line {0}.", [
								frappe.utils.get_form_link("Bank Transaction", result.bank_transaction, true),
							])
						);
					}
					if (result.malta_tax_year) {
						lines.push(
							__("Listed in the Malta Tax Year {0}.", [
								frappe.utils.get_form_link("Malta Tax Year", result.malta_tax_year, true),
							])
						);
					}
					frappe.msgprint({ title: __("Payment recorded"), message: lines.join("<br>"), indicator: "green" });
					report.refresh();
				});
		},
	});
	// Written into the field directly: content given as options would be rendered as a template again at every
	// refresh of the dialog, which resets the ticks and amounts.
	const table = dialog.fields_dict.rows.$wrapper.html(rows_table(rows, key));
	table.on("change", ".mc-pick-all", (event) => {
		table.find(".mc-pick").prop("checked", $(event.currentTarget).prop("checked"));
	});
	table.on("change", ".mc-pick", () => update_pick_all(table));
	dialog.show();
	update_pick_all(table);
}

// Plain table of the open rows: one native checkbox per row and an input for the amount paid. A grid of the dialog
// would put a clicked row into edit mode, which takes a second click to tick and shifts the amounts to the left.
function rows_table(rows, key) {
	const esc = frappe.utils.escape_html;
	const body = rows
		.map(
			(row) => `<tr data-key="${esc(row.pay_key)}">
				<td class="text-center"><input type="checkbox" class="mc-pick" ${
					!key || row.pay_key === key ? "checked" : ""
				}></td>
				<td>${esc(row.payment)}</td>
				<td>${esc(row.person || "")}</td>
				<td class="text-right">${format_currency(row.open)}</td>
				<td><input type="number" class="form-control text-right mc-amount" min="0" step="0.01"
					value="${flt(row.open, 2)}"></td>
			</tr>`
		)
		.join("");
	return `<style>
			.mc-pay-rows td, .mc-pay-rows th { vertical-align: middle !important; }
			.mc-pay-rows input[type="checkbox"] { margin: 0 !important; }
		</style>
		<div class="table-responsive">
			<table class="table table-bordered mc-pay-rows">
				<thead><tr>
					<th class="text-center" style="width: 44px"><input type="checkbox" class="mc-pick-all"
						title="${esc(__("All"))}"></th>
					<th>${__("Payment")}</th>
					<th style="width: 90px">${__("Person")}</th>
					<th class="text-right" style="width: 120px">${__("Open")}</th>
					<th class="text-right" style="width: 150px">${__("Amount Paid")}</th>
				</tr></thead>
				<tbody>${body}</tbody>
			</table>
		</div>`;
}

function update_pick_all(table) {
	const boxes = table.find(".mc-pick");
	const ticked = boxes.filter(":checked").length;
	table
		.find(".mc-pick-all")
		.prop("checked", ticked > 0 && ticked === boxes.length)
		.prop("indeterminate", ticked > 0 && ticked < boxes.length);
}

// The ticked rows with their keys and amounts, for tax/payment.py record.
function picked_rows(dialog) {
	return dialog.fields_dict.rows.$wrapper
		.find("tr[data-key]")
		.toArray()
		.filter((tr) => $(tr).find(".mc-pick").prop("checked"))
		.map((tr) => ({ key: $(tr).attr("data-key"), amount: flt($(tr).find(".mc-amount").val(), 2) }));
}
