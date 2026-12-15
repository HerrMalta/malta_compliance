// Tax calendar of a year (docs/tax-calendar.md). "Mark as Submitted" records a declaration in a Malta Declaration;
// "Pay" and "Open" lead to the report preparing the task; the calendar file holds the tasks not done.
const MC_STATUS_COLORS = {
	Overdue: "red",
	"Due soon": "orange",
	Open: "blue",
	"Not yet possible": "gray",
	Done: "green",
};

frappe.query_reports["Tax Calendar Malta"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			description: __("Empty: every company and Malta Taxpayer"),
		},
		{
			fieldname: "year",
			label: __("Year"),
			fieldtype: "Int",
			reqd: 1,
			default: new Date().getFullYear(),
			description: __("Tasks due in this year, and earlier tasks not done"),
		},
		{
			fieldname: "show_done",
			label: __("Show Done"),
			fieldtype: "Check",
			default: 0,
		},
	],
	formatter(value, row, column, data, default_formatter) {
		const esc = frappe.utils.escape_html;
		if (!data) {
			return default_formatter(value, row, column, data);
		}
		if (column.fieldname === "status") {
			const color = MC_STATUS_COLORS[data.status] || "gray";
			return `<span class="indicator-pill ${color}">${esc(__(data.status))}</span>`;
		}
		if (column.fieldname === "prepare") {
			return data.prepare
				? `<a href="#" class="mc-prepare" data-key="${esc(data.key)}">${__("Open")}</a>`
				: "";
		}
		if (column.fieldname === "online") {
			return data.online
				? `<a href="${esc(data.online)}" target="_blank" rel="noopener noreferrer">${esc(
						data.online_label || data.online
				  )}</a>`
				: "";
		}
		if (column.fieldname === "action") {
			if (data.done) {
				return "";
			}
			const label = data.is_payment ? __("Pay") : __("Mark as Submitted");
			const css = data.is_payment ? "mc-pay" : "mc-submitted";
			return `<button class="btn btn-xs btn-default ${css}" data-key="${esc(data.key)}">${label}</button>`;
		}
		return default_formatter(value, row, column, data);
	},
	onload(report) {
		report.page.add_inner_button(__("Download Calendar (.ics)"), () => download_calendar(report));
		report.page.add_inner_button(__("Settings"), () =>
			frappe.set_route("Form", "Malta Compliance Settings")
		);
		$(report.page.wrapper)
			.off("click.mc_calendar")
			.on("click.mc_calendar", ".mc-prepare, .mc-pay", (event) => {
				event.preventDefault();
				event.stopPropagation();
				open_prepare(row_of(report, event));
			})
			.on("click.mc_calendar", ".mc-submitted", (event) => {
				event.preventDefault();
				event.stopPropagation();
				mark_submitted(report, row_of(report, event));
			});
	},
};

function row_of(report, event) {
	const key = $(event.currentTarget).attr("data-key");
	return (report.data || []).find((data) => data.key === key);
}

// The report or record preparing a task, with its filters.
function open_prepare(data) {
	if (!data || !data.prepare) {
		return;
	}
	const target = JSON.parse(data.prepare);
	if (target.report) {
		frappe.set_route("query-report", target.report, target.filters || {});
	} else if (target.doctype) {
		frappe.set_route("Form", target.doctype, target.name);
	}
}

function download_calendar(report) {
	const params = new URLSearchParams({ year: report.get_filter_value("year") || "" });
	const company = report.get_filter_value("company");
	if (company) {
		params.set("company", company);
	}
	window.open(
		frappe.urllib.get_full_url(
			`/api/method/malta_compliance.obligations.books.calendar_file?${params.toString()}`
		)
	);
}

function mark_submitted(report, data) {
	if (!data) {
		return;
	}
	const dialog = new frappe.ui.Dialog({
		title: __("Mark as Submitted"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p><b>${frappe.utils.escape_html(data.task)}</b><br>${frappe.utils.escape_html(
					data.party
				)}, ${frappe.utils.escape_html(data.period)}</p>`,
			},
			{
				fieldname: "submitted_on",
				fieldtype: "Date",
				label: __("Submitted On"),
				default: frappe.datetime.get_today(),
				description: __("The date on the acknowledgement of MTCA"),
			},
			{ fieldname: "reference", fieldtype: "Data", label: __("MTCA Reference") },
			{
				fieldname: "submitted_by",
				fieldtype: "Select",
				label: __("Submitted By"),
				options: ["Taxpayer", "Tax accountant", "Other"].join("\n"),
				default: "Taxpayer",
			},
			{ fieldtype: "Column Break" },
			{ fieldname: "printout", fieldtype: "Attach", label: __("Printout") },
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
		],
		primary_action_label: __("Record"),
		primary_action(values) {
			frappe
				.call({
					method: "malta_compliance.obligations.books.record_declaration",
					args: {
						kind: data.kind,
						company: data.company || null,
						taxpayer: data.taxpayer || null,
						period_from: data.period_from,
						period_to: data.period_to,
						submitted_on: values.submitted_on || null,
						reference: values.reference || null,
						submitted_by: values.submitted_by,
						printout: values.printout || null,
						remarks: values.remarks || null,
					},
					freeze: true,
				})
				.then((r) => {
					dialog.hide();
					frappe.show_alert({
						message: __("Recorded as {0}", [r.message]),
						indicator: "green",
					});
					report.refresh();
				});
		},
	});
	dialog.show();
}
