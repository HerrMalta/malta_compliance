// Recapitulative statement of intra-Community supplies for a calendar quarter or month, with the upload files of the
// MTCA portal (README, "Recapitulative statement").
(() => {
	const QUARTERS = ["Q1", "Q2", "Q3", "Q4"];
	const MONTHS = [
		"January",
		"February",
		"March",
		"April",
		"May",
		"June",
		"July",
		"August",
		"September",
		"October",
		"November",
		"December",
	];
	const METHOD = "/api/method/malta_compliance.vat.recap_books.download";

	// The last quarter that has ended.
	function last_quarter() {
		const today = new Date();
		let index = Math.floor(today.getMonth() / 3) - 1;
		let year = today.getFullYear();
		if (index < 0) {
			index = 3;
			year -= 1;
		}
		return { year, period: QUARTERS[index] };
	}

	function download(report, file_format) {
		const filters = report.get_filter_values();
		if (!filters.company || !filters.year || !filters.period) {
			frappe.msgprint(__("Set Company, Year and Period first."));
			return;
		}
		const left_out = (report.data || []).filter((row) => row.kind === "line" && !row.in_file);
		const start = () => {
			const query = new URLSearchParams({
				company: filters.company,
				year: filters.year,
				period: filters.period,
				file_format,
			});
			window.open(`${METHOD}?${query.toString()}`);
		};
		if (!left_out.length) {
			start();
			return;
		}
		const escape = frappe.utils.escape_html;
		const items = left_out
			.map((row) => `<li>${escape(row.full_vat_number || row.name || "")}: ${escape(row.remark)}</li>`)
			.join("");
		frappe.confirm(
			`${__("These lines are not in the upload file:")}<ul>${items}</ul>${__("Download the file without them?")}`,
			start,
		);
	}

	const start = last_quarter();

	frappe.query_reports["Recapitulative Statement Malta"] = {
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
				fieldname: "period",
				label: __("Period"),
				fieldtype: "Select",
				options: QUARTERS.concat(MONTHS).join("\n"),
				reqd: 1,
				default: start.period,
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
			if (data && data.kind === "line" && !data.in_file) {
				value = `<span class="text-danger">${value}</span>`;
			}
			if (data && data.bold) {
				value = `<b>${value}</b>`;
			}
			return value;
		},
		onload(report) {
			report.page.add_inner_button(__("Pipe File"), () => download(report, "pipe"), __("Download"));
			report.page.add_inner_button(__("XML File"), () => download(report, "xml"), __("Download"));
		},
	};
})();
