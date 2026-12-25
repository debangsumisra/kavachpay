# Cyber Threats to the Indian Banking System — Research Brief (Dec 2026)

> Goal: understand what is *actually* hitting Indian banks right now, so we can design a security system that solves real problems.
> Note: many 2026 figures come from news reports and parliamentary replies; police probes are ongoing. Verify against RBI / CERT-In primary sources before quoting in a final submission.

---

## 1. Big picture — the numbers

| Metric | Figure | Source |
|---|---|---|
| UPI fraud, FY 2025-26 | **17.25 lakh cases, ₹1,300 crore** (+36.5% cases, +32.6% value YoY) | Lok Sabha reply / RBI |
| UPI fraud, Apr–Nov 2026 (8 months) | **19.45 lakh cases, ₹1,701 crore** — already beats the full previous year | RBI data via Finance Ministry |
| All digital payment fraud, Sept 2026 (one month) | 3.58 lakh cases, ₹493 crore (+18% YoY) | RBI Payment System Indicators (CPFIR) |
| Mule accounts flagged by I4C Suspect Registry | ~24.7 lakh (Dec 2025) → ~32 lakh (Jun 2026) | I4C / parliamentary replies |
| Banks disclosing cyber incidents in Dec 2026 alone | at least 6 | News reports |

**Takeaway:** Card/net-banking fraud is falling (strong OTP + RBI rules), but **UPI / authorised-push-payment fraud and mule-account laundering are exploding**. At the same time, **direct attacks on bank infrastructure** (portals, APIs, vendors) are back in the news.

---

## 2. Major incidents (recent)

### 2.1 Bank of Maharashtra — ₹92.5 crore "MahaPay" heist (14–17 Dec 2026)
- Attackers got into **MahaPay**, the bank's corporate payment portal (server-side compromise suspected).
- They **tampered with the maker-checker approval workflow and the OTP facility**, so transfers went through without real approval.
- ~**1,113 transactions** pushed money to ~**1,100 beneficiary (mule) accounts across ~57 banks** in 4 days.
- Victim accounts: 3 corporate accounts (incl. BCCI and a Maharashtra rural road agency).
- Police froze/recovered only ~₹9–17.5 crore; no arrests yet.
- **Lessons:** internal controls lived inside the same system the attacker controlled; no anomaly detection on "1,000+ new beneficiaries in a few days"; fast fan-out to mule accounts across banks.

### 2.2 CERT-In advisory — ~20 financial institutions hit via exposed APIs (Oct 2026)
- Attackers compromised **internet-exposed financial applications/APIs**, stole **payment-gateway and partner-bank credentials**, then initiated transfers using those legit credentials.
- **Lesson:** API security, secret management and partner-credential hygiene are weak points.

### 2.3 SBI — suspected leak of customer data on dark web (Oct 2026)
- CERT-In alerted SBI on 16 Oct 2026; ~3,900 customer records found; forensic agency engaged.
- **Lesson:** leaked data fuels targeted phishing / "bank official" impersonation calls.

### 2.4 Other Dec 2026 disclosures
- **Indian Bank:** bot-driven attacks disrupted internet banking.
- **Bank of India:** suspected compromise of some customer login credentials.
- **Kotak Mahindra Bank:** unusual cloud activity detected (no data loss found).
- **Bank of Baroda (Jul 2026):** business email compromise (BEC) incident disclosed.

### 2.5 Supply-chain ransomware — C-Edge Technologies (July 2024, still the reference case)
- Ransomware on a shared banking-tech vendor (reportedly via a misconfigured Jenkins server) knocked **~300 cooperative and regional rural banks** off payments for days.
- **Lesson:** small banks share vendors → one vendor breach = hundreds of banks down. Cooperative banks are the weakest link.

### 2.6 `.bank.in` domain flaw (June 2026)
- RBI mandated the trusted `.bank.in` domain, but a researcher showed someone with portal credentials could **repoint a real cooperative bank's domain to a phishing site**. IDRBT fixed it (CERT-In confirmed 25 Jun 2026).

---

## 3. Threat categories (what we must defend against)

### A. Customer-side fraud (highest volume)
1. **Authorised Push Payment (APP) / social engineering** — victim is tricked into sending money themselves (UPI "collect" requests, fake refunds, investment/task scams). RBI's April 2026 discussion paper calls this a *major concern*.
2. **"Digital arrest" scams** — fraudsters pose as CBI/ED/police on video calls, "arrest" the victim and make them transfer savings. I4C: 1.23 lakh complaints in 2024. Supreme Court (Aug 2026) ordered RBI to issue a mule-account SOP.
3. **Malicious APK banking trojans** — sent over WhatsApp as "KYC update", "credit card activation", "RTO challan", "PM-scheme" apps.
   - *KYCShadow* (Apr 2026): fake KYC app, steals PIN/Aadhaar/card, intercepts OTPs, routes traffic through attacker VPN.
   - *MR ROBOT* (malware-as-a-service): generates fake apps for specific Indian banks; **silently enables call forwarding** so the bank's verification call goes to the fraudster.
   - Delhi Police (Nov 2026): 22 arrests, 22,139 victims, ₹20+ crore. Surat: 336 malicious APKs, 31,000+ installs.
4. **SIM swap / OTP interception** and **deepfake voice/video** impersonation (emerging; little hard data yet).

### B. Money laundering infrastructure
5. **Mule accounts** — the "plumbing" of every scam. Rented/bought accounts (students, labourers, sometimes **bank insiders** helping open them). Money is split across layers of accounts within minutes, then cashed out via ATM, crypto or abroad.
   - ~32 lakh mule accounts flagged; ~4.5 lakh frozen in a year.
   - Bankers arrested in multiple cases (CBI probe on role of bank staff since Dec 2025).

### C. Attacks on the bank itself
6. **Payment portal / application compromise** (MahaPay) — bypassing maker-checker and OTP.
7. **API & credential abuse** (CERT-In Oct 2026 advisory).
8. **Ransomware & supply-chain attacks** on shared vendors (C-Edge).
9. **Data breaches / dark-web leaks** (SBI).
10. **Bot attacks / DDoS** on internet banking (Indian Bank).
11. **Business Email Compromise** (Bank of Baroda).
12. **Insider threats** — staff opening mule accounts, leaking data.

---

## 4. What the regulators are already doing (we should build *on* these, not repeat them)

| Measure | Status |
|---|---|
| RBI Authentication Directions — risk-based, beyond-SMS-OTP auth | Compliance from **1 Apr 2026** |
| RBI Commercial Banks – Digital Payment Security Controls Directions | Issued 31 Jul 2026 |
| **"Stop Switch"** — customer can instantly block all outgoing debits | Draft (2026) |
| **"Trusted Person"** — a registered relative acts as extra approval for big payments | Draft (2026) |
| Debit holds on suspected-fraud transactions (₹1,000+), up to 60 days | RBI draft Sept 2026 |
| **MuleHunter.AI** (RBI Innovation Hub) — AI mule detection | Live at 26+ banks (May 2026) |
| I4C Suspect Registry shared with banks; all banks incl. co-ops on I4C portal | Target Dec 2026 |
| `.bank.in` exclusive domain for banks | Rolling out |
| Revised fraud-liability framework | Reported from 1 Jan 2027 |
| CERT-In: report incidents within 6 hours | Since 2022 directions |

---

## 5. Gaps = opportunities for our solution

1. **Real-time, cross-bank mule detection** — money fans out to 57 banks in minutes; each bank only sees its own slice.
2. **Behaviour-based anomaly detection on corporate/payment portals** — a portal sending to 1,000 new beneficiaries in 3 days should auto-freeze.
3. **Tamper-proof maker-checker** — approvals signed cryptographically outside the system an attacker can modify.
4. **Scam-aware payment flow for customers** — detect "you are on a call with an unknown number while making a large transfer" / first-time high-value payee / digital-arrest pattern → cool-off + Trusted Person confirmation.
5. **Device-integrity checks** — detect sideloaded APKs, accessibility-service abuse, call-forwarding, remote-access apps before allowing a transaction.
6. **API & secret security** — short-lived tokens, mTLS, rate-limiting, partner-credential rotation.
7. **Affordable security for cooperative/RRB banks** — they share vendors and lack SOC teams.
8. **Insider-threat monitoring** — staff who open many accounts that later turn into mules.

---

## Sources
- Business Standard — Major banking data breaches in India: https://www.business-standard.com/industry/banking/from-sbi-to-icici-major-banking-data-breaches-cyberattacks-in-india-126102200475_1.html
- Kotak Neo — Biggest cyber attacks in India 2026: https://www.kotakneo.com/news/regulations/biggest-cyber-attacks-in-india-in-2026-from-sbi-and-tata-electronics-to-kudankulam-leak-and-bank-of-baroda/
- WorthvieW — Indian banks under cyberattack 2026: https://www.worthview.com/indian-banks-under-cyberattack-2026/
- MediaNama — UPI frauds cross ₹1,700 crore: https://www.medianama.com/2026/12/223-upi-frauds-rs-1701-crore-2026/
- Elets BFSI — Digital payment frauds rise to 3.58 lakh: https://bfsi.eletsonline.com/digital-payment-frauds-rbi-data/
- CIOL — Stop Switch proposal: https://www.ciol.com/news/upi-frauds-cross-1700-crore-amid-rbis-stop-switch-proposal-12936155
- Outlook — Bank of Maharashtra ₹92.5 crore theft: https://www.outlookindia.com/national/bank-of-maharashtra-cyber-theft-how-hackers-siphoned-925-crore
- Business Standard — Pune police question 30 in BoM probe: https://business-standard.com/amp/india-news/pune-police-question-30-in-92-crore-bank-of-maharashtra-cyber-fraud-probe-126122500351_1.html
- News4Bharat — 20 financial institutions hit (CERT-In): https://news4bharat.com/bfsi/20-financial-institutions-cyberattacks-cert-in-india-2026
- MediaNama — .bank.in cooperative bank report (PDF): https://www.medianama.com/wp-content/uploads/2026/06/CC-bank.in-report.pdf
- Business Standard — Mule accounts decoded: https://www.business-standard.com/finance/news/what-are-mule-accounts-cybercrime-banking-layer-india-fraud-rbi-126062400855_1.html
- KYCKart — I4C AI mule detection 2026: https://kyckart.com/company/blog/mule-accounts-i4c-ai-detection-2026
- CyberPeace — Bank insiders, crypto and mule accounts: https://cyberpeace.org/resources/blogs/inside-indias-cyber-fraud-economy-bank-insiders-crypto-and-mule-accounts
- GBHackers — Fake KYC Android malware via WhatsApp: https://gbhackers.com/fake-kyc-android-malware/
- Mirage Security — MR ROBOT fake bank apps: https://www.miragesecurity.ai/attacks/article/mr-robot-fakes-bank-apps-to-steal-otps-e0fe93c3
- TaxGuru — RBI draft: Stop Switch & Trusted Person: https://taxguru.in/rbi/rbi-draft-directions-2026-propose-digital-payment-stop-switch-trusted-person-authentication.html
- TaxGuru — RBI Digital Payment Security Controls Directions 2026: https://taxguru.in/rbi/rbi-issues-commercial-banks-digital-payment-security-controls-directions-2026.html
- RBI notification (Authentication Directions): https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12898
