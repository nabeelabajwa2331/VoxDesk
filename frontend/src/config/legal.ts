/**
 * Business and legal details shown on the policy, contact and data request pages.
 *
 * Values in [square brackets] are placeholders. They render highlighted, and every
 * policy page shows a "Draft" notice until `reviewed` is true. Fill these in, have a
 * lawyer review the four policies, then set `reviewed: true`.
 */
export const LEGAL = {
  reviewed: false,

  productName: 'VoxDesk AI',
  companyLegalName: '[Company legal name]',
  registeredAddress: '[Registered office address]',
  country: 'Pakistan',
  governingLaw: '[Governing law and courts, e.g. the laws of Pakistan, courts of Lahore]',

  supportEmail: '[support@your-domain.com]',
  privacyEmail: '[privacy@your-domain.com]',
  /** Shown next to every contact option. Keep it a promise you can meet. */
  responseTime: '2 working days',
  /** How long a privacy request (access, correction, deletion) may take at most. */
  privacyRequestDays: 30,

  hostingProvider: '[Hosting provider and region]',
  voiceProvider: '[Telephony / voice AI provider]',

  /** Refunds on the Pro plan. */
  refundWindowDays: 7,
  /** Stripe's usual time for a refund to reach the card. */
  refundArrivalBusinessDays: '5 to 10',

  /** Retention periods. Confirm each one; the defaults are proposals. */
  retention: {
    afterAccountClosed: '30 days',
    callRecords: '[90 days]',
    serverLogs: '30 days',
    billingRecords: '[the period tax law requires, e.g. 6 years]',
    contactMessages: '12 months',
  },

  /** Set by the backend. Update once the real cookie name and lifetime are fixed. */
  sessionCookie: { name: '[session cookie name]', lifetime: '[14 days]' },

  lastUpdated: {
    privacy: '2026-12-04',
    terms: '2026-12-04',
    refunds: '2026-12-04',
    cookies: '2026-12-04',
  },
} as const;

export type PolicyId = keyof typeof LEGAL.lastUpdated;

export const POLICY_LINKS: { to: string; label: string }[] = [
  { to: '/privacy', label: 'Privacy Policy' },
  { to: '/terms', label: 'Terms of Service' },
  { to: '/refunds', label: 'Refund Policy' },
  { to: '/cookies', label: 'Cookie Policy' },
];

export const isPlaceholder = (v: string) => v.startsWith('[') && v.endsWith(']');
