import { Link } from 'react-router';
import { LEGAL } from '../../config/legal';
import { DataTable, EmailLink, Fill, PolicyDoc } from './parts';

const R = LEGAL.retention;

export function PrivacyPage() {
  return (
    <PolicyDoc
      policy="privacy"
      title="Privacy Policy"
      summary={
        <>
          What {LEGAL.productName} collects, why, who it goes to and how long we keep it. In short: we collect only what is needed to run bookings for
          your salon, we never sell it, and we use no advertising or analytics trackers.
        </>
      }
      sections={[
        {
          id: 'who-we-are',
          title: 'Who we are',
          body: (
            <>
              <p>
                {LEGAL.productName} is run by <Fill value={LEGAL.companyLegalName} />, <Fill value={LEGAL.registeredAddress} />. You can reach us about privacy at{' '}
                <EmailLink email={LEGAL.privacyEmail} />.
              </p>
              <p>We handle two kinds of personal data, and our role is different for each:</p>
              <ul>
                <li>
                  <strong>Salon accounts</strong> (owners, receptionists and staff who sign in). We decide how this data is used, so we are responsible for it.
                </li>
                <li>
                  <strong>Salon customers</strong> (people who call or book with a salon). The salon decides what to keep about its customers. We store and process it
                  only on the salon’s instructions, to run their bookings. If you are a salon customer, the salon is your first point of contact, but you can also
                  ask us directly.
                </li>
              </ul>
            </>
          ),
        },
        {
          id: 'what-we-collect',
          title: 'What we collect, why, and for how long',
          body: (
            <>
              <DataTable
                caption="Data we collect"
                head={['Data', 'Why we need it', 'How long we keep it']}
                rows={[
                  [
                    'Account: name, email, role, business you work for. Your password is stored only as a one-way hash, never as readable text.',
                    'To sign you in and show each role only what it needs.',
                    `While the account is open, then ${R.afterAccountClosed}.`,
                  ],
                  [
                    'Business details: salon name, phone, email, address, opening hours, services, prices, cancellation policy.',
                    'To run the dashboards and let the AI receptionist answer correctly.',
                    `While the account is open, then ${R.afterAccountClosed}.`,
                  ],
                  [
                    'Salon customers: name, phone number, optional email, notes the salon adds, appointment history.',
                    'To book, move and cancel appointments and let staff prepare.',
                    `Until the salon deletes them or closes its account, then ${R.afterAccountClosed}.`,
                  ],
                  [
                    'Calls handled by the AI receptionist: caller’s number, what they asked for, and the outcome (booked, cancelled, passed to reception).',
                    'To make bookings and let the salon follow up on calls.',
                    <Fill key="c" value={R.callRecords} />,
                  ],
                  [
                    'Billing: plan, subscription status and a Stripe customer reference. Card details are entered on Stripe’s page and never reach us.',
                    'To charge for the Pro plan and keep tax records.',
                    <Fill key="b" value={R.billingRecords} />,
                  ],
                  [
                    'Technical: a sign-in cookie, and server logs with IP address, browser and time of each request.',
                    'To keep you signed in and to detect and stop misuse.',
                    `Logs: ${R.serverLogs}. Cookie: see the Cookie Policy.`,
                  ],
                  [
                    'Messages and requests you send us: name, email, what you wrote.',
                    'To reply and to keep a record of privacy requests.',
                    `${R.contactMessages}.`,
                  ],
                ]}
              />
              <p>We do not ask for, and salons should not enter, sensitive data such as health, religious or financial details in customer notes.</p>
            </>
          ),
        },
        {
          id: 'what-we-do-not-do',
          title: 'What we do not do',
          body: (
            <ul>
              <li>We do not sell or rent personal data.</li>
              <li>We do not use advertising, analytics or tracking scripts, and we do not build profiles of salon customers.</li>
              <li>We do not send marketing to salon customers. Salons choose which booking notifications they send.</li>
              <li>We do not use your salon’s customer data to train AI models for other businesses.</li>
            </ul>
          ),
        },
        {
          id: 'sharing',
          title: 'Who we share it with',
          body: (
            <>
              <p>Only with service providers we need to run {LEGAL.productName}, each bound to use the data only for that purpose:</p>
              <ul>
                <li>
                  <strong>Stripe</strong>, for Pro plan payments. Stripe handles card details under its own privacy policy.
                </li>
                <li>
                  <strong>Google</strong>, only if a salon connects Google Calendar. Appointments are then copied to the connected calendars.
                </li>
                <li>
                  <strong>Messaging providers</strong> for the notifications a salon turns on (WhatsApp, SMS or email).
                </li>
                <li>
                  <strong>Telephony and voice AI</strong>: <Fill value={LEGAL.voiceProvider} />, to answer calls.
                </li>
                <li>
                  <strong>Hosting</strong>: <Fill value={LEGAL.hostingProvider} />, where the data is stored.
                </li>
              </ul>
              <p>We also disclose data when the law requires it, and we tell the affected salon unless we are legally prevented from doing so.</p>
            </>
          ),
        },
        {
          id: 'children',
          title: 'Children',
          body: (
            <>
              <p>
                Accounts are for adults: you must be 18 or older to sign in or contact us. Our public forms ask you to confirm this. Salons are responsible for getting
                a parent’s or guardian’s consent before booking an appointment for anyone under 18, and should not record more about a child than the booking needs.
              </p>
              <p>
                If you are a parent or guardian and believe we hold your child’s data without your consent, use the <Link to="/data-request">data request form</Link>{' '}
                and we will delete it.
              </p>
            </>
          ),
        },
        {
          id: 'your-rights',
          title: 'Your rights',
          body: (
            <>
              <p>You can ask us to:</p>
              <ul>
                <li>give you a copy of the personal data we hold about you;</li>
                <li>correct data that is wrong;</li>
                <li>delete your data, unless we must keep it by law (for example, billing records);</li>
                <li>stop using your data for a purpose you object to.</li>
              </ul>
              <p>
                Use the <Link to="/data-request">data request form</Link> or email <EmailLink email={LEGAL.privacyEmail} />. We confirm receipt within{' '}
                {LEGAL.responseTime} and complete the request within {LEGAL.privacyRequestDays} days. We may ask you to confirm your identity first, so we do not
                hand data to the wrong person. There is no charge.
              </p>
            </>
          ),
        },
        {
          id: 'security',
          title: 'How we protect it',
          body: (
            <ul>
              <li>All traffic is encrypted with HTTPS.</li>
              <li>Passwords are stored only as salted one-way hashes.</li>
              <li>Each salon’s data is kept separate, and every request is checked against the signed-in person’s role and salon.</li>
              <li>Staff accounts see only their own appointments and customers, without phone numbers or prices.</li>
            </ul>
          ),
        },
        {
          id: 'changes',
          title: 'Changes to this policy',
          body: (
            <p>
              When we change this policy we update the date at the top. If a change affects how we use your data, we email salon owners at least 14 days before it
              takes effect.
            </p>
          ),
        },
      ]}
    />
  );
}
