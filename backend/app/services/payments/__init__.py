"""Provider-neutral billing: payments, Pro entitlement, bank transfers, audit, notifications.

- entitlement.py is the only code that grants or ends paid Pro time.
- bank_transfer.py: owner submits a transfer reference; the platform admin approves or
  rejects it from the CLI after checking the real bank statement.
- checkout.py: card payments through a provider (Safepay, added once a sandbox exists).
- provider.py: the interface a payment gateway implements.
- daily.py: renewal reminders, expiry and abandoned checkouts (`python -m app.cli billing daily`).
"""
