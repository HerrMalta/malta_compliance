// The place-of-supply threshold of a calendar year with the place of supply, tax category and evidence of each sale
// of telecommunications, broadcasting or electronic services and of goods (README, "Place of supply and One Stop
// Shop").
frappe.query_reports["Place of Supply Threshold Malta"] = {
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
			fieldname: "show_invoices",
			label: __("Show Invoices"),
			fieldtype: "Check",
			default: 0,
			description: __("Without it, only the sales to check are listed."),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && data.bold) {
			value = `<b>${value}</b>`;
		}
		return value;
	},
};
