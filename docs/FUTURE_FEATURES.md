# Future features: more email metadata

Ideas for metadata MailPilot could extract from each email, and the features
each one would make possible. None of these are planned for a specific release
yet. Add a field only together with the feature that uses it: every extracted
field makes analysis cost more tokens and adds room for mistakes.

There are two kinds of metadata:

- **Shared lists** (like categories, keywords, and document types): the AI
  extracts raw values, and the Knowledge Center groups them into a short list.
- **Per-email facts** (like amounts and dates): they belong to one email and
  are never grouped.

## Extracted by the AI

### Email kind

What sort of email it is: newsletter, transactional, notification, personal
conversation, marketing, or security alert. A shared list, organized in the
Knowledge Center like categories.

- **Better cleanup:** suggest newsletters and marketing to archive, instead of
  relying on Gmail's Promotions label.
- Filters such as "only real conversations" in the email list.

### Action items with due dates

Concrete tasks the email asks for, for example "Pay EUR 120 by Dec 15" or
"Reply to the landlord about the inspection".

- **To-do and deadlines view:** everything you need to do, sorted by due date.
- Overdue and "due this week" counts on the Overview.

### Money

Amount, currency, merchant, payment method, and whether the charge is
**recurring**.

- **Subscriptions page:** every recurring charge, its price, and when it last
  ran, with price changes highlighted.
- **Spending overview** per month, merchant, or category.

### Important dates

Appointments, travel dates, renewals, and expiry dates (contracts, warranties,
insurance, ID documents).

- **Timeline or calendar view** of upcoming dates.
- Reminders before something expires or renews.

### Order and delivery

Order number, tracking number, carrier, and delivery status.

- **Packages view:** what is on the way, delivered, or delayed.
- Grouping all emails about one order, from confirmation to delivery.

### Travel details

Flight number, route, departure and arrival times, booking code, hotel name,
and check-in and check-out dates.

- **Trips view:** each trip with its flights, hotels, and documents together.

### Sensitive content flag

Whether the email holds financial, health, legal, or identity information.

- **Safer cleanup:** never suggest sensitive emails for archiving, regardless
  of how their category is named.
- Option to exclude sensitive emails from AI analysis altogether.

### Per-attachment document type

The type of each attachment (this PDF is an invoice, that one a contract),
read from the attachment's text rather than guessed from the email body.

- **More accurate Documents page,** including emails with several different
  documents attached.
- Amounts and reference numbers taken from the invoice itself.

## Read from email headers (no AI, no cost)

### Unsubscribe link and mailing list (done)

The `List-Unsubscribe` and `List-Id` headers now drive Cleanup: newsletter
detection and one-click unsubscribe. Still open: grouping newsletters by
mailing list rather than by sender.

### Reply status

Whether you replied in the thread, and who is waiting on whom.

- **"Waiting for a reply"** and **"you haven't answered"** lists.

### Sender checks

Whether `Reply-To` differs from the sender, and the results of the sender
authentication checks (SPF and DKIM).

- **Phishing hints** on suspicious emails.
