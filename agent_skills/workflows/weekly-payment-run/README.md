# Weekly payment run

**The job:** every Friday, accounts payable decides which vendor invoices to
pay. Two skills each answer half of it. [vendor-onboarding-checks](../../skills/vendor-onboarding-checks)
says whether a new vendor can be paid at all, and
[invoice-three-way-match](../../skills/invoice-three-way-match) says whether
an invoice matches what was ordered and received. This workflow joins them
with the vendor master and the due dates into one proposal a controller can
approve.

```bash
python3 run_payment_run.py --run-date 2027-01-08 --format md
```

## What comes out (synthetic data in `data/`)

Nine invoices from six vendors, three of them onboarded this week:

| Action | Invoices | Amount (INR) | Why |
|---|---|---|---|
| Pay | Delta Fasteners, Apex | 136,880 | Matched, active vendor, already due |
| Pay after bank checks | Sunrise Logistics | 82,880 | First payment to a vendor created this week: penny drop and a call-back first |
| Hold, match exception | Apex duplicate, Kaveri | 225,080 | A reformatted duplicate of a paid invoice; 600 cartons billed but not received |
| Hold, vendor review | Prakash Electricals | 127,440 | MSME vendor on 60-day terms; the law caps them at 45 |
| Block | Bluefin, Northwind | 98,570 | A director close to an internal watchlist name; a vendor nobody onboarded |
| Schedule | Apex | 42,480 | Not due until 27 Jan |

One more line matters most: **Kaveri Packaging is an MSME supplier whose
legal due date is 13 Jan**, five days away, and its invoice is on hold. The
matched part, INR 110,208, can be released now. The proposal flags this
because late payment to MSME suppliers carries statutory interest.

## How the pieces fit

1. `check_vendors.py` on this week's onboarding requests: ready, needs review
   or reject, with findings.
2. `match.py` on POs, goods receipts and invoices: approve or hold, with the
   amount at risk and the part that could be released.
3. `run_payment_run.py` joins them by vendor name and computes due dates. For
   MSME suppliers it uses the agreed terms capped at 45 days, counted from the
   later of the invoice date and the goods receipt.

An agent doing this job loads both skills, runs this script, and writes the
note to the controller. Nothing is paid: the output is a proposal.

## Limits

- Vendors are joined by legal name. A real system joins on vendor id.
- The MSME date is an approximation of "date of acceptance". Check the
  receipt and inspection records when the date is close.
- Vendor names and data are synthetic.
