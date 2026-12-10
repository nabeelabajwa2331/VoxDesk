import { Link } from 'react-router';
import { LEGAL } from '../../config/legal';
import { Fill, PolicyDoc } from './parts';

export function TermsPage() {
  return (
    <PolicyDoc
      policy="terms"
      title="Terms of Service"
      summary={
        <>
          The agreement between your salon and <Fill value={LEGAL.companyLegalName} /> for using {LEGAL.productName}. Please read it before you sign up. Using the
          service means you accept these terms.
        </>
      }
      sections={[
        {
          id: 'service',
          title: 'The service',
          body: (
            <p>
              {LEGAL.productName} gives salons an AI receptionist that answers calls and books appointments, and dashboards for the owner, reception and staff. The
              Free plan covers bookings and dashboards. The Pro plan adds managing services and prices.
            </p>
          ),
        },
        {
          id: 'accounts',
          title: 'Accounts',
          body: (
            <ul>
              <li>You must be 18 or older and able to enter into a contract for your business.</li>
              <li>The salon owner is responsible for the accounts they create for reception and staff, and for removing access when someone leaves.</li>
              <li>Keep your password private. Tell us straight away if you think someone else has used your account.</li>
            </ul>
          ),
        },
        {
          id: 'your-responsibilities',
          title: 'Your responsibilities as a salon',
          body: (
            <ul>
              <li>Keep your services, prices, opening hours and staff hours accurate. The AI receptionist quotes and books from them.</li>
              <li>Tell your customers that calls are answered by an AI receptionist and how you use their details.</li>
              <li>Get a parent’s or guardian’s consent before booking for anyone under 18.</li>
              <li>Do not use the service for anything unlawful, to send spam, or to store data you have no right to hold.</li>
            </ul>
          ),
        },
        {
          id: 'ai-receptionist',
          title: 'What the AI receptionist can and cannot do',
          body: (
            <>
              <p>
                The receptionist only confirms a booking after the system has checked that the time is free. It can still misunderstand a caller, for example a
                name or a request. Check new bookings in your dashboard, and use the transfer number setting so callers can reach a person.
              </p>
              <p>We do not promise that every call will be answered or understood. Phone networks and third-party services can fail.</p>
            </>
          ),
        },
        {
          id: 'plans-and-payment',
          title: 'Plans, payment and cancelling',
          body: (
            <ul>
              <li>The Pro plan is billed monthly in advance through Stripe. The full price, and whether tax is included, is shown before you pay.</li>
              <li>We tell you at least 30 days before a price change takes effect. You can cancel before then.</li>
              <li>
                You can cancel at any time in Settings, under Billing. Pro stays active until the end of the period you have paid for, then the account moves to the
                Free plan. Nothing is deleted when you downgrade.
              </li>
              <li>
                Refunds are covered by the <Link to="/refunds">Refund Policy</Link>.
              </li>
            </ul>
          ),
        },
        {
          id: 'your-data',
          title: 'Your data',
          body: (
            <p>
              Your salon’s data belongs to you. We use it only to provide the service, as described in the <Link to="/privacy">Privacy Policy</Link>. You can ask for a
              copy at any time. When you close your account we delete it after the period stated in the Privacy Policy, except records we must keep by law.
            </p>
          ),
        },
        {
          id: 'availability',
          title: 'Availability and changes',
          body: (
            <p>
              We work to keep the service running and to fix problems quickly, but we cannot promise it will never be interrupted. We may improve or change features.
              If we remove something you rely on, we tell owners in advance.
            </p>
          ),
        },
        {
          id: 'liability',
          title: 'Liability',
          body: (
            <p>
              <Fill value="[Limitation of liability clause: to be written by your lawyer for the governing law below]" />
            </p>
          ),
        },
        {
          id: 'ending',
          title: 'Ending the agreement',
          body: (
            <p>
              You can stop using the service and close your account at any time. We may suspend an account that breaks these terms, after warning you unless the
              breach is serious or unlawful.
            </p>
          ),
        },
        {
          id: 'law',
          title: 'Governing law',
          body: (
            <p>
              These terms are governed by <Fill value={LEGAL.governingLaw} />.
            </p>
          ),
        },
      ]}
    />
  );
}
