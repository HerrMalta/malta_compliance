# Place of supply to consumers in other Member States and the One Stop Shop

Legal basis of two independent rules and of the Union scheme as the app applies them to a supplier established only in Malta:

1. **Rule 1, the kind of supply**: telecommunications, broadcasting and electronic services, among them software supplied over the internet, take place where the consumer is.
2. **Rule 2, the place-of-supply threshold**: below EUR 10,000 a year these services and distance sales of goods to consumers in other Member States stay in Malta, unless the supplier opts for the customer's Member State.
3. **The Union scheme** of the One Stop Shop declares the VAT of the other Member States in one quarterly return in Malta.

Each statement cites the provision or the official guidance it rests on. Points that no source states are listed in [Readings](#readings) with the reading applied and its grounds. The VAT return of an Article 10 registration is described in [vat.md](vat.md), the registrations under Articles 11 and 12 in [vat-articles-11-12.md](vat-articles-11-12.md).

## Sources

| Source | Version read | Location |
|---|---|---|
| Value Added Tax Act, Cap. 406 (VAT Act) | Consolidated version of 2026-10-01: Third Schedule, Part One item 4 and Part Two items 2, 10 and 11; Twelfth Schedule item 2; Thirteenth Schedule items 2A and 2B; Fourteenth Schedule, Part Seven, Section 3 | [legislation.mt/eli/cap/406/eng](https://legislation.mt/eli/cap/406/eng) |
| L.N. 133 of 2009, Value Added Tax (Third Schedule) (Amendment) Regulations | Regulations 2, 5 and 6 (Third Schedule from 2010-01-01, item 10 from 2015-01-01) | [legislation.mt/eli/ln/2009/133/eng](https://legislation.mt/eli/ln/2009/133/eng) |
| L.N. 297 of 2018, Value Added Tax Act (Amendment of Third Schedule) Regulations | In force from 2019-01-01 | [legislation.mt/eli/ln/2018/297/eng](https://legislation.mt/eli/ln/2018/297/eng) |
| L.N. 220 and L.N. 226 of 2020, amendments of the Third and Fourteenth Schedules | In force on a date set by notice; applied from 2021-07-01 (MTCA, One Stop Shop page) | [legislation.mt/eli/ln/2020/220/eng](https://legislation.mt/eli/ln/2020/220/eng), [legislation.mt/eli/ln/2020/226/eng](https://legislation.mt/eli/ln/2020/226/eng) |
| Council Directive 2006/112/EC | Consolidated version of 2015-01-01, art. 369f and 369i | [eur-lex.europa.eu, CELEX 02006L0112-20150101](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02006L0112-20150101) |
| Council Implementing Regulation (EU) No 282/2011 | Consolidated version of 2025-04-14: art. 7, 18, 24b, 24d, 24f, 57c to 57h, 59 to 63c | [eur-lex.europa.eu, CELEX 02011R0282-20250414](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02011R0282-20250414) |
| MTCA, "Guidelines on the VAT treatment of Electronically Supplied Services" (cited below as "ESS guidelines") | Issued 2015-02-04, updated 2026-04-07, applying from 2026-10-01; guidance under art. 75(2) | [mtca.gov.mt, VAT guidelines](https://mtca.gov.mt/business-tax/vat/vat/guidelines) |
| MTCA, "One Stop Shop (OSS)" | Last updated 2026-08-12 | [mtca.gov.mt](https://mtca.gov.mt/1/top-level-menu-bar/eservices/one-stop-shop-oss) |
| European Commission, "Explanatory Notes on VAT e-commerce rules" (cited below as "explanatory notes") | Published July 2026, with the changes of Directive (EU) 2025/516 from 2027-01-01; not legally binding | [vat-one-stop-shop.ec.europa.eu, Guides](https://vat-one-stop-shop.ec.europa.eu/guides_en) |
| European Commission, "Guide to the VAT One Stop Shop" (cited below as "OSS guide") | Revised July 2026, with the changes from 2027-01-01; not legally binding | [vat-one-stop-shop.ec.europa.eu, Guides](https://vat-one-stop-shop.ec.europa.eu/guides_en) |
| European Commission, Taxes in Europe Database (TEDB), VAT rates service | Monthly states from 2016-07-01 to 2027-01-01, read on 2026-11-29; shipped as `malta_compliance/vat/oss_rates.json` | [ec.europa.eu/taxation_customs/tedb](https://ec.europa.eu/taxation_customs/tedb/) |

The law check (`tools/law_check.py`) follows the VAT Act. The EU texts and the Commission's guidance are reviewed by hand with the year in `REVIEWED_UP_TO` of `malta_compliance/vat/oss_rules.py`.

## Rule 1: telecommunications, broadcasting and electronic services

- **Definition**: electronically supplied services are "services which are delivered over the Internet or an electronic network and the nature of which renders their supply essentially automated and involving minimal human intervention, and impossible to ensure in the absence of information technology" (Regulation (EU) No 282/2011, art. 7). The VAT Act names among them "supply of software and updating thereof" (Third Schedule, Part Two, item 10(1)(c)). The ESS guidelines list "the supply of digitised products generally, including software and changes to or upgrades of software" and "Accessing or downloading software (including procurement/accountancy programmes and anti-virus software) plus updates". They exclude, among others, a live online course, professional services delivered by e-mail, and goods or traditional services ordered online.
- **Place of supply to a consumer**: "the place where that person is established, has his permanent address or usually resides" (item 10(1)). This applies to consumers in Malta, in other Member States and outside the EU.

| Period | Consumer in another Member State | Consumer outside the EU | Source |
|---|---|---|---|
| 2010-01-01 to 2014-12-31 | Malta, where the supplier is established | Outside the EU | Third Schedule, Part Two, items 2(b) and 11(k) (L.N. 133 of 2009) |
| 2015-01-01 to 2018-12-31 | The customer's Member State | Outside the EU | Item 10 (L.N. 133 of 2009, reg. 5) |
| From 2019-01-01 | The customer's Member State, unless rule 2 keeps it in Malta | Outside the EU | Item 10(1) to (4) (L.N. 297 of 2018) |

- **Place of supply to a business**: where the customer has established his business (item 2(a)): a customer in another Member State pays the VAT (box 1 of the VAT return), a customer outside the EU makes it a supply outside Malta (box 2).
- **The customer's status**: the supplier of these services "may regard a customer established within the Community as a non-taxable person as long as that customer has not communicated their individual VAT identification number" (Regulation (EU) No 282/2011, art. 18(2)).
- **Evidence of the customer's location**: where no fixed land line, SIM card or decoder decides, the customer is presumed to be at the place the supplier identifies "on the basis of two items of non-contradictory evidence" (art. 24b(d)): the billing address, the IP address or geolocation, bank details, the mobile country code of the SIM card, the fixed land line, or other commercially relevant information (art. 24f). From 2019, while these supplies of a supplier established in one Member State stay within EUR 100,000 in the current and the preceding year, one item "provided by a person involved in the supply of the services other than the supplier or the customer" suffices; once exceeded, the lower rule ends "as of that time" (art. 24b, second and third paragraphs). The supplier may rebut a presumption with three items of non-contradictory evidence (art. 24d(1)).

In the books: the field **Malta Supply Kind** of an Item names the kind (Services, Telecommunications, broadcasting or electronic services, Goods; empty means Goods for a stock item, Services otherwise) and is copied to each Sales Invoice Item. The table **Evidence of the Customer's Location** of a Sales Invoice (DocType Malta Location Evidence) holds the items of evidence with the country each names and who provided it.

## Rule 2: the place-of-supply threshold

- **Conditions** (item 10(2)): the supplier is established only in one Member State, the services are supplied to consumers in other Member States, and "the total value, exclusive of VAT, of the supplies referred to in paragraph (b), together with the total value of the supplies referred to sub-paragraph (ii) of paragraph (a) of sub-item (5) of item 4 of Part One [distance sales of goods] ... does not in the current calendar year exceed ten-thousand euro (10,000) nor did it do so in the course of the preceding calendar year". The place of supply is then Malta.
- **Exceeding**: "Where, during a calendar year, the threshold ... is exceeded, sub-item (1) shall apply as of that time" (item 10(3)). Exceeded in one year, the threshold is also exceeded for the whole of the following year, by its preceding-year condition.
- **Option**: the supplier may opt for the customer's Member State; the option "shall in any event cover two (2) calendar years" and is made "by means of a notice in writing to the Commissioner ... specifying the date from which it shall apply, not being earlier than thirty (30) days from the date on which it is furnished" (item 10(4)).
- **Counted supplies**: only telecommunications, broadcasting and electronic services and intra-Community distance sales of goods; "supplies of other types of services" do not count (explanatory notes, section 3.2.7).
- **From 2027**: only distance sales of goods dispatched from the Member State of establishment count, and a supplier registering for the Union scheme "is deemed to have exercised the option for the normal place of supply rules" (explanatory notes, section 3.2.7a, on art. 59c(3) as amended by Directive (EU) 2025/516). The consolidated VAT Act of 2026-10-01 holds no such text yet; the app applies it from 2027-01-01.

| Period | Counted | Registration counts as option | Source |
|---|---|---|---|
| 2019-01-01 to 2021-06-30 | Electronic services | No | Item 10(2) to (4) (L.N. 297 of 2018) |
| 2021-07-01 to 2026-12-31 | Electronic services and distance sales of goods | No | Item 10(2) to (4); Part One item 4(5) (L.N. 220 of 2020) |
| From 2027-01-01 | Electronic services and distance sales of goods from Malta | Yes | Directive 2006/112/EC art. 59c(3) as amended by Directive (EU) 2025/516 |

In the books: the option is entered in the section **Place of Supply Option** of the Malta VAT Registration (date of the notice, first and last day; the record checks the 30 days and the two calendar years).

## Distance sales of goods

- Goods dispatched or transported by or for the supplier from Malta to a consumer in another Member State are supplied "where the goods are located at the time when dispatch or transport of the goods to the customer ends" (Third Schedule, Part One, item 4(3)(a)), unless the threshold of item 4(5), shared with the services of rule 1, keeps them in Malta.
- In the books: the field **Goods Dispatched from Malta to the Customer** of the Sales Invoice marks such a sale.

## The Union scheme

| Period | Name | Declared | Return due | Corrections | Source |
|---|---|---|---|---|---|
| 2015-01-01 to 2021-06-30 | Mini One Stop Shop | Telecommunications, broadcasting and electronic services | Within 20 days after the quarter | By amending the original return | Directive 2006/112/EC art. 369f as in force from 2015; Regulation (EU) No 282/2011 art. 61(1) |
| From 2021-07-01 | One Stop Shop | Every service to consumers taking place in another Member State, and distance sales of goods | By the end of the month after the quarter | In a later return, within three years | Fourteenth Schedule, Part Seven, Section 3, items 6 and 7; Regulation (EU) No 282/2011 art. 61 |

- **Who**: a taxable person established in Malta for supplies taking place in other Member States; the scheme "shall not apply to services supplied in a Member State where the taxable person has established his business" (Regulation (EU) No 282/2011, art. 57c). The taxable person is identified "using the individual VAT identification number already allocated to the taxable person in respect of his obligations under the internal system" (Fourteenth Schedule, Part Seven, Section 3, item 4; art. 57e).
- **Start**: the scheme applies from the first day of the quarter after the notice, or from the first supply when the Commissioner is informed by the tenth day of the following month (art. 57d(1)).
- **Return**: one per calendar quarter, also without supplies, showing "for each Member State of consumption in which VAT is due, the total value exclusive of VAT, the applicable rates of VAT, the total amount per rate of the corresponding VAT and the total VAT due" (item 7(1)). The return holds the supplies of the quarter per Member State and rate (its part 2, which "cannot be negative"), the corrections per earlier quarter and Member State (part 3), the balance per Member State (part 4) and the total for all Member States, in which "negative amounts ... cannot be taken into account" (part 5); a Member State with a negative balance reimburses it directly (OSS guide, Annex 3 and questions 11 and 13 of the part on returns).
- **Amounts**: in euro; amounts in other currencies at the rate of the European Central Bank on the last day of the quarter (item 8). They "shall not be rounded up or down" (Regulation (EU) No 282/2011, art. 60).
- **Credit notes**: "The credit note should be dealt with by making a correction to the One Stop Shop VAT return for the period in which the supply was declared" (OSS guide). A correction after three years of the date on which the corrected return was due is settled with the Member State of consumption directly.
- **Payment**: by the due date of the return, to the account designated by the Commissioner, referring to the return (item 9).
- **Deduction**: no VAT of the Member State of consumption is deducted through the scheme; input VAT stays in the VAT return (item 10).
- **Records**: kept for ten years from the end of the year of the transaction (item 11), with the Member State of consumption, the type of supply, the date, the taxable amount, the rate, the VAT, the payments and the information used to determine the customer's location (Regulation (EU) No 282/2011, art. 63c).
- **Receipts and invoices**: no fiscal receipt is required for supplies under the One Stop Shop (Thirteenth Schedule, item 2A) or for supplies taking place outside Malta (item 2B); an invoice follows the rules of Malta as the Member State of identification (Twelfth Schedule, item 2(2)(b)(ii)), and a distance sale under the scheme needs no tax invoice (item 2(1)(c)).

In the books: a row **Union scheme** of the Malta VAT Registration holds the registration beside a registration under Article 10 or Article 12. The tax categories "VAT Box 2 Services Union scheme" and "VAT Box 2 Goods distance sales Union scheme" (Article 11: "VAT Art 11 Box 2 Services Union scheme" and "VAT Art 11 Box 1 Goods distance sales Union scheme") book the VAT of the Member State of consumption on 2230 Output VAT OSS, at its rate set on each invoice. The VAT return and its settlement do not read 2230; payments and refunds of the scheme are booked on it from the bank statement. The DocType **Malta OSS VAT Rate** holds the standard and reduced rates of each Member State by period, filled from TEDB; the report "OSS Return Malta" names the rate type of each rate by it.

## Readings

| Point | Reading | Grounds |
|---|---|---|
| The sale by which the threshold is exceeded | Taxed in the customer's Member State, with every later sale of the year | Item 10(3): the rule of the customer's Member State applies "as of that time" at which the threshold "is exceeded", which is that sale; "as soon as the annual threshold of EUR 10 000 is exceeded, the general rule applies" (explanatory notes, section 3.2.7) |
| Credit notes | Reduce the value counted towards the threshold on their date; a credit note takes the place of supply of the invoice it corrects, and a line of it without its own kind of supply takes the kind of that invoice | Item 10(2)(c) counts "the total value, exclusive of VAT" of the supplies, which a credit note reduces; Regulation (EU) No 282/2011 art. 63c(1)(e) records "any subsequent ... reduction of the taxable amount" of the supply |
| Distance sales of goods in 2021 | From 2021-07-01, those of the whole of 2021 and of 2020 count | Item 4(5)(a)(iii) and item 10(2)(c) measure the current and the preceding calendar year without limiting them to supplies after the start of the rule |
| Box of the VAT return | Supplies declared in the Union scheme are in box 2 with their net value | Box 2 holds "Supplies of Goods and Services where place of supply is outside Malta - EU and non EU"; no source names the box of these supplies, and the OSS returns "do not replace the VAT return" (OSS guide, introduction) |
| Union scheme beside Article 11 | Only with a registration under Article 12, whose number serves as the VAT identification number | The scheme uses the VAT identification number of the internal system (item 4; Regulation (EU) No 282/2011 art. 57e); a number under Article 11 "shall not be treated for any purposes of this Act as a value added tax identification number", while a number under Articles 10 or 12 has the prefix "MT" (art. 13(3)); no source addresses an Article 11 person in the scheme |
| Article 11 declaration | A sale of the Union scheme counts at its net value, outside the turnover in Malta | The VAT of another Member State is not part of the consideration of an exempt small enterprise; the sale takes place outside Malta (Sixth Schedule, definition 4) |
| Evidence checked | For electronic services to consumers whose place of supply is outside Malta | The presumption of art. 24b decides in which state the service is taxed; a sale taxed in Malta under the threshold, or to a consumer in Malta, bears Maltese VAT whichever Member State the evidence names |
| The customer's country | The country of the invoice address, else of the customer's primary address, else of the evidence on the invoice (its billing address, or the one country all items name) | A sale recorded without an address names the customer's country only in its evidence |
| Evidence limit of EUR 100,000 | Counts the electronic services to consumers in every country | Art. 24b, second paragraph, counts "the total value of such supplies", the supplies under point (d) of the first paragraph, without limiting them to other Member States |
| Customer with a VAT number | A business customer when the invoice or the customer names a VAT number | Regulation (EU) No 282/2011 art. 18(1)(a) and (2); the validity check of the number is the supplier's, outside these rules |
| Rate type | The rate of the Member State of consumption whose application to the taxable amount gives the VAT within the rounding of the invoice lines (at most 1% of the VAT, at least two cents) | The return asks for the rate and its type (OSS guide, Annex 3, boxes 5.1 and 6.1); the booked VAT is the VAT invoiced |

## Not covered

- A supplier established in more than one Member State or with fixed establishments abroad, goods dispatched from other Member States (parts 2(c) and 2(d) of the return), electronic interfaces as deemed suppliers, the non-Union scheme and the import scheme.
- The place of supply before 2010, and distance sales of goods before 2021-07-01, when each Member State of arrival had its own threshold.
- The presumptions of a fixed land line, a SIM card or a decoder (art. 24a, 24b(a) to (c)) and their rebuttal; the app checks the evidence of art. 24b(d) and 24f.
- Services to consumers other than those of rule 1 whose place of supply is in another Member State: the app books them with the Union scheme category but does not decide their place.
- A registration in another Member State instead of the Union scheme: its VAT is declared there, outside the app; the sale is a supply outside Malta in box 2.
- The special scheme for small enterprises in other Member States (art. 11A and 11B of the VAT Act).
- The conversion of amounts in other currencies at the rate of the last day of the quarter: the report counts the amounts in euro as booked and lists such invoices.
- VAT rates before 2016-07-01, the first month for which TEDB holds every Member State, and rates missing in TEDB (Spain, July to December 2023: zero rates only): such periods are entered in Malta OSS VAT Rate by hand. The shipped periods leave out the records of imports and of territories with their own rates, and zero rates.
- Territories outside the VAT area of a Member State, such as the Canary Islands, and Northern Ireland for goods.
