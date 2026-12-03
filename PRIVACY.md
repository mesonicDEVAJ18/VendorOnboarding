# Privacy policy

Effective 3 December 2026.

Vendor Onboarding is a case-study project built by Devaj Rathore for the Zamp take-home (PS-2, Operations). It is not a commercial service. This policy covers the deployed app and the Gmail account it uses.

**This is a demo.** Don't enter real company, tax or bank details. The database is wiped at least every 30 days, and every record goes with it.

## What we collect

**Vendors** (people invited to onboard a company):

- What you type on the form: company name, entity type, address, registration number, contact name and phone, tax IDs (such as PAN and GSTIN), bank account details and document expiry dates. Your contact email is the address you were invited at.
- The documents you email us. **We don't keep the files or their text.** Each attachment is read once on our server (PDF text with pypdf, scans with Tesseract OCR) and we store only its SHA-256 hash, size, format, PDF metadata, and the identifiers and fields read from it (such as a PAN or account number). The file stays in the Gmail message you sent; we fetch it again only to verify its hash or build a record pack for the team.
- A log of every email sent to you or received from you (addresses, subject, time, delivery status), and an audit trail of every action on your onboarding.
- Your language choice.

You have no account. You get signed links that expire after 5 days; we store only a hash of each link.

**Team members** (people who review onboardings): email address, role, a hashed password, and an audit record of logins and changes.

## How we use it

Only to run the onboarding: check your details and documents against fixed, named rules, decide a status, email you what to fix, and keep an audit trail of how each decision was made. No AI model, LLM or third-party service reads your data or makes a decision. We don't sell or share your data, and we don't use it for advertising.

## Google user data

The app uses the Gmail API on its own project mailbox with two scopes:

- `gmail.send`, to send invites, status updates and reminders.
- `gmail.readonly`, to read replies whose subject carries an onboarding reference (`VND-0042`) and download their attachments.

Data from Gmail is used only for those two purposes. It isn't transferred to anyone else, used for ads, or used to train any AI model, and no person reads it except team members reviewing an onboarding. The app's use and transfer of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## Cookies

Team pages use Django's session and CSRF cookies, which are needed to log in and to submit forms safely. Vendor form pages keep the values you've typed in your browser's session storage for one reload when you switch language, then clear them. There are no analytics, advertising or tracking cookies.

## Who else handles it

- **Google** (Gmail) carries every email and holds the attachments.
- **Render** hosts the app and its Postgres database (Singapore region).
- **GitHub Actions** sends a daily request that starts the reminder job; it sees no vendor data.

The app downloads public reference lists (the US Treasury's OFAC SDN list and Razorpay's RBI IFSC list). Nothing about you is sent to them.

## How long we keep it

At most 30 days. Records are append-only while they exist, so the audit trail stays complete. The demo runs on Render's free tier, whose database expires 30 days after it's created; it is then deleted and a fresh, empty one takes its place, so every vendor, document record, email log and audit event is gone. It may be wiped sooner to reset the demo. Emails stay in the project's Gmail mailbox until they're deleted there. The project will be taken down after the case study.

## Your choices

Email **devaj23190@iiitd.ac.in** to see what's stored about you or to have it deleted. Please include your onboarding reference (`VND-…`) if you have one.

## Changes

Changes to this policy are made in this file; its [history](https://github.com/mesonicDEVAJ18/VendorOnboarding/commits/main/PRIVACY.md) shows each one.
