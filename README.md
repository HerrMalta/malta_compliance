### Malta Compliance

Malta tax helpers for ERPNext: place of supply and tax treatment of every sale, VAT return, recapitulative statement, One Stop Shop, income tax, provisional tax, social security contributions (SSC) and a tax calendar of the declarations and payments due

### Desk

The entry "Malta Compliance" on ERPNext's rail, the column of module icons at the left of the desk, opens the sidebar "Malta Compliance". Its labels are the names of the records and reports without "Malta"; a name in brackets is given for a label with other words:

| Group | Entries |
|---|---|
| (top) | Home (the start page), Tax Calendar, Tax Payments, Declarations (Malta Declaration) |
| VAT | VAT Return, Article 11 Declaration (VAT Declaration Article 11 Malta), Article 12 Notices (VAT Article 12 Malta) |
| EU Sales | Recapitulative Statement, Recapitulative Entry, OSS Return, Place of Supply Threshold |
| Income Tax | Income Tax Computation, Provisional Tax, "Social Security (SSC)" (Social Security Contributions Malta), Capital Allowances |
| Setup (closed by default) | Taxpayer, Tax Year, VAT Registration, OSS VAT Rates, Settings (Malta Compliance Settings) |

The start page, the workspace "Malta Compliance", shows the counters "Tax Tasks To Do" and "Tax Tasks Overdue" and links to the tax calendar, the tax payments, the declarations and the settings.

The Dock record `malta_compliance/dock/malta_compliance/malta_compliance.json` mounts the entry on ERPNext's rail; Frappe shows no apps-screen tile for a mounted app. The icons of the entry and of the sidebar header are in `malta_compliance/public/icons/module-icons.svg`.

### Company setup for a self-employed individual

`malta_compliance.setup.company.setup_company` sets up an ERPNext company for a self-employed individual in Malta:

- a chart of accounts (`setup/chart_self_employed.json`) with revenue split by place of supply, expense categories, VAT accounts, capital allowances, and owner capital and drawings;
- the tax categories of the Maltese VAT return (section "VAT categories") and of the registrations under Articles 11 and 12, for a registration under Article 10 the sales and purchase tax templates of the return, for a registration under Article 12 the purchase tax templates of its categories, the sales templates of the Union scheme (`setup/vat.py`), and the record "Malta VAT Registration" of the company; a company under Article 11 receives only the templates of the Union scheme and books purchases gross;
- bank accounts, company address, fiscal years, default accounts, a service item, the Sales Invoice field "Original Invoice No" for invoices issued outside ERPNext, the fields of the place of supply (section "Place of supply and tax treatment of a sale") and the Sales Invoice field "Triangular Trade" (section "Recapitulative statement").

The function is idempotent and takes all personal data as arguments:

```bash
bench --site <site> execute malta_compliance.setup.company.setup_company --kwargs '{"company_name": "...", "abbr": "...", "vat_article": 10, "tax_id": "MT...", "banks": [{"bank": "...", "swift_number": "...", "account_name": "...", "account_number": "1110", "iban": "..."}], "fiscal_years": [2025, 2026]}'
```

`vat_article` is 10 or 11; `tax_id` is the registration number under that article and `vat_registered_from` its effective date. `article_12_number` or `article_12_from` add a registration under Article 12 beside one under Article 11, and `activity` sets the activity category of the record. `malta_compliance.setup.vat.boxes()` returns the VAT return boxes of each tax category. When a site is migrated to a new version of the app, its patches add the tax categories, templates, chart accounts and asset categories of that version to every company set up by the app.

### VAT return

The report "VAT Return Malta" computes the VAT return of a registration under Article 10 for a calendar quarter, or for other dates such as the first period of a new registration, from the submitted Sales and Purchase Invoices of the period by their tax categories (`malta_compliance/vat/categories.py`). Opening invoices are left out. The legal basis of the boxes, the rates and the deduction of self-charged VAT, with citations and the points no source settles, is in [docs/vat.md](docs/vat.md).

- **Layout**: the lines of a tax accountant's worksheet in four sections (intra-community and non-EU trade, reverse charge, domestic supplies and exports, domestic purchases and imports) with the box numbers of the return form (VAT Form 003/2011), the sub-lines by rate and by deduction, the subtotals and the lines of boxes 17, 26 and 42. Every box and sub-line is reached by a tax category. Print and PDF follow the worksheet (`vat_return_malta.html`).
- **Amounts**: the tax base is the net total in company currency. The VAT of purchases, self-charged (boxes 6 and 7) and deducted (boxes 13 to 15 and 34 to 38), is the rate times the tax base of each line, exact within its box and rounded to the cent when the box is shown (the rate of the invoices' VAT rows, or of the category's tax template for rows holding an amount); the VAT of sales (boxes 23 to 24) is the amount of the tax rows as invoiced. The subtotals and boxes 17, 26 and 42 add the boxes as shown, in whole cents, as the return form does (box 8 is box 6 plus box 7 as shown). The note under the report gives the VAT payable of the invoices as booked on the VAT accounts 1310, 1320, 2210 and 2220; it differs by cents from the computed one. Box 42 is box 26 plus box 40 less boxes 39 and 41; Tax Payable is box 42 less the Excess Credit B/F, and Excess Credit is the negative of Tax Payable when it is below zero. Boxes 40 and 41 and the credit brought forward are filters of the report.
- **Checks**, in the note under the report: invoices without a VAT category of the return, drafts dated in the period, tax rows not counted as VAT, entries on the VAT accounts not explained by the counted invoices, and the settlement entry of the period. "Show Invoices" lists each invoice under its line.
- **Settlement**: "Create VAT Settlement" (Accounts Manager) creates a draft Journal Entry dated the last day of the period. It clears the period's movements of 1310, 1320, 2210 and 2220 against 2290 VAT Settlement at the VAT payable as filed in box 42, with a difference of at most 0.10 to the books on the Round Off account of the company; 3230 holds the VAT on private acquisitions and is not cleared. The entry carries the period in the Journal Entry fields "VAT Return From" and "VAT Return To"; the report names it and reports a later change of the period's invoices. A period with drafts, invoices without a category of the return, unexplained entries on the VAT accounts or an existing settlement entry is not settled. Refunds and payments are booked on 2290 from the bank statement. Scripts call `malta_compliance.vat.settlement.create_settlement`.
- **Not covered**: partial deduction (a purchase used partly for the business, partial exemption), the customer's self-charge under a direction of the Commissioner, and settlement entries with adjustments of boxes 40 and 41.

The lines, the totals and the settlement amounts are computed in `malta_compliance/vat/return_form.py`, which imports no Frappe.

### VAT categories

Every invoice carries one tax category; a category enters its boxes with the net total of the invoice, and a sub-line by rate receives the invoice by the rate of its VAT rows. The template of a category (Article 10) is named "<category> - <company abbreviation>". A reverse charge is at the Maltese rate of the goods or services; a reverse-charge category without a rate in its name is at 18%.

| Category | Boxes | Template rows |
|---|---|---|
| VAT Box 1 EU business customer liable | 1 | 2210 at 0% |
| VAT Box 2 Supply outside Malta | 2 | 2210 at 0% |
| VAT Box 2 Services Union scheme, VAT Box 2 Goods distance sales Union scheme | 2 (supplies taking place in another Member State, declared in the Union scheme) | 2230 Output VAT OSS at the rate of the Member State of consumption, set on each invoice |
| VAT Box 18/23 Malta 18% | 18/23 | 2210 at 18% |
| VAT Box 18 Malta tax in danger customer liable, and its 7% (18a), 12% (18b) and 5% (19) categories | 18, 18a, 18b or 19, no tax (supply under the Commissioner's direction that the customer pays its VAT) | 2210 at 0% |
| VAT Box 18a/23a Malta 7%, 18b/23b Malta 12%, 19/24 Malta 5% | 18a/23a, 18b/23b, 19/24 | 2210 at the rate |
| VAT Box 20 Exempt with credit or export, VAT Box 21 Exempt without credit | 20, 21 | 2210 at 0% |
| VAT Box 3/6 9/13 EU goods for resale reverse charge, and its 5% category | 3/6, 9/13 | 1320 and 2220 at the rate, net zero |
| VAT Box 3/6 9/13 EU goods for resale exempt 0% | 3, 9 (exempt acquisition, such as food and pharmaceuticals), no tax | none |
| VAT Box 3/6 9a/13a EU services reverse charge, and its 12%, 7% and 5% categories | 3/6, 9a/13a | 1320 and 2220 at the rate |
| VAT Box 3/6 10/14 EU capital goods reverse charge, and its 5% category | 3/6, 10/14 | 1320 and 2220 at the rate |
| VAT Box 4/7 11/15 Non-EU services reverse charge, and its 12%, 7% and 5% categories | 4/7, 11/15 | 1320 and 2220 at the rate |
| VAT Box 3/6 EU purchases not deductible 18%, 12%, 7% and 5% | 3/6 only, payable through box 17 | 5960 Non-recoverable VAT and 2220 |
| VAT Box 4/7 Non-EU services not deductible, and its 12%, 7% and 5% categories | 4/7 only | 5960 and 2220 at the rate (18% without a rate in the name) |
| VAT Box 3/6 EU goods for private use not deductible, and its 5% category | 3/6 only | 3230 and 2220 at the rate |
| VAT Box 4/7 Non-EU services for private use not deductible, and its 12%, 7% and 5% categories | 4/7 only | 3230 and 2220 at the rate (18% without a rate in the name) |
| VAT Box 27/34 Malta goods for resale 18%, 28/35 5% | 27/34, 28/35 | 1310 at the rate |
| VAT Box 29 Malta exempt purchases for resale | 29 | none |
| VAT Box 30/36 Malta capital goods 18% and 5% | 30/36 | 1310 at the rate |
| VAT Box 31/37, 31a/37a, 31b/37b, 32/38 Malta services and overheads at 18%, 7%, 12%, 5% | 31/37 to 32/38 | 1310 at the rate |
| VAT No return box | none: purchases without VAT in the return, and Maltese VAT that is not deductible or not claimed (booked gross) | none |

- **VAT not deductible**: self-charged VAT on purchases whose VAT is not input tax (VAT Act, Tenth Schedule, item 3: tobacco, alcohol, works of art, motor vehicles, vessels and aircraft with their upkeep, entertainment and hospitality) or which serve exempt supplies without credit (item 5(2)) is in box 3/6 or 4/7 only. The template books it on 5960 Non-recoverable VAT; for a fixed asset the row is booked on the fixed asset account of the asset, and the Asset's purchase amount is the net amount plus that VAT. Goods acquired for private use, and services of box 4 for private use, hold the VAT on 3230 VAT on Private EU Acquisitions.
- **Imports** from outside the EU enter boxes 27 to 32 with the import VAT paid at customs, in the categories of those boxes.
- **Lines at several rates**: a line at another rate than the invoice's category carries the Item Tax Template of its rate, "Malta VAT 18%", "12%", "7%", "5%" or "0%" with the company abbreviation, created by the setup for a registration under Article 10 or 12. The report enters the lines of each rate, by the rate ERPNext applied to them, in the category of the invoice's kind at that rate, such as boxes 31/37 and 31a/37a for an overheads invoice with a line at 7%; a line at a rate without a category of that kind is named in the note and not counted. The setup switches off ERPNext's "Automatically add Taxes and Charges from Item Tax Template", which would add a row for every VAT account of the template. Details in [docs/vat.md](docs/vat.md), "Lines at several rates".

### Recapitulative statement

The report "Recapitulative Statement Malta" lists the intra-Community supplies of goods and the services whose VAT the customer in another Member State pays, for a calendar quarter or month, as the MTCA portal takes them, and writes its upload files. The legal basis, with citations, the periods of the rules and the points no source settles, is in [docs/recapitulative-statement.md](docs/recapitulative-statement.md).

- **Sales**: the submitted Sales Invoices with the category "VAT Box 1 EU business customer liable" (until 2024 also "VAT Art 11 Box 2 Services EU business customer liable") and those with the Sales Invoice field "Triangular Trade", without opening invoices. Each item enters the goods or the services by its field "Malta Supply Kind", a fixed asset without it the goods; the customer's VAT number is the field "Tax Id" of the invoice, else of the customer. A credit note reduces the line in the period of its date.
- **Malta Recapitulative Entry**: a submitted record for a supply without a Sales Invoice: a transfer of own goods to another Member State, under the company's VAT number there with the value of the goods, or goods dispatched under call-off stock arrangements, with the VAT number of the intended customer.
- **Report**: filters Company, Year, Period (Q1 to Q4 or a month) and Show Invoices. One line per Member State, triangular trade and VAT number with the name and the value of the goods and of the services, the total line of the portal, and the call-off stock. The VAT number is shown with its country prefix, as the portal's form takes it. A line without a valid VAT number of a Member State, or below zero after credit notes, is marked with the reason and left out of the upload files. The note gives the due date (the 15th day of the following month), whether a quarterly statement is allowed (goods of at most 50,000 in the quarter and in each of the four preceding quarters), the registrations, drafts and the penalty for a late statement. Print and PDF follow the layout of the MTCA printout (`recapitulative_statement_malta.html`).
- **Upload files**: "Download" > "Pipe File" or "XML File" writes the lines accepted by the portal in the format of MTCA's file guidelines, for "Load File" on the portal while the declaration has no lines. Scripts call `malta_compliance.vat.recap_books.download` (company, year, period, `file_format` `pipe` or `xml`).
- **Not covered**: statements before 2010, services exempt in the Member State in which they are taxable, a date of supply other than the posting date, and corrections of a submitted statement.

The rules are held with their periods of validity and their sources in `malta_compliance/vat/recap_rules.py`; the lines, the threshold and the files are computed in `malta_compliance/vat/recap.py`. Both modules import no Frappe.

### VAT registrations under Articles 11 and 12

The record "Malta VAT Registration" holds the registrations of a company with the first and last day of each: under Article 10 or Article 11, and under Article 12 beside Article 11. Two reports read it. The legal basis, with citations, the periods of the rules and the points no source settles, is in [docs/vat-articles-11-12.md](docs/vat-articles-11-12.md).

- **Article 11**: the company charges no VAT and deducts none. A sale is booked as invoiced and a purchase at the amount paid, without VAT rows; each invoice carries a category "VAT Art 11 ..." naming its box of the declaration, or "VAT No return box" for a purchase outside it.
- **Article 12**: a purchase whose VAT the company pays in Malta carries a category "VAT Art 12 ..." naming the origin, the kind and the rate: services from the EU or from outside it at 18%, 12%, 7% and 5%, goods from the EU, goods for re-sale and capital goods at 18% and 5%. Its template "<category> - <company abbreviation>" books the VAT on 5960 Non-recoverable VAT, or on the fixed asset account of an asset, and deducts it on 2220 Output VAT Reverse Charge. A payment to the Commissioner is booked as a debit on 2220.
- **Report "VAT Declaration Article 11 Malta"**: filters Company and Year. The four boxes of the declaration (sale of goods, provision of services, purchases of stock for re-sale, purchases of capital assets) from the submitted invoices of the calendar year, without opening invoices; "Show Invoices" lists each invoice under its box, with the amount of its lines of fixed assets in the column "Capital Assets" and the amount counted towards the turnover in the column "Turnover". Below them, the turnover against the limit of a small enterprise: from 2025 the supplies taking place in Malta in the calendar year and in the preceding one against 35,000, with the date on which the limit is exceeded; until 2024 the turnover of the twelve months before each calendar quarter against the limit of the activity of the record. The turnover leaves out every line of a fixed asset, whatever the tax category of its invoice; the other lines of the sale of a capital asset count. The last row holds the goods acquired from other Member States against the acquisitions threshold of 10,000. A row or a name of an invoice not readable by the user is left out, and the note states the number of rows left out.
- **Report "VAT Article 12 Malta"**: filters Company, Year and the date up to which payments are read. One row per purchase acquired or received in the year, as in the notice of payment: invoice date, date of the acquisition or supply, goods or services, from the EU or not, value, VAT and due date. The debits on 2220 from vouchers other than Purchase Invoices are applied to the notices in the order of their due dates, which gives the amount paid and the amount open of each. Below them, the three lines of the annual declaration with their totals.
- **Checks**, in the note under each report: the registrations of the record, invoices without a category of the registration, drafts dated in the year, a service to a business customer in another Member State or an exceeded acquisitions threshold without a registration under Article 12, the due date of the declaration (15 March of the following year), and the rates of interest and of the penalty for a late declaration.
- **Not covered**: the registrations under Articles 11A and 11B, exempt without credit supplies of an Article 11 company, the turnover of related persons, new means of transport and excise goods, self-charged VAT at 7%, and the amounts of interest and penalties.

The rules are held with their periods of validity, from 1999, and their sources in `malta_compliance/vat/rules.py`; the boxes, the limit tests and the notices are computed in `malta_compliance/vat/declaration.py` and `malta_compliance/vat/article12.py`. The three modules import no Frappe. `REVIEWED_UP_TO` names the last calendar year checked against the sources; later years produce a warning.

### Default sales taxes

The app sets the default Sales Taxes and Charges Template of a company from its current VAT registration. ERPNext enters the default in a new sale without a template. Submitted invoices do not change.

- **Article 10**: the template "VAT Box 18/23 Malta 18%".
- **Article 11**: "VAT Art 11 Box 1 Sale of goods" for the activity *Supply of goods*, otherwise "VAT Art 11 Box 2 Services in Malta". The app creates both templates with the category of the declaration and without VAT rows.
- **Article 12 alone, or no current registration**: no default.

The category and the rate are checked for each sale, because the registration does not determine them. A default set by hand to another template is not changed, and a disabled template stays disabled. The registration is read when it is saved and once a day, so a registration with a later first day takes effect on that day.

### Place of supply and tax treatment of a sale

The app decides the place of supply of every sale of a company established only in Malta and registered under Article 10 or Article 11, by the rules of the Third Schedule to the VAT Act with their periods since 2010, and the tax categories fitting that place. The legal basis, with citations, the periods of the rules and the points no source settles, is in [docs/place-of-supply.md](docs/place-of-supply.md).

- **Facts**: on an Item, and on a Sales Invoice Item for a row differing from it, "Malta Supply Kind", "Malta Place of Supply Rule" (the item of Part Two for a service; empty is the general rule), "Malta Special Goods" (new means of transport, excise goods, margin scheme, goods supplied on board or through a network) and "Malta VAT Exemption" with "Malta VAT Exemption Item" (Fifth Schedule). On a Sales Invoice, in the section "Place of Supply": "Goods Dispatched by the Seller", "Country of the Place of Supply" (Malta by default), "Country Where the Transport Ends", "Goods Installed or Assembled by or for the Seller", "Streamed or Virtual", "Proof of Business Status Held" (also on the Customer, for a business customer outside the Community without a VAT number), "Tax as Invoiced" and "Customer's Country" (for an invoice without a billing address). The submission writes the customer's country, the proof and the facts of each row to fields of their own; a later change of the address, the Customer or the Item leaves a submitted invoice unchanged. An amended or duplicated invoice has the facts entered on the rows of its source and, for each empty one, the present value of the Item. Its customer's country is the present one of its billing address; without a billing address an amended invoice has the country entered on the cancelled one, and any other invoice that of the customer's primary address or of the evidence.
- **Method**: `malta_compliance.vat.sale.treatment` (company, posting date, customer or its facts, lines with item and amount net or including VAT, facts of the sale) returns for a sale not yet booked the place of each line with its provision, the tax category, the Item Tax Template of a Maltese rate and the income account, groups the lines into the Sales Invoices to write, one per tax category and, for the Union scheme, per Member State of consumption, with the rows of the company's Sales Taxes and Charges Template, and lists missing facts, missing rates of the Union scheme and cases not covered. A country of the customer or of the facts names a Country by its code or its name; any other value, and a name of a fact unknown to the method, is refused.
- **Category check**: the submission of a Sales Invoice of a company registered under Article 10 or 11 on the date is stopped when the invoice has no tax category or its tax category does not fit the place of supply of a line, with the item rows, the place and its provision, and the expected category. A credit note or debit note has the tax category of the invoice it corrects; in a category of the Union scheme it is stopped as well when a row without a link to the corrected row can belong to rows in different Member States. A line declared in the Union scheme needs a rate of its Member State in "Malta OSS VAT Rate". Under Article 10 an invoice of a Malta rate category is stopped as well when a row carries the Item Tax Template "Malta VAT 0%" and neither the row nor its Item names an exemption. Not checked: an invoice marked "Tax as Invoiced", opening invoices, Sales Invoices consolidated from POS Invoices, and lines whose place is not decided.
- **Article 11**: goods taking place outside Malta carry "VAT Art 11 Box 1 Goods outside Malta". The expected category of goods in Malta is "VAT Art 11 Box 1 Sale of capital asset" for a fixed asset and "VAT Art 11 Box 1 Sale of goods" for other goods, that of services in Malta "VAT Art 11 Box 2 Sale of capital asset" for a fixed asset and "VAT Art 11 Box 2 Services in Malta" for other services; both categories of a kind fit. A sale of a fixed asset taking place outside Malta carries the category of its place, and the declaration leaves every line of a fixed asset out of the turnover of the limit.
- **Not covered**: passenger and goods transport through several countries for a non-taxable person, chains of supplies, goods imported into the Community, supplies through gas and electricity networks, distance sales dispatched from another Member State to a third one, the effective use and enjoyment of item 12, and the conditions of an exemption.

The rules are held with their periods of validity and their sources in `malta_compliance/vat/oss_rules.py` and decided in `malta_compliance/vat/place.py`, both without Frappe; `malta_compliance/vat/sale.py` reads the sale and the books.

### Place of supply and One Stop Shop

Two independent rules decide where a sale to a consumer in another Member State takes place, and the Union scheme of the One Stop Shop declares the VAT of the other Member States in one quarterly return in Malta. The legal basis, with citations, the periods of the rules and the points no source settles, is in [docs/oss.md](docs/oss.md).

- **Rule 1, the kind of supply**: the field "Malta Supply Kind" of an Item, or of a Sales Invoice Item for a row differing from it, names Telecommunications, broadcasting or electronic services (such as software and its updates supplied over the internet), Goods or Services; empty means Goods for a stock item or a fixed asset and Services otherwise; an intangible asset is set to Services, as the setup does on the Items "CA 02 Computer Software" and "CA IP Intellectual Property". A service of that kind to a consumer takes place where the consumer is (from 2015), to a business customer where the business is established. The table "Evidence of the Customer's Location" of a Sales Invoice holds the items of evidence (billing address, IP address, bank details and the others of Regulation (EU) No 282/2011, art. 24f) with the country each names and who provided it.
- **Rule 2, the place-of-supply threshold**: while these services and the distance sales of goods (Sales Invoice field "Goods Dispatched by the Seller") to consumers in other Member States stay within 10,000 in the current and the preceding calendar year, they take place in Malta, unless the option for the customer's Member State applies (section "Place of Supply Options" of the Malta VAT Registration: notice, first and last day, for services and for goods; an option notified before 17 April 2025 covers both kinds for its whole period). From 2027 a registration under the Union scheme counts as the option.
- **Union scheme**: a row "Union scheme" of the Malta VAT Registration holds the registration, beside a registration under Article 10 or Article 12. A sale declared in it carries "VAT Box 2 Services Union scheme" or "VAT Box 2 Goods distance sales Union scheme" (Article 11: "VAT Art 11 Box 2 Services Union scheme", "VAT Art 11 Box 1 Goods distance sales Union scheme"); its VAT is on 2230 Output VAT OSS, outside the VAT return and its settlement. Payments to the Commissioner and refunds of the Member States are booked on 2230 from the bank statement. "Malta OSS VAT Rate" holds the standard and reduced rates of each Member State by period, filled from the Commission's Taxes in Europe Database with every migration; a later change is entered as a new period.
- **Report "Place of Supply Threshold Malta"**: filters Company, Year and Show Invoices. The threshold, the value of the preceding and of the current year, the value of the electronic services to consumers measured against the evidence limit of 100,000, and every sale with its running total, place of supply, tax category, expected category and evidence check; without "Show Invoices" only the sales to check. The note names the sale by which the threshold is exceeded, the options and the Union scheme, and lists the sales whose category does not fit their place of supply, whose place is not decided or whose evidence does not suffice, and the invoices marked "Tax as Invoiced" with their expected category. The report lists a sale only when the user may read its Sales Invoice, and the note states the number of rows left out; the threshold counts every sale. The category of an invoice consolidated from POS Invoices is not checked, as at its submission.
- **Report "OSS Return Malta"**: filters Company, Year, Quarter and Show Invoices. The return of the quarter (Mini One Stop Shop until 30 June 2021): per part (services, goods dispatched from Malta) and Member State of consumption, the one in which each invoice line takes place, the rates with their type, taxable amount and VAT; the corrections of earlier quarters by credit notes and debit notes; the balance per Member State, a negative one reimbursed by that state; the total due and its due date. The note lists the sales outside the registration, lines not counted or without a decided place, drafts, amendments of returns of the Mini One Stop Shop, corrections after the three years, rates not in Malta OSS VAT Rate, invoices in other currencies and the movements of 2230. Print and PDF follow the return (`oss_return_malta.html`).
- **Booking scripts** call `malta_compliance.vat.oss_books.place_of_supply` (company, posting date, kind, country, business, net, dispatched, and `against` for a credit note) or `malta_compliance.vat.sale.treatment` (section "Place of supply and tax treatment of a sale"); `place_of_supply` returns where the sale takes place, the source, the registration under the Union scheme, the fitting tax categories, the rates of the Member State of consumption and the threshold of the year.
- **Not covered**: suppliers established in more than one Member State, goods dispatched from other Member States, electronic interfaces as deemed suppliers, the non-Union and import schemes, distance sales of goods before 1 July 2021, the place of supply before 2010, and the presumptions of a fixed land line, SIM card or decoder.

The rules are held with their periods of validity and their sources in `malta_compliance/vat/oss_rules.py`; the place of supply and the threshold are computed in `malta_compliance/vat/place.py`, the return in `malta_compliance/vat/oss.py`. The three modules import no Frappe.

### Capital allowances

ERPNext's asset module computes the Maltese tax depreciation for assets of the categories `CA 01` to `CA 18` (the Schedule to S.L. 123.01), `CA IP` (intellectual property, ITA art. 14(1)(m)) and `CA IB` (industrial buildings and structures); `CA Land` carries no allowance. The legal basis, with citations and the points no source settles, is in [docs/capital-allowances.md](docs/capital-allowances.md). `setup_company` creates the categories, their accounts and one fixed-asset Item per category; the Items of `CA 02` and `CA IP` carry the kind Services, those of `CA IB` and `CA Land` the exemption without credit of the Fifth Schedule, Part Two, item 1(2), for the transfer of immovable property ([docs/place-of-supply.md](docs/place-of-supply.md)).

- **Schedule**: straight line over the minimum number of years of the category (more years are accepted), a full year in the year of first use (the Available-for-use Date), no allowance in the year of disposal unless the asset leaves on the last day of the fiscal year. Industrial buildings: 2% a year, plus 10% in the first year for a building entered as "New building, not used before" in the required field "Building Condition". Intellectual property: at least 3 years, or the whole cost in the year of first use with "Deduct in One Year"; the instalment of the year of a sale is deducted.
- **Private use and vehicle cap**: the business use of an asset ("Business Use", per fiscal year in "Business Use per Year") and the EUR 14,000 cap of S.L. 123.07 rule 3 for cars ("Vehicle Outside the Cost Cap" for vehicles outside rule 3(4)) reduce the allowance. For each depreciation entry an adjustment entry moves the private share to 3200 Drawings and the capped excess to 3240 Non-deductible Capital Allowances.
- **Disposals**: a sale through a Sales Invoice, or scrapping (with "Disposal Value" for an asset taken into private use), is followed by an adjustment that brings the result on 6200 to the balancing allowance or charge of ITA art. 24, with proceeds of a capped vehicle apportioned by 14,000 / cost. Results outside the balancing statement (intellectual property, assets without any allowance, proceeds above cost) go to 3240; for intellectual property the report shows the capital gain of ITA art. 5 on the cost less the deductions claimed. ERPNext rejects a disposal dated before a booked year-end depreciation entry; that entry is cancelled first, which cancels its adjustment as well.
- **Choice of category**: software bought as a licence to use is `CA 02` (4 years); `CA IP` is meant for software whose copyright or exclusive licence the business holds. An asset brought into the business from private ownership is entered at its open-market value on the date of first business use, not above its original cost, with that date as Available-for-use Date. Both are readings of the law without an official statement (docs/capital-allowances.md, "Readings").
- **Accounts and return**: 6100 (wear and tear), 6120 (industrial buildings) and 6110 (intellectual property) correspond to lines 24, 23 and 22 of the MTCA profit and loss form. The profit in ERPNext equals the taxable profit of the source before the limits of the tax computation: unabsorbed allowances (art. 14(1)(f) proviso (ii)) and part (b) of the one-year option above the income produced by the asset.
- **Report** "Capital Allowances Malta": allowances, deductible amounts and tax written-down values per asset and fiscal year, the balancing statements of the year, and the check of part (b) of the one-year option.
- **Not covered**: the replacement election of art. 24(3), finance leases and leased vehicles (lease payments are expenses), assets first used before 2001 and aircraft acquired before 2018. Value adjustments, capitalised repairs, longer asset lives, asset capitalization and splits are rejected for these categories; an improvement is a separate asset.

The rules are held with their periods of validity in `malta_compliance/assets/rules.py`. Values tied to acquisition or first use are frozen on the asset when it is submitted, so a later change of the law leaves existing assets unchanged. `REVIEWED_UP_TO` names the last year of assessment checked against the law; later years produce a warning.

### Income tax, provisional tax and Class 2 contributions

The record "Malta Taxpayer" holds the facts of a taxpayer, or of a married couple, that hold for every year. The record "Malta Tax Year" holds the return data of one basis year; a year without such a record is built from the Malta Taxpayer and the books. Four reports compute from them. The legal basis, with citations and the points not settled by any source, is in [docs/income-tax.md](docs/income-tax.md). The scope is a resident self-employed individual, single or married, with trade income taxed at the rates of ITA art. 56(1).

- **Malta Taxpayer**: tax status, qualifying children, per person the year of birth and the dates of the self-occupation, the companies in the books with the person carrying on each trade, and one row per filed return (net profit of each spouse, chargeable income, tax charged). A year with a filed return takes its profits and tax from that row, any other year the profit of the listed companies from the books; the net profits of a filed return are the Class 2 base of the following year. The first year of a self-occupation is charged at the lowest Class 2 rate.
- **Malta Tax Year**: tax status (single, married, single parent), qualifying children, the companies whose profit enters the return with the spouse carrying on each trade, amounts outside the books (trade profit, employment or pension income, other income, deductions, tax credits, tax at source), the payments made in the basis year, and the figures of the return as filed. It is needed only where a year differs from the Malta Taxpayer, such as payments made outside the books; a saved record of a year takes precedence over the year built from the Malta Taxpayer. The field "Taxpayer" links to the Malta Taxpayer: once it and the basis year are chosen, a new record is filled with the values the reports would build for that year, and the records of the other years of the same taxpayer are found by it.
- **Profit**: income less expenses of each listed company in the calendar year, without the interest income on account 4920, which the report names separately. Each income and expense account is rounded to the nearest euro, and the profit is the sum of the rounded accounts, as in a profit and loss account presented in whole euro. The taxpayer's own Class 2 contributions and tax payments belong on the equity accounts 3220 and 3210 and are not deducted; account 5950 is for contributions paid for employees.
- **Payments**: "Get Payments from the Books" lists the payments booked in the basis year on 3210 and 3220 of the listed companies; a built year reads them directly. A row of a Journal Entry on these accounts can name the kind of the payment in the field "Malta Tax Payment Kind", which can also be changed after the entry is submitted; that kind is taken. A payment without it receives a kind by account and amount: a payment on 3220 is a Class 2 contribution of the year; a payment on 3210 is provisional tax of the year when it equals an instalment of the year, provisional tax of the preceding year when it equals an instalment of that year, and otherwise the settlement of the preceding year. The kind of a row of a saved record can be changed; a row without a kind, or with the kind Other, is not counted, and the reports say how many there are. The reports of a year read the payments for it from its own record and from the record of the following year. A duplicate of a saved record is created without its payments.
- **Report "Tax Payments Malta"**: filters Company, Year and an as-of date. For the Malta Taxpayer listing the company, all payments falling due in the year by due date: the balance of the preceding year's tax on 30 June, the three provisional tax instalments and the three Class 2 periods of each self-occupied person, with the amount due, paid, open and the addition on late parts. "Pay" on an open row, or the button "Record Payment", opens a dialog with the open rows booked under the same company: the payment date, the account paid from (a bank or cash account, or 3200 Drawings for a payment from private money), a reference, and the rows paid with one transfer, each with its amount. It submits one Journal Entry: provisional tax and the balance of the tax on 3210 in the report's company, Class 2 on 3220 in the company of the person's trade, each row with its kind; a payment made in the year after the row's year takes the kind for the preceding year. As every payment of a kind, it is applied to the instalment or period due first. A bank payment is reconciled with its statement line when exactly one unreconciled withdrawal of the same amount lies within five days, and a saved Malta Tax Year of the payment's year lists the payment.
- **Report "Income Tax Computation Malta"**: the computation in the order of the return of income, in whole euro: chargeable income, for a married couple the separate and the joint computation and the lower tax charged, the rebate for certain income brackets up to basis year 2024, tax credits, tax at source, provisional tax paid and the balance due on 30 June of the year of assessment.
- **Report "Provisional Tax Malta"**: the benchmark from the record of the basis year two years earlier (the tax as filed, else as computed), the instalments of 20%, 30% and 50% due on 30 April, 31 August and 21 December, the limit of a P.T. Reduction Form, the payments applied in the order of the instalments, and the additional tax on late parts.
- **Report "Social Security Contributions Malta"**: per self-occupied person the weekly Class 2 rate from the net profit of the preceding year (categories SA, SB and SC by year of birth), the Mondays of the three four-month periods, the payments, and the addition on late parts. The first calendar year of an activity is charged at the rate SA. A person in insurable employment is marked on the record and left out.
- **Not covered**: the final tax on rental income, the tax on part-time work, the pension exemption and rebate, non-residents, the minimum tax of non-domiciled individuals, directors' fees of a spouse, the relief of double taxation, the amounts of personal deductions and tax credits, Class 2 contributions of farmers, the pro-rata option, Class 2 arrears paid in a later year at the rate of that year, and a change of the tax status during a year.

The rules are held in `malta_compliance/tax/rules.py` with their periods of validity, their source and its status: law, MTCA table without a Legal Notice, MTCA return guide, or announced in a Budget speech. The reports name the source of every table used. The computations import no Frappe and are tested without a site.

### Tax calendar

The report "Tax Calendar Malta" lists the declarations and payments of a calendar year for one company, or for every company and Malta Taxpayer in the books, with the day from which each can be done, its due date and its status. The due dates, the VAT tax periods and the readings applied are set out with their sources in [docs/tax-calendar.md](docs/tax-calendar.md).

- **Tasks**: from a Malta VAT Registration the VAT returns of Article 10, the recapitulative statements, the OSS returns, the declarations of Articles 11 and 12 and the notices of payment of Article 12; from a Malta Taxpayer the income tax returns and the payments of the report "Tax Payments Malta" (balance of the income tax, provisional tax, Class 2 contributions).
- **VAT tax periods**: a row "Article 10" of the Malta VAT Registration holds "Return Period (Months)" (1, 3 or 12) and "First Return Period Ends On", the end of the first period set by MTCA; the later periods follow from it. The field "Recapitulative Statements" of the record selects "Quarterly when allowed" or "Monthly".
- **Report**: filters Company, Year (the year of the due date) and Show Done. A task due in an earlier year and not done is listed in every later year. Columns: Status (Not yet possible, Open, Due soon, Overdue, Done), Due, Postponed To, Task, Type (declaration or payment), Company / Person, Period, Possible From, Amount, Submitted / Paid On, Reference (the MTCA reference), Malta Declaration, Prepare (opens the app report that prepares the task, with its filters set), Online (the online service of the settings) and Action. The amount of a VAT return is box 42 computed from the books, of an OSS return the total of the return, of a payment the amount open or paid.
- **Done**: a declaration is done when a record "Malta Declaration" of its kind, company (or Malta Taxpayer for the income tax return) and period exists; an income tax return also when the Malta Taxpayer holds the filed return of its basis year. A payment is done when the books show it paid.
- **Malta Declaration**: kind, company or taxpayer, period, due date, submitted on, MTCA reference, submitted by (Taxpayer, Tax accountant, Other), the printout as an attachment, and remarks. "Mark as Submitted" on a row of the report opens a dialog that writes the record with the uploaded printout; "Pay" on a payment row opens "Tax Payments Malta".
- **Malta Compliance Settings**: "List Tasks Due From" (tasks due earlier are not listed), "Due Soon (Days)" (14 when empty), the table "Online Services" with one link per kind of task, and the table "Postponed Due Dates" with the later date announced by MTCA for a due date by law.
- **Calendar file**: "Download Calendar (.ics)" writes one all-day event per task not done of the report's selection, on its due date (the postponed date when one is entered), with a reminder "Due Soon (Days)" days before.

The due dates and the periods are computed in `malta_compliance/obligations/rules.py`, which imports no Frappe; the tasks are read from the books in `malta_compliance/obligations/books.py`.

### Rights of the user

The app applies the roles and the User Permissions of ERPNext. A user limited to one company by a User Permission on Company with "Apply To All Document Types" gets the figures and the document names of that company only from the reports, methods, lists and forms of the app, in the desk and through the REST API. Two settings of ERPNext remove this limit:

- A User Permission on Company for a single document type limits the documents of that type only. The reports then answer for every company.
- The role "Prepared Report User" gives access to the stored results of reports run by other users, for every company. A user limited to some companies must not have it.

Rules of the app:

- **Company**: every report and method with a company requires read permission on it. A report without the filter definitions of the desk in its call is refused in the same way.
- **Documents of a company**: the figures of a report count every document of the company. A row or a name of a document is shown only when the user may read the document, such as an invoice of a customer allowed by the User Permissions of the user; the note under the report states the number of rows left out. "Create VAT Settlement" names the documents to be corrected by the same rule. The lines and the call-off stock of the Recapitulative Statement name each customer with its VAT number, as declared on the MTCA portal, also for a user not able to read the documents behind them.
- **Malta Taxpayer**: the record, its Malta Tax Years and the Malta Declarations of its income tax returns hold figures of every company listed in the taxpayer. A user limited to some companies reads them, in a form, a list or a report, only when every listed company is one of them. A record shared with the user is readable without this condition; its attachments are listed in its form, but not in the list of the DocType File.
- **Changes**: a change of a Malta Taxpayer, Malta Tax Year, Malta Declaration, Malta VAT Registration or Malta Recapitulative Entry requires the permission on the stored record and on its new values. The same is required for a change of a single row of the tables "Evidence of the Customer's Location" in the Sales Invoice and "Business Use per Year" in the Asset.
- **Tax calendar**: for a user not able to read the Malta Taxpayer of a company, the calendar lists its income tax return with due date and status, without the names of the saved records and without the payments of the taxpayer; the note names the years of the payments left out. The report "Tax Payments Malta" is refused with a `PermissionError`.

The checks are in `malta_compliance/rights.py`.

### Law check and tests

`tools/law_check.py` compares the texts on legislation.mt behind the rule registers, the consolidated laws and the instruments amending the Third Schedule to the VAT Act, with `malta_compliance/assets/law_versions.json`; the workflow `.github/workflows/law-check.yml` runs it monthly and opens an issue on a change. The Class 2 tables of MTCA, the Budget speeches, and the EU texts and Commission guidance behind `malta_compliance/vat/oss_rules.py` are reviewed by hand once a year.

Tests, on a test site with ERPNext and the setup wizard completed:

```bash
bench --site <test site> run-tests --module malta_compliance.tests.test_capital_allowances
bench --site <test site> run-tests --module malta_compliance.tests.test_tax_rules
bench --site <test site> run-tests --module malta_compliance.tests.test_tax_year
bench --site <test site> run-tests --module malta_compliance.tests.test_taxpayer
bench --site <test site> run-tests --module malta_compliance.tests.test_tax_payment
bench --site <test site> run-tests --module malta_compliance.tests.test_desk
bench --site <test site> run-tests --module malta_compliance.tests.test_vat_return
bench --site <test site> run-tests --module malta_compliance.tests.test_vat_rates_books
bench --site <test site> run-tests --module malta_compliance.tests.test_vat_articles_11_12
bench --site <test site> run-tests --module malta_compliance.tests.test_vat_registration
bench --site <test site> run-tests --module malta_compliance.tests.test_sales_defaults
bench --site <test site> run-tests --module malta_compliance.tests.test_oss
bench --site <test site> run-tests --module malta_compliance.tests.test_oss_books
bench --site <test site> run-tests --module malta_compliance.tests.test_place_of_supply
bench --site <test site> run-tests --module malta_compliance.tests.test_sale_books
bench --site <test site> run-tests --module malta_compliance.tests.test_corrections
bench --site <test site> run-tests --module malta_compliance.tests.test_recap
bench --site <test site> run-tests --module malta_compliance.tests.test_recap_books
bench --site <test site> run-tests --module malta_compliance.tests.test_obligations
bench --site <test site> run-tests --module malta_compliance.tests.test_obligations_books
bench --site <test site> run-tests --module malta_compliance.tests.test_rights
```

`test_tax_rules`, `test_vat_return`, `test_vat_articles_11_12`, `test_oss`, `test_place_of_supply`, `test_recap` and `test_obligations` also run without a site: `python -m unittest malta_compliance.tests.test_tax_rules malta_compliance.tests.test_vat_return malta_compliance.tests.test_vat_articles_11_12 malta_compliance.tests.test_oss malta_compliance.tests.test_place_of_supply malta_compliance.tests.test_recap malta_compliance.tests.test_obligations`.

### Installation

The app is installed with the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/HerrMalta/malta_compliance --branch main
bench install-app malta_compliance
```

### Contributing

The repository uses `pre-commit` for code formatting and linting. [pre-commit](https://pre-commit.com/#installation) is installed and enabled for the repository with:

```bash
cd apps/malta_compliance
pre-commit install
```

Pre-commit checks and formats the code with:

- ruff
- eslint
- prettier
- pyupgrade

### License

MIT
