import { Link } from 'react-router';
import { LEGAL } from '../../config/legal';
import { EmailLink, PolicyDoc } from './parts';

export function RefundPage() {
  const days = LEGAL.refundWindowDays;
  return (
    <PolicyDoc
      policy="refunds"
      title="Refund Policy"
      summary={
        <>
          When you can get your money back for the Pro plan, and exactly how. The Free plan costs nothing, so there is nothing to refund.
        </>
      }
      sections={[
        {
          id: 'when',
          title: 'When we refund',
          body: (
            <ul>
              <li>
                <strong>First Pro payment:</strong> a full refund if you ask within {days} days of paying for the first time.
              </li>
              <li>
                <strong>Mistakes:</strong> a full refund at any time for a double charge, a charge after you cancelled, or a wrong amount.
              </li>
              <li>
                <strong>Service failure:</strong> if the service was unavailable for a large part of a billing month because of a fault on our side, we refund that
                month in proportion.
              </li>
            </ul>
          ),
        },
        {
          id: 'when-not',
          title: 'When we do not refund',
          body: (
            <ul>
              <li>Renewals after the first payment, when the service worked as described. Cancel before the renewal date to avoid the next charge.</li>
              <li>The unused part of a month after you cancel. Pro stays active until the end of that month instead.</li>
            </ul>
          ),
        },
        {
          id: 'how',
          title: 'How to ask',
          body: (
            <ol>
              <li>
                Use the <Link to="/contact">contact form</Link> and choose “Billing”, or email <EmailLink email={LEGAL.supportEmail} />.
              </li>
              <li>Include your salon name, the account owner’s email and the date of the charge.</li>
              <li>We reply within {LEGAL.responseTime} to say whether the refund is approved, and why if it is not.</li>
            </ol>
          ),
        },
        {
          id: 'timeline',
          title: 'When the money arrives',
          body: (
            <p>
              Approved refunds go back to the card you paid with, through Stripe. Stripe sends them at once; your bank usually shows them within{' '}
              {LEGAL.refundArrivalBusinessDays} business days. We email you when we send the refund.
            </p>
          ),
        },
        {
          id: 'cancelling',
          title: 'Cancelling Pro',
          body: (
            <p>
              Owners can cancel in Settings, under Billing, without contacting us. You are not charged again, and you keep Pro until the end of the period already paid
              for.
            </p>
          ),
        },
      ]}
    />
  );
}
