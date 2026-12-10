export type Role = 'OWNER' | 'RECEPTIONIST' | 'STAFF';
export type Plan = 'FREE' | 'STARTER' | 'PRO' | 'PROFESSIONAL';
export type PaidPlan = Exclude<Plan, 'FREE'>;

export type AppointmentStatus = 'PENDING' | 'CONFIRMED' | 'COMPLETED' | 'CANCELLED' | 'NO_SHOW';
export type BookingSource = 'AI_CALL' | 'RECEPTION' | 'ONLINE' | 'OWNER';

export type DateFormat = 'medium' | 'dmy' | 'iso';

export interface TimeRange {
  start: string;
  end: string;
}

export interface DayHours {
  open: string;
  close: string;
}

/** Index 0 is Sunday, matching Date#getDay. `null` means closed. */
export type WeeklyHours = (DayHours | null)[];

export interface NotificationPreferences {
  newBooking: boolean;
  cancellation: boolean;
  dailySummary: boolean;
  channel: 'EMAIL' | 'WHATSAPP' | 'SMS';
}

export interface CancellationPolicy {
  noticeHours: number | null;
  allowRetain: boolean;
  note: string;
}

export interface Business {
  id: string;
  name: string;
  phone: string;
  email: string;
  address: string;
  timeZone: string;
  currency: string;
  locale: string;
  dateFormat: DateFormat;
  plan: Plan;
  workingHours: WeeklyHours;
  cancellationPolicy: CancellationPolicy;
  notifications: NotificationPreferences;
  receptionistActive: boolean;
}

export interface User {
  id: string;
  businessId: string;
  name: string;
  email: string;
  phone: string;
  role: Role;
  staffId?: string;
}

export interface Session {
  user: User;
  business: Business;
}

export interface StaffMember {
  id: string;
  businessId: string;
  name: string;
  title: string;
  phone: string;
  email: string;
  active: boolean;
  serviceIds: string[];
  workingHours: WeeklyHours;
  upcomingCount: number;
  monthCount: number;
  /** Sign-in state: no login, an open email invitation, or an active login. */
  login: StaffLogin;
}

export type StaffLogin = 'NONE' | 'INVITED' | 'ACTIVE';

export interface SignUpInput {
  businessName: string;
  name: string;
  email: string;
  phone?: string;
  password: string;
}

/** A person with a login in this business (one membership). */
export interface TeamMember {
  id: string;
  userId: string;
  name: string;
  email: string;
  role: Role;
  staffId?: string;
  active: boolean;
  lastLoginAt?: string;
  isYou: boolean;
}

export interface Invitation {
  id: string;
  email: string;
  name?: string;
  role: Role;
  staffId?: string;
  expiresAt: string;
  expired: boolean;
  sentAt: string;
  createdAt: string;
  /** Demo mode only: the link the invitation email would contain. */
  demoLink?: string;
}

export interface Team {
  members: TeamMember[];
  invitations: Invitation[];
}

export interface InviteInput {
  email: string;
  role: 'RECEPTIONIST' | 'STAFF';
  staffId?: string;
  name?: string;
}

/** What the invited person sees before accepting. */
export interface InvitationPreview {
  businessName: string;
  role: Role;
  email: string;
  name?: string;
  invitedBy?: string;
  /** The email already has a VoxDesk login: they confirm with that password. */
  hasAccount: boolean;
}

export interface Service {
  id: string;
  businessId: string;
  name: string;
  description: string;
  durationMin: number;
  price: number;
  staffIds: string[];
  active: boolean;
}

export interface Customer {
  id: string;
  businessId: string;
  name: string;
  phone?: string;
  email?: string;
  notes?: string;
  createdAt: string;
  appointmentCount: number;
  lastAppointmentAt?: string;
  nextAppointmentAt?: string;
}

export interface Appointment {
  id: string;
  businessId: string;
  customerId: string;
  customerName: string;
  customerPhone?: string;
  staffId: string;
  staffName: string;
  serviceId: string;
  serviceName: string;
  start: string;
  end: string;
  status: AppointmentStatus;
  source: BookingSource;
  price?: number;
  notes?: string;
  customerNotes?: string;
  cancelRequested?: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface Slot {
  start: string;
  end: string;
  staffId: string;
  staffName: string;
}

export type CancellationRequestStatus = 'OPEN' | 'APPROVED' | 'RETAINED';

export interface CancellationRequest {
  id: string;
  appointment: Appointment;
  requestedAt: string;
  reason?: string;
  channel: BookingSource;
  status: CancellationRequestStatus;
  resolvedAt?: string;
  resolvedBy?: string;
}

export type ActivityActor = 'AI' | 'RECEPTION' | 'OWNER' | 'ONLINE' | 'STAFF' | 'SYSTEM';
export type ActivityKind = 'BOOKED' | 'CANCELLED' | 'CANCEL_REQUESTED' | 'RESCHEDULED' | 'TRANSFERRED' | 'ANSWERED' | 'CONFIRMED';

export interface Activity {
  id: string;
  kind: ActivityKind;
  actor: ActivityActor;
  actorName?: string;
  text: string;
  createdAt: string;
}

export interface AppNotification {
  id: string;
  title: string;
  body: string;
  createdAt: string;
  read: boolean;
  href?: string;
}

export interface DailyPoint {
  date: string;
  booked: number;
  cancelled: number;
  revenue: number;
}

export interface Analytics {
  from: string;
  to: string;
  appointments: number;
  confirmed: number;
  cancellations: number;
  cancellationRate: number;
  revenue: number;
  previous: { appointments: number; revenue: number; cancellationRate: number };
  daily: DailyPoint[];
  services: { serviceId: string; name: string; count: number; revenue: number }[];
  staff: {
    staffId: string;
    name: string;
    title: string;
    count: number;
    revenue: number;
    cancellationRate: number;
    utilisation: number;
  }[];
}

export interface Faq {
  id: string;
  question: string;
  answer: string;
}

export interface ReceptionistConfig {
  active: boolean;
  name: string;
  greeting: string;
  languages: string[];
  faqs: Faq[];
  booking: {
    allowBooking: boolean;
    requireConfirmation: boolean;
    minNoticeHours: number;
    maxDaysAhead: number;
  };
  cancellation: {
    allowCancellation: boolean;
    sendToReception: boolean;
  };
  escalation: {
    transferNumber: string;
    transferOnRequest: boolean;
    transferKeywords: string[];
    afterHours: 'TAKE_MESSAGE' | 'BOOK_ONLY';
  };
}

export interface ReceptionistTestReply {
  reply: string;
  intent: string;
  note: string;
}

export type CallMode = 'BROWSER_TEST' | 'PHONE';
export type CallOutcome =
  | 'IN_PROGRESS'
  | 'BOOKED'
  | 'CANCEL_REQUESTED'
  | 'CANCELLED'
  | 'MESSAGE'
  | 'TRANSFER_REQUESTED'
  | 'INFO'
  | 'ABANDONED';

/** A conversation handled by the AI receptionist. */
export interface Call {
  id: string;
  mode: CallMode;
  outcome: CallOutcome;
  callerName?: string;
  callerPhone?: string;
  startedAt?: string;
  endedAt?: string;
  durationSeconds?: number;
  summary?: string;
  appointmentId?: string;
  createdAt: string;
}

export interface CallDetail extends Call {
  transcript: { role: 'caller' | 'agent' | string; text: string; at?: string }[];
}

/** Everything the browser needs to join a test call's LiveKit room. */
export interface TestCall {
  callId: string;
  url: string;
  token: string;
  /** Out of minutes: the AI only takes a message and ends the call within a minute. */
  messageOnly?: boolean;
}

export type IntegrationStatus = 'CONNECTED' | 'DISCONNECTED' | 'ERROR';

export interface Integration {
  id: string;
  name: string;
  description: string;
  status: IntegrationStatus;
  account?: string;
  lastSyncAt?: string;
  error?: string;
}

export interface ScheduleDay {
  date: string;
  hours: TimeRange | null;
  breaks: (TimeRange & { label: string })[];
  unavailable: (TimeRange & { label: string })[];
}

export interface StaffSchedule {
  staffId: string;
  days: ScheduleDay[];
  appointments: Appointment[];
}

export interface StaffProfile {
  user: User;
  staff: StaffMember;
  services: Service[];
  notifications: NotificationPreferences;
}

export type SubscriptionStatus = 'NONE' | 'ACTIVE' | 'TRIALING' | 'PAST_DUE' | 'CANCELED' | 'INCOMPLETE';

export type PaymentMethod = 'SAFEPAY_CARD' | 'SAFEPAY_RECURRING' | 'BANK_TRANSFER';
export type PaymentStatus = 'CREATED' | 'PENDING_REVIEW' | 'SUCCEEDED' | 'FAILED' | 'REJECTED' | 'EXPIRED';
/** What a payment buys: a month of a plan, or extra AI minutes (kept until used). */
export type PaymentPurpose = 'PLAN' | 'MINUTES';

/** One payment attempt. Amounts are in rupees (PKR). */
export interface Payment {
  id: string;
  method: PaymentMethod;
  status: PaymentStatus;
  amount: number;
  currency: string;
  purpose: PaymentPurpose;
  plan?: PaidPlan;
  minutes?: number;
  periodStart?: string;
  periodEnd?: string;
  transactionReference?: string;
  paidOn?: string;
  /** Why a transfer was rejected or a card payment failed. */
  reason?: string;
  reviewedAt?: string;
  createdAt: string;
}

/** AI receptionist minutes, whole minutes. Plan minutes reset each period; extra minutes never expire. */
export interface MinutesBalance {
  /** The plan whose monthly minutes apply now. */
  plan: Plan;
  included: number;
  used: number;
  planLeft: number;
  extraLeft: number;
  remaining: number;
  periodStart?: string;
  periodEnd?: string;
  /** Out of minutes: the AI only takes messages. */
  messageOnly: boolean;
}

/**
 * Billing state as the backend knows it. A plan is granted only by a payment the provider
 * confirmed server-side or a bank transfer the VoxDesk team verified; the frontend never sets the plan.
 */
export interface Subscription {
  plan: Plan;
  status: SubscriptionStatus;
  priceLabel?: string;
  currentPeriodEnd?: string;
  cancelAtPeriodEnd: boolean;
  hasBillingAccount: boolean;
  method?: PaymentMethod;
  autoRenew: boolean;
  /** A bank transfer waiting to be verified. */
  pendingPayment?: Payment;
  /** A different plan already paid for, starting when the current period ends. */
  nextPlan?: PaidPlan;
  minutes: MinutesBalance;
}

export interface PlanOption {
  plan: PaidPlan;
  name: string;
  minutes: number;
  /** Rupees a month. */
  price: number;
}

/** Plans and prices, set on the server. */
export interface Plans {
  plans: PlanOption[];
  extraMinutePrice: number;
  minExtraMinutes: number;
  maxExtraMinutes: number;
  trialMinutes: number;
  currency: string;
}

export interface BankDetails {
  accountTitle: string;
  bankName: string;
  iban?: string;
  accountNumber?: string;
  currency: string;
  /** Code to quote in the transfer description. */
  reference: string;
}

export interface BankTransferInput {
  /** What the transfer pays for; the amount due is worked out on the server. */
  purpose: PaymentPurpose;
  plan?: PaidPlan;
  minutes?: number;
  transactionReference: string;
  paidOn: string;
  payerName: string;
  payerBank: string;
}