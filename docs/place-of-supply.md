# Place of supply and tax treatment of a sale

Legal basis of the place of supply and the tax treatment of every sale as the app decides them for a supplier established only in Malta and registered under Article 10 or Article 11 of the VAT Act:

1. **Place of supply** of goods (Third Schedule, Part One) and of services (Third Schedule, Part Two), each rule with its periods since 2010-01-01.
2. **Treatment** of the place: taxable in Malta, exempt with or without credit, an export, an intra-Community supply, a supply whose VAT the customer pays in another Member State, a supply declared in the Union scheme, or a supply outside Malta, with the tax categories fitting each.
3. **The method** `malta_compliance.vat.sale.treatment` for a sale not yet booked, and the **category check** at the submission of a Sales Invoice.

Each statement cites its provision. Points not stated by any source are listed in [Readings](#readings) with the reading applied, the code applying it and its grounds. The telecommunications, broadcasting and electronic services, the place-of-supply threshold, the options and the Union scheme are described in [oss.md](oss.md), the boxes of the VAT return in [vat.md](vat.md), the registrations under Articles 11 and 12 in [vat-articles-11-12.md](vat-articles-11-12.md).

## Sources

| Source | Version read | Location |
|---|---|---|
| Value Added Tax Act, Cap. 406 (VAT Act) | Consolidated version of 2026-10-01: art. 2, 4, 7, 9, 19 and 30; Third Schedule, Parts One and Two; Fifth Schedule, Part One items 1 and 3, Part Two; Sixth Schedule, definitions 3 and 4 | [legislation.mt/eli/cap/406/eng](https://legislation.mt/eli/cap/406/eng) |
| L.N. 133 of 2009, Value Added Tax (Third Schedule) (Amendment) Regulations, 2009 | As published: regulations 2 to 7 | [legislation.mt/eli/ln/2009/133/eng](https://legislation.mt/eli/ln/2009/133/eng) |
| L.N. 533 of 2010, Value Added Tax Act (Amendment of Third Schedule) Regulations, 2010 | As published, in force from 2011-01-01 | [legislation.mt/eli/ln/2010/533/eng](https://legislation.mt/eli/ln/2010/533/eng) |
| L.N. 297 of 2018, Value Added Tax Act (Amendment of Third Schedule) Regulations, 2018 | As published, in force from 2019-01-01 | [legislation.mt/eli/ln/2018/297/eng](https://legislation.mt/eli/ln/2018/297/eng) |
| L.N. 250 of 2019, Value Added Tax Act (Amendment of Third Schedule) Regulations, 2019 | As published, in force from 2020-01-01 | [legislation.mt/eli/ln/2019/250/eng](https://legislation.mt/eli/ln/2019/250/eng) |
| L.N. 220 of 2020, Value Added Tax Act (Amendment of Third Schedule) Regulations, 2020 | As published; in force on a date set by notice, applied from 2021-07-01 (I.1) | [legislation.mt/eli/ln/2020/220/eng](https://legislation.mt/eli/ln/2020/220/eng) |
| L.N. 344 of 2024, Value Added Tax Act (Amendment of Third Schedule) Regulations, 2024 | As published, in force from 2025-01-01 | [legislation.mt/eli/ln/2024/344/eng](https://legislation.mt/eli/ln/2024/344/eng) |
| Act IX of 2025, Budget Measures Implementation Act, 2025 | As published in Gazette No. 21,423 of 2025-04-17: art. 2 and 73 | [legislation.mt/eli/act/2025/9/eng](https://legislation.mt/eli/act/2025/9/eng) |
| Constitution of Malta | Version of 2026-07-28: art. 72(4) | [legislation.mt/eli/const/eng](https://legislation.mt/eli/const/eng) |
| Value Added Tax (Forms) Regulations, S.L. 406.09 | Fourth Schedule, VAT Form 003/2011 | [legislation.mt/eli/sl/406.9/eng](https://legislation.mt/eli/sl/406.9/eng) |
| VAT Department, "Notes on how to complete the VAT Return Form" (cited below as "return notes") | For returns after 1 January 2010 | [web.archive.org copy of vat.gov.mt](https://web.archive.org/web/20120711022003/http://www.vat.gov.mt/docs/Instructions%20to%20fill%20VAT%20Return%20post%201%20January%202010.pdf) |
| Council Implementing Regulation (EU) No 282/2011 | Consolidated version of 2025-04-14: art. 6, 7, 13b, 18, 19, 31a to 41 | [eur-lex.europa.eu, CELEX 02011R0282-20250414](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02011R0282-20250414) |
| MTCA, "Supplying Services to Taxable Persons Established in the EU and Taxable and Non-Taxable Persons Established Outside the EU, Explanatory Notes" (cited below as "services notes") | Published 2025-12-23 | [mtca.gov.mt, VAT FAQs](https://mtca.gov.mt/business-tax/vat/vat/faqs) |

The law check (`tools/law_check.py`) follows the VAT Act, the amending instruments listed above, the Constitution and S.L. 406.09. The EU texts and the notes of MTCA are reviewed by hand with the year in `REVIEWED_UP_TO` of `malta_compliance/vat/oss_rules.py`.

## The customer

- **Taxable person**: a customer that has communicated a VAT identification number, in the field "Tax Id" of the invoice, copied by ERPNext from the Customer until the submission, counts as a taxable person (docs/oss.md, "Readings"); the supplier "may regard a customer established within the Community as a non-taxable person when he can demonstrate that the customer has not communicated his individual VAT identification number to him" (Regulation (EU) No 282/2011, art. 18(2)). A customer established outside the Community is a taxable person also on "any other proof which demonstrates that the customer is a taxable person and if the supplier carries out a reasonable level of verification of the accuracy of the information provided by the customer" (art. 18(3)(b)); the check field **Proof of Business Status Held** of the Customer, or of the Sales Invoice, records that proof.
- **Country**: the country of the invoice address, else of the customer's primary address, else of the evidence of the customer's location (docs/oss.md, "Readings"). The submission writes the country into the field **Customer's Country at the Submission** of the invoice, which decides from then on unless a user corrects it in **Customer's Country** ([Facts at the submission](#facts-at-the-submission)). The prefix of the VAT number names the Member State that issued it.
- **Establishment of the supplier**: "a taxable person is established in a country if he has established his economic activity or has a fixed place of establishment from which he carries on that economic activity in that country" (art. 2(2)(a)). The app decides for a supplier established only in Malta.

## Goods: Third Schedule, Part One

"The provisions of the Third Schedule shall apply for the purpose of determining the place where a supply or an intra-community acquisition or an importation takes place" (art. 7).

| Case | Place of supply | Period | Provision |
|---|---|---|---|
| Goods not transported | "where the goods are at the time when they are placed at the disposal of the person acquiring those goods": the country of the place | From 2010-01-01 | Item 1(a) |
| Goods transported | "where the goods are at the time when the transport of those goods begins" | From 2010-01-01 | Item 1(b) |
| Goods installed or assembled by or for the supplier | "where the goods are installed or assembled": the country where the transport ends, else the country of the place | From 2010-01-01 | Item 2 |
| Goods supplied on board ships, aircraft or trains during passenger transport in the Community | "at the point of departure of the transport of passengers": the country of the place | From 2010-01-01 | Item 3 |
| Intra-Community distance sale of goods dispatched from Malta | "the place where the goods are located at the time when dispatch or transport of the goods to the customer ends", unless the threshold keeps it in Malta (docs/oss.md) | From 2021-07-01 | Item 4(1), 4(3)(a) and 4(5) (L.N. 220 of 2020) |
| Distance sale of excise goods | The Member State where the transport ends: "a distance sale of goods which are not excise goods shall be treated as taking place in the Member State from where the goods are transported" below the threshold | 2010-01-01 to 2021-06-30 | Item 4(2) (L.N. 133 of 2009) |
| Distance sale of second-hand goods, works of art, collectors' items or antiques under the margin scheme | Where the transport begins: no distance sale under item 4(1)(a)(iii) of 2010, and "Sub-item (3) shall not apply to supplies of second-hand goods, works of art, collectors' items or antiques" from 2021-07-01 | From 2010-01-01 | Items 1(b) and 4(1)(a)(iii) (L.N. 133 of 2009); items 1(b) and 4(4) from 2021-07-01 (L.N. 220 of 2020) |

A distance sale excludes "new means of transport" and "goods supplied after assembly or installation, with or without a trial run, by or on behalf of the supplier" (item 4(1)(b)); the app also excludes goods supplied on board and goods supplied through a network.

Treatment of goods transported from Malta:

| Destination and customer | Treatment | Provision | Category (Article 10) |
|---|---|---|---|
| Outside the Community, transported by or for the seller | "The supply of goods dispatched or transported to a destination outside the Community by or on behalf of the seller." Exempt with credit | Fifth Schedule, Part One, item 1(1) | VAT Box 20 Exempt with credit or export |
| Outside the Community, transported by a purchaser not established in Malta | "The supply of goods transported to a destination outside the Community by or on behalf of a purchaser not established within Malta". Exempt with credit | Fifth Schedule, Part One, item 1(2) | VAT Box 20 Exempt with credit or export |
| Another Member State, transported by either party, customer with a VAT number of another Member State, not under the margin scheme | "The intra-community supply of goods to a person who is identified on the relative invoice as a person identified for value added tax purposes by a valid and active value added tax identification number in a Member State other than Malta". Exempt | Fifth Schedule, Part One, item 3(1) | VAT Box 1 EU business customer liable |
| Another Member State, new means of transport to a person without a VAT number | "The intra-community supply of new means of transport to a person who is not identified for the purpose of that supply by a value added tax identification number." Exempt | Fifth Schedule, Part One, item 3(2) | VAT Box 1 EU business customer liable |
| Another Member State, consumer, goods dispatched by or for the seller | Distance sale (table above) | Item 4 | Malta rate, or the Union scheme |
| Another Member State, consumer transporting the goods, customer with a Maltese VAT number, or goods under the margin scheme to a customer with a VAT number | Taxable in Malta | Item 1(b) | Malta rate |
| Malta | Taxable in Malta | Item 1(b) | Malta rate |

An intra-community supply is "a supply of goods that are transported by or on behalf of the supplier or the person to whom the supply is made from a Member State to another Member State" (art. 2); goods not transported out of Malta stay a supply in Malta under item 1(a) or 1(b), whatever VAT number the customer has. Goods transported from another Member State take place where their transport begins (item 1(b)), unless the seller dispatches them to a consumer: to a consumer in Malta the sale takes place in Malta (item 4(3)(a)), to a consumer in a third Member State it is [not covered](#not-covered). Goods transported from outside the Community to a destination outside it take place outside the Community (item 1(b)). A supply taking place outside Malta is in box 2 of the return (return notes, box 2: "goods supplied with installation abroad").

## Services: Third Schedule, Part Two

The field **Malta Place of Supply Rule** of an Item names the item of Part Two deciding the place of a service other than a telecommunications, broadcasting or electronic service; empty is the general rule. "The place of supply of services to a taxable person acting as such shall be the place where that person has established his business" and "The place of supply of services to a non-taxable person shall be the place where the supplier has established his business" (item 2(a) and (b)); a service to a consumer is therefore a supply in Malta unless an item below names another place.

| Rule (value of the field) | Customer | Place of supply | Period | Provision |
|---|---|---|---|---|
| General rule | Taxable person | Where the customer has established his business | From 2010-01-01 | Item 2(1) (L.N. 133 of 2009); item 2(a) from 2021-07-01 (L.N. 220 of 2020) |
| General rule | Non-taxable person | Malta | From 2010-01-01 | Item 2(2); item 2(b) from 2021-07-01 |
| Intermediary acting in the name and on behalf of another person | Non-taxable person | "the place where the underlying transaction is supplied": the country of the place | From 2010-01-01 | Item 3 |
| Connected with immovable property | Any | "the place where the immovable property is located": the country of the place | From 2010-01-01 | Item 4 |
| Passenger transport within one country | Any | "the place where the transport takes place": the country of the place | From 2010-01-01 | Item 5(1) |
| Transport of goods within one country | Non-taxable person | The country of the place | From 2010-01-01 | Item 5(2) |
| Intra-Community transport of goods | Non-taxable person | "the place of departure": the country of the place | From 2010-01-01 | Item 5(3) |
| Admission to an event, or cultural, artistic, sporting, scientific, educational, entertainment or similar activity | Any | "the place where those activities are physically carried out": the country of the place | 2010-01-01 to 2010-12-31 | Item 6(1) (L.N. 133 of 2009) |
| Admission to an event | Taxable person | "the place where those events actually take place"; virtual attendance by the general rule from 2025-01-01 | From 2011-01-01 | Item 6(1) (L.N. 133 of 2009, reg. 3; L.N. 344 of 2024) |
| Admission to an event, or cultural, artistic, sporting, scientific, educational, entertainment or similar activity | Non-taxable person | "the place where those activities actually take place" | From 2011-01-01 | Item 6(2)(a) |
| The same, streamed or virtual | Non-taxable person | "the place where the non-taxable person is established, has his permanent address or usually resides" | From 2025-01-01 | Item 6(2)(a), proviso (L.N. 344 of 2024) |
| Cultural, artistic, sporting, scientific, educational, entertainment or similar activity | Taxable person | General rule | From 2011-01-01 | Item 2 |
| Ancillary transport activity; valuation of or work on movable goods | Non-taxable person | "the place where the services are physically carried out": the country of the place | From 2010-01-01 | Item 6(2)(a) and (b) (L.N. 133 of 2009); item 6(2)(b)(i) and (ii) from 2011-01-01 |
| Restaurant or catering | Any | "the place where the services are physically carried out" | From 2010-01-01 | Item 7 |
| Restaurant or catering on board during passenger transport | Any | "at the point of departure of the passenger transport operation" | From 2010-01-01 | Item 9 |
| Short-term hire of a means of transport | Any | "the place where the means of transport is actually put at the disposal of the customer" | From 2010-01-01 | Item 8(1) |
| Long-term hire of a means of transport | Non-taxable person | "the place where the customer is established, has his permanent address or usually resides" | From 2013-01-01 | Item 8(2) (L.N. 133 of 2009, reg. 4) |
| Long-term hire of a pleasure boat | Non-taxable person | Malta when put at the customer's disposal in Malta: "where this service is actually provided by the supplier from his place of business or a fixed establishment situated in that place"; else where the customer resides | From 2013-01-01 | Item 8(2), second paragraph |
| Services of item 11(a) to (h): rights, advertising, consultancy, refraining, banking and insurance, staff, hire of movable goods, network access | Non-taxable person outside the Community | "the place where that person is established, has his permanent address or usually resides" | From 2010-01-01; item 11(h) in the wording of L.N. 533 of 2010 from 2011-01-01 | Item 11 |

Items 3, 5(2), 5(3), 6(2)(b), 8(2) and 11 apply to a non-taxable person; a taxable person receives these services by the general rule. Until 2012 item 8(2) defined "short-term" only, so a long-term hire took place by item 2.

Treatment of the place:

| Place | Customer | Category (Article 10) | Category (Article 11) |
|---|---|---|---|
| Malta | Any | Malta rate (VAT Box 18/23, 18a/23a, 18b/23b or 19/24), or the exemption of the item (VAT Box 20 or 21) | VAT Art 11 Box 2 Services in Malta; VAT Art 11 Box 2 Sale of capital asset for a line of fixed assets |
| Another Member State, by the general rule | Taxable person | VAT Box 1 EU business customer liable | VAT Art 11 Box 2 Services EU business customer liable |
| Another Member State, by items 4, 5(1), 6(1), 7, 8(1) or 9 | Taxable person | VAT Box 2 Supply outside Malta; VAT Box 1 accepted (I.4) | VAT Art 11 Box 2 Services outside Malta; Services EU business customer liable accepted (I.11) |
| Another Member State | Non-taxable person | VAT Box 2 Services Union scheme with a registration under the Union scheme, else VAT Box 2 Supply outside Malta | VAT Art 11 Box 2 Services Union scheme, else Services outside Malta |
| Outside the Community | Any | VAT Box 2 Supply outside Malta (I.3) | VAT Art 11 Box 2 Services outside Malta |

The Union scheme declares every service to consumers taking place in another Member State from 2021-07-01, and telecommunications, broadcasting and electronic services only from 2015-01-01 to 2021-06-30 (docs/oss.md, "The Union scheme").

## Exemptions in Malta

A supply in Malta is exempt when the Item names an exemption in the fields **Malta VAT Exemption** ("Exempt with credit", Fifth Schedule, Part One; "Exempt without credit", Part Two) and **Malta VAT Exemption Item** (the item of the Schedule, such as item 9 for food). "The supplies to which Part One or Part Two of the Fifth Schedule applies" are exempt (art. 9(1)(a)); the return notes place them in box 20 ("goods and services supplied as exempt with credit as specified in Part One of the Fifth Schedule") and box 21 ("supplies of goods and services which are exempt and for which no credit may be claimed"). The conditions of an exemption, such as a recognition by the Commissioner, are not checked. An export and an intra-Community supply follow from the transport on the Sales Invoice, whatever the Item names.

The setup of the capital allowances writes the facts of four of its fixed-asset Items. "CA IB Industrial Buildings and Structures" and "CA Land" carry "Exempt without credit" with item 1(2): "The transfer of immovable property" is exempt without credit (Fifth Schedule, Part Two, item 1(2)), and immovable property "includes any asset that is immovable property by definition of the law" (Part Five, item 4(1)). "CA 02 Computer Software" and "CA IP Intellectual Property" carry the kind Services: "an assignment of any rights over property or of any intangible property whether or not it is the subject of a document establishing title is a supply of services" (Second Schedule, item 3(2)). An update of the app writes these facts only on an Item whose fields of these facts are empty, so a value entered on the Item stays.

A person registered under Article 11 is exempt under Fifth Schedule, Part Two, item 16(1), "The supply by a person registered under article 11 and entitled to be so registered, of goods and services in accordance with the provisions of Part One of the Sixth Schedule". Its supplies in Malta carry "VAT Art 11 Box 1 Sale of goods" or "VAT Art 11 Box 1 Sale of capital asset" for goods and "VAT Art 11 Box 2 Services in Malta" or "VAT Art 11 Box 2 Sale of capital asset" for services. Both categories of a kind fit; the expected one is the sale of a capital asset of box 1 or box 2 for a line of fixed assets, and "VAT Art 11 Box 1 Sale of goods" or "VAT Art 11 Box 2 Services in Malta" for every other line. Goods taking place outside Malta, not declared in the Union scheme, carry "VAT Art 11 Box 1 Goods outside Malta", counted in the turnover of the limit as the services outside Malta: until 2024 in the turnover of the twelve months, from 2025 outside it, because the Sixth Schedule counts "the total annual turnover from supplies of goods and services, exclusive of VAT, made by a taxable person taking place within Malta" (definition 4; docs/vat-articles-11-12.md). A line of a fixed asset taking place outside Malta carries the category of its place, as any other line, in the treatment, in the check at submission and in the report. The turnover of the limit leaves out every line of a fixed asset, whatever the category of its invoice and wherever it takes place, because "Disposals of the tangible or intangible capital assets of a taxable person shall not be taken into account for the purposes of calculating the turnover referred to in sub-item (1)" (Sixth Schedule, definition 3(2); docs/vat-articles-11-12.md). Fifth Schedule, Part One, item 3(1) excludes "a supply made by a person registered under articles 11 and 11B", so goods transported to a business customer in another Member State are a sale of goods in Malta.

## Facts of a sale and their fields

| Fact | Field | Default |
|---|---|---|
| Kind of supply: services; telecommunications, broadcasting or electronic services; goods | Item and Sales Invoice Item "Malta Supply Kind" (`mc_supply_kind`) | Goods for a stock item and for a fixed asset, Services otherwise. A row of a booked invoice is a fixed asset by its own mark "Is Fixed Asset", written by ERPNext when the invoice was saved. An intangible asset is set to Services on its Item, as the setup does on the Items "CA 02 Computer Software" and "CA IP Intellectual Property" |
| Rule of Part Two for a service | Item and Sales Invoice Item "Malta Place of Supply Rule" (`mc_service_rule`) | General rule |
| Goods with a rule of their own: new means of transport, excise goods, margin scheme, supplied on board, through a network | Item and Sales Invoice Item "Malta Special Goods" (`mc_special_goods`) | None |
| Exemption of a supply in Malta and its item of the Fifth Schedule | Item and Sales Invoice Item "Malta VAT Exemption" (`mc_exemption`) and "Malta VAT Exemption Item" (`mc_exemption_item`) | None; "Exempt without credit" with item 1(2) on the Items "CA IB Industrial Buildings and Structures" and "CA Land" of the setup |
| Goods dispatched or transported by or for the seller | Sales Invoice "Goods Dispatched by the Seller" (`mc_dispatched_from_malta`) | Off |
| Country of the goods at the handover or at the start of their transport; of the property, event, work or transport; where a means of transport is put at the disposal of the customer; of the underlying transaction of an intermediary | Sales Invoice "Country of the Place of Supply" (`mc_place_country`) | Malta |
| Country where the transport of the goods ends | Sales Invoice "Country Where the Transport Ends" (`mc_transport_end`); set without "Goods Dispatched by the Seller", the customer transports the goods | The customer's country for goods dispatched by the seller |
| Country of the customer | Sales Invoice "Customer's Country" (`mc_customer_country`), entered for an invoice without a billing address | The country of the billing address of the invoice; without one that of the customer's primary address, else of the evidence |
| Goods installed or assembled by or for the seller | Sales Invoice "Goods Installed or Assembled by or for the Seller" (`mc_installed`) | Off |
| Event or activity streamed or made virtually available | Sales Invoice "Streamed or Virtual" (`mc_virtual`) | Off |
| Proof of business status of a customer outside the Community | Customer and Sales Invoice "Proof of Business Status Held" (`mc_business_proof`) | Off |
| Chain of supplies with one transport | Sales Invoice "Triangular Trade" (`mc_triangular_trade`) | Off |
| Invoice issued with another treatment than the rules give | Sales Invoice "Tax as Invoiced" (`mc_tax_as_invoiced`) | Off |

A value entered on a Sales Invoice Item applies to that row; an empty field takes the value of the Item. The section **Place of Supply** of the Sales Invoice holds the fields of the invoice. With every field at its default, a service takes place by the general rule and goods not dispatched take place in Malta.

The standard print formats of the Sales Invoice contain no field of the place of supply. A particular required on a tax invoice without VAT or under the margin scheme is part of the text of the invoice, such as its terms: the reference to the provision by which no VAT is charged, also for a supply made outside Malta, the words "Reverse charge" or the mention of the margin scheme (Twelfth Schedule, item 3(m), (n) and (p)).

### Facts at the submission

The submission writes the facts of a Sales Invoice to fields of their own and leaves the fields of the rows as entered:

- the kind of supply and the facts of each row, empty ones included, to read-only fields of the Sales Invoice Item, shown on a submitted invoice (`mc_stored_supply_kind`, `mc_stored_service_rule`, `mc_stored_special_goods`, `mc_stored_exemption`, `mc_stored_exemption_item`);
- the country of the customer to **Customer's Country at the Submission** (`mc_stored_customer_country`). A country entered in "Customer's Country" of an invoice with a billing address is removed;
- the proof of business status, of the invoice or of the Customer, to a hidden field (`mc_stored_business_proof`).

A submitted invoice is read with these values: a later change of the Item, the address, the evidence or the Customer leaves its place unchanged. No draft is read with them, and the saving of a draft empties them. Each invoice has the following facts:

| Invoice | Kind of supply and facts of a row | Country of the customer | Proof of business status |
|---|---|---|---|
| Submitted | Written by the submission | "Customer's Country" when a user corrected it after the submission, else the country written by the submission | Written by the submission, or the present mark of the Customer |
| Submitted before the fields of the submission existed | Entered on the row, else the present value of the Item | "Customer's Country", else the country of a new invoice, written to "Customer's Country at the Submission" by the update to a version with the field | Entered on the invoice, or the present mark of the Customer |
| Amended | Entered on the row of the cancelled invoice and copied by ERPNext, else the present value of the Item | The present country of the billing address; without a billing address the country entered on the cancelled invoice and copied by ERPNext, else that of the customer's primary address, else that of the evidence of the amended invoice | Entered on the cancelled invoice and copied by ERPNext, or the present mark of the Customer |
| Duplicated with Menu > Duplicate, or made by Auto Repeat | Entered on the row of the source and copied by ERPNext, else the present value of the Item | As for a new invoice; the country entered on the source is not copied, because the duplicate can name another customer | The present mark of the Customer; the mark entered on the source is not copied |
| Credit note and debit note | Those of the row it corrects ([Rows of a credit note or debit note](#rows-of-a-credit-note-or-debit-note)) | That of the corrected invoice | That of the corrected invoice |

Version 0.5.8 and earlier copied the kind of supply of the Item to the row at the first save. The app reads such a kind as an entered one, also on a draft, an amendment or a duplicate of the invoice, after a change of the Item as well. With the field of the row emptied, the row takes the value of the Item.

### Rows of a credit note or debit note

A row of a credit note or debit note corrects a row of the invoice named in "Return Against" and has its kind of supply, its facts, its mark of a fixed asset and its place. ERPNext links each row of a credit note made with Create > Return / Credit Note to the row of the invoice. A row without that link corrects:

1. the rows of the same Item, when they have one set of facts;
2. else, among the rows of the same Item, or among every row of an invoice without the Item, those with the kind of supply and the facts entered on the row;
3. else all rows of the same Item, or every row of an invoice without the Item.

When several rows are found, the row has their common facts, and its own value for a fact on which they differ. The row is not identified when they take place in different states:

- In a category of the Union scheme the submission of the credit note is stopped, because the correction of the return needs the Member State ([oss.md](oss.md), "The Union scheme"). The message names the row, the corrected invoice and the states. The credit note is completed by making it with Create > Return / Credit Note from the invoice, or by entering "Malta Supply Kind" and the facts of the corrected row on the item row. An invoice marked **Tax as Invoiced** is not stopped.
- A submitted credit note of the Union scheme with such a row is declared in the report "OSS Return Malta" under the country of the customer of the corrected invoice, and the note names the credit note with the states. The report "Place of Supply Threshold Malta" shows the row without a place.
- In any other category the submission is not stopped, and the row has the place of the first row found, a row of its own kind of supply before the others.

Rows of goods and of services found in one Member State do not stop the submission. The report "OSS Return Malta" enters the credit note in the part of its own kind of supply when such a row is found, else in that of the first row, with a note.

## The method

`malta_compliance.vat.sale.treatment` returns the tax treatment of a sale not yet booked, decided with the booked sales of its year and of the preceding year. It requires read permission on Sales Invoice, read permission on the company under the User Permissions of the user, and read permission on a Customer given by name. `malta_compliance.vat.oss_books.place_of_supply` requires the same on Sales Invoice and on the company, and read permission on the Sales Invoice named in `invoice` or `against`.

Input:

| Argument | Content |
|---|---|
| `company` | The company |
| `posting_date` | Date of the sale |
| `customer` | The name of a Customer, or a dict with `country` (ISO code or name of a Country, both case-insensitive), `business` (1 for a taxable person), `tax_id`, `proof` and `name` |
| `lines` | A list of dicts with `item_code` and `amount` (0 or more), and optionally `kind`, `rate` (the Maltese rate, 18, 12, 7 or 5; else the rate of the Item Tax Template "Malta VAT <rate>%" of the Item or its Item Group, else 18), `service_rule`, `special_goods`, `exemption` and `exemption_item` in place of those of the Item. A line without VAT in Malta names its exemption in `exemption` and `exemption_item` |
| `facts` | A dict with `dispatched`, `place_country`, `transport_end`, `installed`, `virtual` and `triangular`; countries as ISO code or name of a Country, both case-insensitive |
| `amounts_include_vat` | 1 when the amounts include VAT: under Article 10 a line taxable in Malta, or a line without a decided place and without an exemption, is reduced by its Maltese rate; a line declared in the Union scheme is reduced by the standard rate of the Member State of consumption, and by its Maltese rate when no rate of that Member State is recorded; every other line keeps its amount, every line under Article 11 included ([Readings](#readings), "Amounts including VAT") |

The method refuses with a message, and gives no answer, when:

- the company, the customer given by name or an item is not found, or the user may not read the company or the customer;
- a dict of the customer, a line or `facts` holds a name not listed in the table above, such as a misspelt one; the message names it and lists the accepted names;
- a `kind`, `service_rule`, `special_goods` or `exemption` is not among the values of its field;
- the `country` of a customer given as a dict, `place_country` or `transport_end` names no Country of the DocType Country, neither by its code nor by its name; the message names the argument and the value;
- a `rate` is not one of 18, 12, 7 and 5, the rates of a supply taxable in Malta (art. 19; Eighth Schedule); the message names `exemption` and `exemption_item` for a line without VAT in Malta;
- an amount is missing, not a number or negative.

An amount of 0 is accepted and adds nothing to the threshold. `treatment` decides new sales. A credit note or debit note has the treatment of the invoice it corrects (docs/oss.md, "Readings", credit notes and debit notes): `place_of_supply` with `against`, the name of a submitted invoice of any year, answers with the place, the registration, the threshold, the rates and the tax category on the date of that invoice. It refuses an invoice of a category of the Union scheme whose lines of the kind take place in more than one state.

Answer:

| Key | Content |
|---|---|
| `registration` | `article` (Article 10, Article 11 or none on the date), `union_scheme`, `services_option` and `goods_option` on the date, and `note`: for a company without a registration under Article 10 or Article 11 on the date, a text stating it and that the answer follows Article 10; else none |
| `lines` | Per line: `index`, `item_code`, `kind`, the facts of the item, `net`, `place` (`where`: MT, the ISO code of a Member State or "outside the EU"; `source`: the provision; `consumer_abroad`, `reverse_charge`, `exemption` with `exemption_source`, `intra_community`, `business_abroad`), `tax_category` (the expected one), `categories` (all fitting ones), `rate` and `item_tax_template` for a line taxable in Malta under Article 10, `income_account`, and `invoice` (the index in `invoices`) |
| `invoices` | The Sales Invoices to write, one per tax category and, for the Union scheme, one per tax category and Member State of consumption: `tax_category`, `taxes_and_charges` (the Sales Taxes and Charges Template of the company), `taxes` (its rows ready to copy, a Union scheme row at the standard rate of the Member State of consumption), `lines`, and `rates` (standard and reduced rates of that Member State) |
| `threshold` | `year`, `amount`, `preceding`, `total` and `exceeded`, as `place_of_supply` returns the threshold |
| `missing` | Per line with a missing fact: `line` (the index of the line, as `index` in `lines`), `field` (`country`, `transport_end`, `net amount` for a place depending on the VAT included in the amount, `exemption` for a line taxable in Malta under Article 10 with the rate 0 from its Item and no exemption, or `union scheme rate` for a line declared in the Union scheme without a rate of its Member State in Malta OSS VAT Rate on the date), `provision` and `message`, which does not repeat the line, and for `union scheme rate` also `member_state` and `date`; a line with `country`, `transport_end` or `net amount` has no place, a line with `exemption` or `union scheme rate` has its place, no tax category and no invoice |
| `not_covered` | Per line of a case not decided by the app: `line` (the index of the line) and `message` naming the provision, which does not repeat the line |
| `review_warning` | A text when the year lies after `REVIEWED_UP_TO` |

The lines taxable in Malta under Article 10 form one invoice, each line with the Item Tax Template of its rate; the lines declared in the Union scheme form one invoice per category and Member State of consumption, each with the Union scheme row at the standard rate of that Member State; the other lines form one invoice per category, because a Sales Invoice carries one tax category and each of its tax rows one rate. The income account is found in the chart of the company by its number, as the booking scripts choose it: 4100 Services EU Business Customers for a business customer in another Member State, 4200 Services Outside Malta for a supply outside Malta and the Union scheme, 4300 Services Malta for a supply in Malta, exempt ones included; a sale of goods under Article 11 by the customer's country. The answer names no account for a company without the account in its chart.

A line taxable in Malta under Article 10 whose Item or Item Group carries the Item Tax Template "Malta VAT 0%", and which names no exemption, gets no tax category, no Item Tax Template, no income account and no invoice; `missing` lists it with the field `exemption`. The rates of a supply taxable in Malta are 18%, 12%, 7% and 5% (art. 19; Eighth Schedule); a supply in Malta without VAT is exempt and names its exemption of the Fifth Schedule, which gives the category of box 20 or box 21 ([Exemptions in Malta](#exemptions-in-malta)).

## The category check at submission

The submission of a Sales Invoice of a company registered under Article 10 or Article 11 on the posting date is stopped when the invoice has no tax category, when its tax category is not among the categories fitting the place of supply of a line, or when a line declared in the Union scheme takes place in a Member State without a rate in Malta OSS VAT Rate on the date. The message names the item rows, the place with its provision, the expected category as the report lists it and the other fitting categories, and refers to the facts in the section Place of Supply and on the item rows. Under Article 10 the submission of an invoice of a Malta rate category (VAT Box 18/23, 18a/23a, 18b/23b or 19/24) is stopped as well when a row carries the Item Tax Template "Malta VAT 0%" and neither the row nor its Item names an exemption, because the report "VAT Return Malta" does not count such a row ([vat.md](vat.md), "Lines at several rates"); the message names the row and the fields **Malta VAT Exemption** and **Malta VAT Exemption Item**. The saving of a draft is never stopped.

A credit note or debit note is checked against the submitted invoice it corrects: its tax category is the one of that invoice, also when that invoice was marked Tax as Invoiced or belongs to a registration ended since. For an invoice without a tax category the rules decide with the date, the facts and the registration of that invoice. A row at 0% passes when a row it corrects has the same Item Tax Template. In a category of the Union scheme a row not identified among rows in different states stops the submission ([Rows of a credit note or debit note](#rows-of-a-credit-note-or-debit-note)). Without a submitted invoice in "Return Against" the credit note is checked as a sale of its own date.

Left out of the check, each for its reason:

- an invoice marked **Tax as Invoiced**: the mark records an invoice issued with another treatment than the rules give, which the report lists with its expected category (I.12);
- an opening invoice: it carries the balance of a receivable from the books kept before ERPNext, not a supply of its posting date;
- a Sales Invoice consolidated from POS Invoices: ERPNext writes and submits it from the POS Invoices of a closing entry, with no form for a user to choose a tax category;
- an invoice of a company without a Malta VAT Registration under Article 10 or Article 11 on the posting date, for a credit note or debit note the posting date of the invoice it corrects: the categories of the app belong to these registrations, and without one on the date no category is expected;
- a line whose place is not decided, a case listed in [Not covered](#not-covered) or a missing fact: no category is expected for it.

ERPNext copies the tax category of the source document into a credit note made from an invoice and into an invoice made from a Sales Order or a Delivery Note, and fills it in a new invoice from the tax category of the customer or of the billing address. An invoice made without one, such as from a Sales Order without a tax category, from the sale of an Asset or from a Timesheet, is stopped at its submission until a fitting category is chosen. A Subscription submitting its invoices fails for such an invoice, and ERPNext records the failure in the Error Log.

The report "Place of Supply Threshold Malta" lists every line of the year with its place, its category and the expected category; a line whose place is not decided, a category not fitting, a missing category, and an invoice marked Tax as Invoiced with its expected category. A credit note or debit note has the place and the expected category of the invoice it corrects; in a category of the Union scheme the place of a row not identified among rows in different states is not decided. For a line of a company without a registration under Article 10 or Article 11 on its date, the column Check of the report shows "category not checked: no registration under Article 10 or Article 11", and for a line of an invoice consolidated from POS Invoices "category not checked: consolidated from POS Invoices"; the check at submission leaves both kinds of invoice out. The report lists a line only when the user may read its Sales Invoice, by the permission rules of the list of Sales Invoices (roles, User Permissions); the threshold and its totals count every sale of the company, and the note under the report states the number of lines left out and names no invoice not readable by the user.

## Readings

| Point | Reading | Applied in | Grounds |
|---|---|---|---|
| I.1 Commencement of L.N. 220 of 2020 | From 2021-07-01 | `DISTANCE_SALES_FROM` and `SOURCES` of `vat/oss_rules.py`: item 2(a) and (b), item 4, the chain of supplies | Reg. 1(3): "These regulations shall come into force on such date or dates as the Minister for Finance and Financial Services, may by notice in the Gazette, establish."; the notice was not found; MTCA's One Stop Shop page applies the rules from 2021-07-01 (docs/oss.md) |
| I.2 Commencement of Act IX of 2025, art. 73 | An option notified from 2025-04-17 covers its own kind of supply. An option notified before 2025-04-17 covers distance sales of goods and the services of item 10 for its whole period, whichever of the two fields of the Malta VAT Registration records it and whenever it was entered; an option without a notice date counts as notified 30 days before its first day, the latest date of a notice for that first day, because the notice specifies "the date from which it shall apply, not being earlier than thirty (30) days from the date on which it is furnished" (Third Schedule, Part One, item 4(5)(c); Part Two, item 10(4)). Open for a question to MTCA on the option notified before 2025-04-17 | `SEPARATE_OPTIONS_FROM` and `joint_option` of `vat/oss_rules.py`; `Seller` of `vat/place.py` | Part XI of the Act has no commencement provision; art. 2 covers Part I only: "The provisions of this Part shall be deemed to have come into force on the 1st January, 2025."; Constitution art. 72(4): an Act "shall not come into operation until it has been so published"; Gazette No. 21,423 of 2025-04-17. Until then item 10(4) and Part One, item 4(5)(c) as substituted by L.N. 220 of 2020 gave one option for both kinds, binding for at least two calendar years; no text addresses an option notified under that wording |
| I.3 Box of a service to a customer outside the EU | Box 2 | `categories_for` | Return notes, box 2: "These supplies are chargeable either in another EU Member State or in any country outside the EU"; box 20 holds exports and the supplies of Fifth Schedule, Part One, while a service taking place outside Malta is no supply in Malta |
| I.4 Box of a service of items 4, 5(1), 6(1), 7, 8(1) or 9 taking place in another Member State for a taxable person | Box 2 expected, box 1 accepted; the recapitulative statement lists the invoices of box 1 | `categories_for` with `Place.business_abroad` | Return notes, box 1(2): services "deemed to take place where the customer is established"; art. 30(2)(c): services "for which the recipient is liable to pay the tax"; the law of the other Member State decides whether the customer pays its VAT |
| I.5 Box of a supply at 12% | Sub-line 18b of the worksheet, category "VAT Box 18b/23b Malta 12%". Open for a question to MTCA | `vat/categories.py`, report "VAT Return Malta" | VAT Form 003/2011 has boxes 18, 18A and 19 only; Eighth Schedule, items 12 to 15 tax supplies at 12% |
| I.6 Export by a person under Article 11 | "VAT Art 11 Box 1 Sale of goods" | `categories_for` | Fifth Schedule, Part One, item 1 names no exclusion of Article 11 persons, Part Two, item 16(1) exempts every supply of an Article 11 person; the place is Malta in both readings (item 1(b)), and the Sixth Schedule counts exports in the turnover: "the value of transactions which are exempt with credit in terms of items 1, 3, 5, 6, 7, and 8(1) of Part One of the Fifth Schedule" (definition 3(1)(b)) |
| I.7 New means of transport and excise goods in the recapitulative statement | The statement lists the invoices of box 1 with the customer's VAT number and leaves out a line without a valid number | Report "Recapitulative Statement Malta" | Return notes: "Supplies at (b) and (c) above should only be reported in the Recapitulative Statement if they are made to persons who have a valid identification number in another Member State." |
| I.8 Hairdressing and beauty treatment | The rule chosen on the Item; empty is the general rule. Open for a question to MTCA | Field "Malta Place of Supply Rule" | No text names the place of supply of these services; Eighth Schedule, item 15 sets a rate only |
| I.9 Course taught in person to a taxable person | The rule chosen on the Item: "Admission to an event" takes place where the course is held (item 6(1)), "Cultural, artistic, sporting, scientific, educational, entertainment or similar activity" by the general rule. Open for a question to MTCA | `Seller._event` | Regulation (EU) No 282/2011, art. 32(2)(c): "the right of admission to educational and scientific events such as conferences and seminars"; no text of MTCA on courses was read |
| I.10 Live online course to a non-taxable person before 2025-01-01 | Takes place where the activity takes place, the country of the place. Open for a question to MTCA | `Seller._event` | Item 6(2)(a) as substituted by L.N. 133 of 2009, reg. 3: "the place where those activities actually take place"; the proviso on streamed activities applies from 2025-01-01 (L.N. 344 of 2024) |
| I.11 Article 11: service of items 4, 5(1), 6(1), 7, 8(1) or 9 taking place in another Member State for a taxable person | "VAT Art 11 Box 2 Services outside Malta" expected, "Services EU business customer liable" accepted. Open for a question to MTCA | `categories_for` | Art. 11(10)(c): "supplies of services within the territory of another Member State for which VAT is payable solely by the recipient"; the law of the other Member State decides who pays |
| I.12 Maltese VAT on an invoice of a supply taking place abroad | Not decided: the category check stops the invoice; marked Tax as Invoiced, it is submitted and listed by the report with the expected category. Open for a question to MTCA | `vat/sale.py`, `check_submission` | Art. 20(3) makes the issuer "jointly and severally liable for the tax on that supply"; no text states whether that VAT is output tax of the return |
| I.13 Periods of the items of the Fifth and Eighth Schedules | The text of 2026-10-01 for every date. Open until the amending instruments are read | Fields "Malta VAT Exemption Item", Item Tax Templates | The periods of these items were not researched; the margin notes list the amendments only |
| I.14 Membership dates | The United Kingdom until 2020-12-31, Croatia from 2013-07-01. Open until the texts of the accession and of the withdrawal are read | `MEMBER_STATES` of `vat/oss_rules.py` | No text stating the dates was read |
| I.15 Fields for the destination of goods | Fields of the app: "Country of the Place of Supply" and "Country Where the Transport Ends"; no CN code | `setup/vat.py` | The rate of a line follows its Item Tax Template; no standard field of ERPNext was verified for these facts |
| Transport against exemption | The transport decides an export or an intra-Community supply; the exemption of the Item applies to a supply in Malta otherwise | `Seller._goods` | Fifth Schedule, Part One, items 1 and 3 name the transport as their condition |
| VAT number of the customer for an intra-Community supply | The number of a Member State other than Malta, by its prefix, else the customer's country | `Line.vat_country`, `vat_number_state` | Fifth Schedule, Part One, item 3(1): "a valid and active value added tax identification number in a Member State other than Malta"; the validity check of the number is the supplier's, outside these rules |
| Margin scheme goods and the threshold | Not counted towards the threshold | `distance_sale` of `vat/place.py` | Item 4(4) takes these goods out of sub-item (3); item 4(5) counts "the supplies referred to in sub-paragraph (ii)" without naming them |
| Excise goods | Before 2021-07-01 a distance sale takes place where the transport ends; from 2021-07-01 they are distance sales as any goods | `Seller._goods` | Item 4 as substituted by L.N. 133 of 2009 (quote in the goods table); item 4(1)(b) as substituted by L.N. 220 of 2020 excludes new means of transport and installed goods only |
| Amounts including VAT | Under Article 10 a line taxable in Malta, or a line without a decided place and without an exemption, is reduced by its Maltese rate. A line declared in the Union scheme is reduced by the standard rate of its Member State of consumption, on the invoice of that Member State; without a recorded rate it has no invoice and is reduced by its Maltese rate. Every other line keeps its amount, every line under Article 11 included. The net amount of a line equals the net amount computed by ERPNext for that line on a Sales Invoice written from the answer: rounded by the "Rounding Method" of the System Settings, with the rounding difference carried from line to line among the lines of one invoice with the same Item Tax Template or without one, unless "Round tax amount row-wise" is set in the Accounts Settings; two lines of 0.15 at 18% thus get 0.13 and 0.12. A line whose place changes with the VAT included in its amount, close to the threshold, is listed in `missing` with the field `net amount` | `treatment` and `net_cents` of `vat/sale.py` | A person registered under Article 11 charges no VAT: Fifth Schedule, Part Two, item 16(1); a supply outside Malta, an exempt supply and a supply with reverse charge carry no Maltese VAT. The method receives no reduced rate of the other Member State; the booked VAT of a sale in the Union scheme is the VAT invoiced (docs/oss.md, "Readings"). ERPNext computes the net amount in `determine_exclusive_rate` of `erpnext/controllers/taxes_and_totals.py` |
| Supplies under a direction of the Commissioner (tax in danger) | Accepted for every supply in Malta | `DANGER_10` of `vat/place.py` | Fourteenth Schedule, Part Five, item 1: the direction is not a fact of the sale |

## Not covered

A line of these cases has no place: the method lists it in `not_covered`, the category check lets it pass, and the report lists it as not decided.

- Passenger transport and transport of goods for a non-taxable person through several countries: "proportionate to the distances covered" (item 5(1) and (2)).
- A chain of supplies with one transport: item 1(d) from 2020-01-01 (L.N. 250 of 2019), item 1(b), provisos from 2021-07-01 (L.N. 220 of 2020); before 2020 the Schedule has no rule on chains.
- Goods transported from outside the Community into it: item 1(c), the distance sales of imported goods and the import scheme (item 4(2), (3)(b) and (c)).
- Gas, electricity, heat or cooling through a network (item 5).
- Distance sales before 2021-07-01, when each Member State of arrival had its own threshold, except excise goods; and distance sales dispatched from another Member State to a third Member State, which count towards the threshold of item 4(5) for goods dispatched to any other Member State.
- Sales before 2010-01-01.

The rules of the app do not read these facts; the place and the treatment follow from the other facts of the sale:

- A decision of the Commissioner on the effective use and enjoyment of a service (item 12), a supplier or customer established in more than one country (art. 2(3)), and a service received by a fixed establishment of the customer (item 2(a)).
- Intra-Community supplies of excise goods to persons without a VAT number (Fifth Schedule, Part One, item 3(3)), and transfers of own goods (item 3(4), recorded as Malta Recapitulative Entry).
- The conditions of an exemption (recognitions and approvals of the Minister or the Commissioner), the split of an accommodation price into 80% and 20% (Eighth Schedule, item 1, proviso), the classification of a service under item 11(c) or as private use of a business customer (Regulation (EU) No 282/2011, art. 19), and the validity of a VAT number on the date of the supply: the fields record the choice made, which the app does not check.
