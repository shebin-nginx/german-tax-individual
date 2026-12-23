"""Every kind of amount the app understands: code -> (label, group, ELSTER form, law, hint for the reader)."""
C = {
 # income: annual wage statement (Lohnsteuerbescheinigung)
 "wage_gross": ("Gross wage", "Job", "Anlage N", "§ 19", "Lohnsteuerbescheinigung field 3 only"),
 "wage_tax": ("Wage tax withheld", "Job", "Anlage N", "§ 36", "Lohnsteuerbescheinigung field 4"),
 "wage_soli": ("Solidarity surcharge withheld", "Job", "Anlage N", "SolzG", "Lohnsteuerbescheinigung field 5"),
 "wage_church": ("Church tax withheld", "Job", "Anlage N", "§ 10(1) no. 4", "Lohnsteuerbescheinigung fields 6 and 7"),
 "wage_commute_free": ("Employer commuting subsidy", "Job", "Anlage N", "§ 9(1) no. 4", "Lohnsteuerbescheinigung fields 17 and 18"),
 "pension_er": ("Pension insurance, employer share", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 2", "Lohnsteuerbescheinigung field 22"),
 "pension_ee": ("Pension insurance, employee share", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 2", "Lohnsteuerbescheinigung field 23"),
 "health_ee": ("Statutory health insurance", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3", "Lohnsteuerbescheinigung field 25, as printed; or what a voluntary member, student or pensioner paid to a statutory insurer"),
 "health_er": ("Employer subsidy to statutory health insurance", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3", "Lohnsteuerbescheinigung field 24 a (Steuerfreie Arbeitgeberzuschüsse zur Krankenversicherung). It comes off again, so never leave it out"),
 "care_er": ("Employer subsidy to private health or care insurance", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3", "Lohnsteuerbescheinigung fields 24 b and 24 c, one item each"),
 "care_ee": ("Statutory care insurance", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3", "Lohnsteuerbescheinigung field 26; or what a voluntary member, student or pensioner paid to a statutory insurer"),
 "unemp_ee": ("Unemployment insurance", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3a", "Lohnsteuerbescheinigung field 27"),
 "wage_pension": ("Employer or civil-service pension contained in the gross wage", "Pension", "Anlage N", "§ 19(2)", "Lohnsteuerbescheinigung field 8, Versorgungsbezüge"),
 "severance": ("Severance or multi-year pay, on top of the gross wage", "Job", "Anlage N", "§ 34", "Abfindung, Lohnsteuerbescheinigung field 10"),
 "severance_in": ("Severance contained in the gross wage", "Job", "Anlage N", "§ 34", "Lohnsteuerbescheinigung field 19: not taxed at the reduced rate by the employer, already contained in field 3"),
 "trainer_income": ("Pay as a trainer, instructor or carer (Übungsleiter)", "Volunteering", "Anlage N / S", "§ 3 no. 26", "Übungsleiterpauschale, part-time work for a public or charitable body"),
 "volunteer_income": ("Pay for other voluntary work (Ehrenamt)", "Volunteering", "Anlage N / S", "§ 3 no. 26a", "Ehrenamtspauschale"),
 "loss_forward": ("Loss carried forward from earlier years", "Other income", "Anlage Sonstiges", "§ 10d", "notice of the tax office: Feststellung des verbleibenden Verlustvortrags"),
 "benefit": ("Parental, unemployment, sick or short-time pay", "Other income", "Hauptvordruck / Anlage N", "§ 32b", "Elterngeld, Arbeitslosengeld, Krankengeld, Mutterschaftsgeld, Kurzarbeitergeld (field 15)"),
 "self_profit": ("Self-employed or business profit", "Other income", "Anlage S / G + EÜR", "§§ 15, 18", "annual profit after costs"),
 "other_income": ("Occasional other income", "Other income", "Anlage SO", "§ 22 no. 3", "e.g. one-off commission, staking rewards"),
 "pension_income": ("Pension received", "Other income", "Anlage R", "§ 22 no. 1", "Rentenbezugsmitteilung"),
 # investments
 "cap_income": ("Interest, dividends, fund and derivative gains", "Investments", "Anlage KAP", "§ 20", "NOT share sale gains, NOT the total line of a German Steuerbescheinigung (use cap_total for that)"),
 "cap_total": ("Total investment income on a German tax certificate", "Investments", "Anlage KAP", "§ 20", "Hoehe der Kapitalertraege, as printed. Report the share gains contained in it as cap_stock_gain as well"),
 "cap_saver_used": ("Saver's allowance already used at the bank", "Investments", "Anlage KAP", "§ 20(9)", "in Anspruch genommener Sparer-Pauschbetrag"),
 "cap_loss": ("Losses other than from shares", "Investments", "Anlage KAP", "§ 20(6)", "positive number"),
 "cap_stock_gain": ("Gains from selling shares", "Investments", "Anlage KAP", "§ 20(2)", "individual company shares only"),
 "cap_stock_loss": ("Losses from selling shares", "Investments", "Anlage KAP", "§ 20(6)", "positive number"),
 "cap_equity_fund": ("Equity fund / ETF income at a foreign broker", "Investments", "Anlage KAP-INV", "§ 20 InvStG", "before the 30% exemption; only without a German tax certificate"),
 "cap_tax": ("Capital gains tax withheld in Germany", "Investments", "Anlage KAP", "§ 43", "Kapitalertragsteuer"),
 "cap_soli": ("Solidarity surcharge on it", "Investments", "Anlage KAP", "SolzG", ""),
 "cap_church": ("Church tax on it", "Investments", "Anlage KAP", "§ 32d", ""),
 "cap_foreign_tax": ("Foreign withholding tax, creditable", "Investments", "Anlage KAP", "§ 32d(5)", "anrechenbare auslaendische Steuer, not yet credited"),
 "private_sale_gain": ("Gains on crypto, gold etc. held up to 1 year", "Investments", "Anlage SO", "§ 23", "only if held one year or less"),
 "private_sale_loss": ("Losses on crypto, gold etc. held up to 1 year", "Investments", "Anlage SO", "§ 23", "positive number"),
 # work costs
 "work_equipment": ("Work equipment", "Work costs", "Anlage N", "§ 9(1) no. 6", "laptop, desk, tools, books, work clothes"),
 "work_phone": ("Phone and internet, work share", "Work costs", "Anlage N", "§ 9(1)", ""),
 "work_training": ("Training, second degree, language or exam fees", "Work costs", "Anlage N", "§ 9(6)", "own training after a first qualification"),
 "work_travel": ("Business trips: flights, trains, hotels", "Work costs", "Anlage N", "§ 9(1) no. 4a, 5a", "only if the trip was for work"),
 "work_moving": ("Move for work", "Work costs", "Anlage N", "§ 9(1)", ""),
 "work_apply": ("Job applications", "Work costs", "Anlage N", "§ 9(1)", ""),
 "work_other": ("Other work costs", "Work costs", "Anlage N", "§ 9(1)", "account fee, work legal insurance, tax software share"),
 "union": ("Union or professional body fees", "Work costs", "Anlage N", "§ 9(1) no. 3", ""),
 "double_rent": ("Second home at the workplace: rent and running costs", "Work costs", "Anlage N-Doppelte Haushaltsführung", "§ 9(1) no. 5", ""),
 "double_travel": ("Flights or trains home from the second home", "Work costs", "Anlage N-Doppelte Haushaltsführung", "§ 9(1) no. 5", "one trip a week"),
 "work_refund": ("Work costs refunded by the employer", "Work costs", "Anlage N", "§ 3c", "positive number"),
 # special expenses
 "ruerup": ("Basic pension (Rürup)", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 2b", ""),
 "riester": ("Riester pension", "Insurance", "Anlage AV", "§ 10a", ""),
 "health_private": ("Private health/care insurance, basic cover", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3", "only the basic-cover share certified by the insurer"),
 "health_refund": ("Health insurance refund", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(4b)", "positive number"),
 "insurance_other": ("Liability, accident, disability, term life", "Insurance", "Anlage Vorsorgeaufwand", "§ 10(1) no. 3a", "NOT household contents, legal or car hull"),
 "church_paid": ("Church tax paid directly", "Special expenses", "Anlage Sonderausgaben", "§ 10(1) no. 4", "via tax bill, not wage slip"),
 "church_refund": ("Church tax refunded", "Special expenses", "Anlage Sonderausgaben", "§ 10(4b)", "positive number"),
 "donation": ("Donations", "Special expenses", "Anlage Sonderausgaben", "§ 10b", "registered charities"),
 "donation_party": ("Donations and fees to political parties", "Special expenses", "Anlage Sonderausgaben", "§ 34g, § 10b(2)", "registered political parties only"),
 "education_first": ("Own first degree or training", "Special expenses", "Anlage Sonderausgaben", "§ 10(1) no. 7", ""),
 # children
 "childcare": ("Childcare", "Children", "Anlage Kind", "§ 10(1) no. 5", "Kita, childminder, after-school; not food, lessons or sport"),
 "school_fee": ("Private school fees", "Children", "Anlage Kind", "§ 10(1) no. 9", "school, not university; without board and lodging"),
 "study_cost": ("University or study costs of a child", "Children", "none (information)", "§ 33a(2)", "tuition, semester fee, room: not deductible by parents"),
 "child_health": ("Child's own health/care insurance paid by parents", "Children", "Anlage Kind", "§ 10(1) no. 3", ""),
 # household
 "craftsman": ("Tradespeople, labour share", "Home", "Anlage Haushaltsnahe Aufwendungen", "§ 35a(3)", "labour, travel, machine cost only, paid by transfer; also from the landlord's service charge statement"),
 "household": ("Household services", "Home", "Anlage Haushaltsnahe Aufwendungen", "§ 35a(2)", "cleaning, gardening, caretaker, care, removal company"),
 "minijob_home": ("Registered household mini-job", "Home", "Anlage Haushaltsnahe Aufwendungen", "§ 35a(1)", ""),
 "energy": ("Energy renovation of your own home", "Home", "Anlage Energetische Maßnahmen", "§ 35c", "total cost, home older than 10 years, contractor certificate"),
 # rental
 "rent_income": ("Rent and service charges received", "Rental", "Anlage V", "§ 21", ""),
 "rent_interest": ("Loan interest, rental property", "Rental", "Anlage V", "§ 9(1) no. 1", "interest, not repayment"),
 "rent_repair": ("Repairs, rental property", "Rental", "Anlage V", "§ 9", ""),
 "rent_cost": ("Other costs, rental property", "Rental", "Anlage V", "§ 9(1) no. 2", "property tax, insurance, management, service charges"),
 # extraordinary
 "medical": ("Medical costs you paid yourself", "Extraordinary costs", "Anlage Außergewöhnliche Belastungen", "§ 33", "prescriptions, dentist, glasses, hospital"),
 "medical_refund": ("Medical costs refunded", "Extraordinary costs", "Anlage Außergewöhnliche Belastungen", "§ 33", "positive number"),
 "funeral": ("Funeral costs above the estate", "Extraordinary costs", "Anlage Außergewöhnliche Belastungen", "§ 33", ""),
 "support": ("Support sent to relatives", "Extraordinary costs", "Anlage Unterhalt", "§ 33a(1)", "bank transfer to a relative you must support by law"),
 # payments and no-effect
 "prepaid": ("Income tax prepayments", "Payments", "none (tax office knows)", "§ 36", "Einkommensteuer-Vorauszahlung"),
 "transfer_unclear": ("Money transfer, purpose unknown", "Ask", "", "", "transfer to a person or abroad without a clear purpose"),
 "flight_unclear": ("Flight or trip, purpose unknown", "Ask", "", "", "ticket without a clear work purpose"),
 "office_income": ("Tax assessment: taxable income", "From the tax office", "", "", "Einkommensteuerbescheid: 'zu versteuerndes Einkommen'"),
 "office_tax": ("Tax assessment: income tax", "From the tax office", "", "", "Einkommensteuerbescheid: 'festzusetzende Einkommensteuer' or 'Festgesetzt werden', before the wage tax is taken off"),
 "office_soli": ("Tax assessment: solidarity surcharge", "From the tax office", "", "", "Einkommensteuerbescheid: Solidaritätszuschlag as set, before what was withheld is taken off. Leave out if 0"),
 "office_church": ("Tax assessment: church tax", "From the tax office", "", "", "Einkommensteuerbescheid: Kirchensteuer as set, before what was withheld is taken off"),
 "private": ("Private, no tax effect", "No effect", "", "§ 12", "groceries, holidays, own rent"),
}
# figures of a tax assessment: never part of the calculation, only compared with it
OFFICE = {"office_income": "zve", "office_tax": "tax", "office_soli": "soli", "office_church": "churchtax"}
NO_EFFECT = {"private", "study_cost", "transfer_unclear", "flight_unclear", *OFFICE}


def cats(rules):
    """All categories of a year, with the ones that belong to rules found later."""
    return C | {"x_" + x["id"]: (x["label"], "New rules", x.get("form") or "see the law", x.get("law", ""), x.get("hint", "")) for x in rules.extra}
