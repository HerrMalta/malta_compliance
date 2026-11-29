// Return of the Union scheme of the One Stop Shop for a calendar quarter (README, "Place of supply and One Stop
// Shop").
(() => {
	const QUARTERS = ["Q1", "Q2", "Q3", "Q4"];

	// The last quarter that has ended.
	function last_quarter() {
		const today = new Date();
		let index = Math.floor(today.getMonth() / 3) - 1;
		let year = today.getFullYear();
		if (index < 0) {
			index = 3;
			year -= 1;
		}
		return { year, quarter: QUARTERS[index] };
	}

	const start = last_quarter();

	frappe.query_reports["OSS Return Malta"] = {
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
				default: start.year,
			},
			{
				fieldname: "quarter",
				label: __("Quarter"),
				fieldtype: "Select",
				options: QUARTERS.join("\n"),
				reqd: 1,
				default: start.quarter,
			},
			{
				fieldname: "show_invoices",
				label: __("Show Invoices"),
				fieldtype: "Check",
				default: 0,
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
})();
