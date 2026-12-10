import type {
  Activity,
  Analytics,
  AppNotification,
  Appointment,
  AppointmentStatus,
  BankDetails,
  PaidPlan,
  Plans,
  BankTransferInput,
  Business,
  Call,
  CallDetail,
  CancellationRequest,
  CancellationRequestStatus,
  Customer,
  Integration,
  Invitation,
  InvitationPreview,
  InviteInput,
  NotificationPreferences,
  Payment,
  ReceptionistConfig,
  ReceptionistTestReply,
  Service,
  Session,
  SignUpInput,
  Slot,
  StaffMember,
  StaffProfile,
  StaffSchedule,
  Subscription,
  Team,
  TestCall,
} from '../types/domain';

export interface EmailSent {
  message: string;
  /** Demo mode only: the link the email would contain. The real server never returns it. */
  demoLink?: string;
}

export interface AppointmentQuery {
  from?: string;
  to?: string;
  status?: AppointmentStatus[];
  staffId?: string;
  serviceId?: string;
  customerId?: string;
  search?: string;
  sort?: 'asc' | 'desc';
  limit?: number;
}

export interface AvailabilityQuery {
  serviceId: string;
  staffId?: string;
  date: string;
  excludeAppointmentId?: string;
}

export interface CreateAppointmentInput {
  customerId: string;
  serviceId: string;
  staffId: string;
  start: string;
  notes?: string;
  idempotencyKey: string;
}

export interface RescheduleInput {
  start: string;
  staffId: string;
  idempotencyKey: string;
}

export interface CustomerInput {
  name: string;
  phone: string;
  /** In an update, '' clears `email` or `notes`, and leaving the field out keeps it. */
  email?: string;
  notes?: string;
}

export type StaffInput = Pick<StaffMember, 'name' | 'title' | 'phone' | 'email' | 'serviceIds' | 'workingHours'>;
export type ServiceInput = Pick<Service, 'name' | 'description' | 'durationMin' | 'price' | 'staffIds' | 'active'>;

export interface ProfilePatch {
  phone?: string;
  email?: string;
  notifications?: NotificationPreferences;
}

export type ContactTopic = 'QUESTION' | 'BILLING' | 'PRIVACY' | 'OTHER';

/** Sent from the public contact page. Needs no session. */
export interface ContactInput {
  name: string;
  email: string;
  topic: ContactTopic;
  message: string;
  /** The sender confirmed they are 18 or older. */
  adult: true;
  /** The sender agreed to the Privacy Policy. The backend stores this with the time. */
  consent: true;
}

export type DataRequestKind = 'DELETE' | 'ACCESS' | 'CORRECT';
export type DataRequesterRole = 'SALON_CUSTOMER' | 'ACCOUNT_HOLDER' | 'STAFF' | 'GUARDIAN';

/** Sent from the public data request page. Needs no session. */
export interface DataRequestInput {
  kind: DataRequestKind;
  role: DataRequesterRole;
  name: string;
  email: string;
  /** Optional. Salons find customers by phone, so it helps locate records made by phone. */
  phone?: string;
  /** Optional. Which salon holds the data, when the requester is a salon customer. */
  salonName?: string;
  details?: string;
  consent: true;
}

/**
 * Everything the frontend asks of the backend. `httpApi` implements it against
 * the FastAPI service; `mockApi` implements it in memory for demos. The backend
 * is the authority for availability, permissions and tenant isolation: the
 * session cookie identifies the user and business, so no call sends a tenant id.
 */
export interface VoxDeskApi {
  auth: {
    getSession(): Promise<Session | null>;
    login(email: string, password: string): Promise<Session>;
    logout(): Promise<void>;
    changePassword(current: string, next: string): Promise<void>;
    /** Creates the salon; always answers with a "check your email" message. */
    signUp(input: SignUpInput): Promise<EmailSent>;
    resendVerification(email: string): Promise<EmailSent>;
    /** Uses the emailed confirmation link and signs the owner in. */
    verifyEmail(token: string): Promise<Session>;
    /** Emails a reset link if the address has an account; the same answer either way. */
    forgotPassword(email: string): Promise<EmailSent>;
    /** Uses the emailed reset link: signs out every other session and signs in here. */
    resetPassword(token: string, password: string): Promise<Session>;
  };
  team: {
    get(): Promise<Team>;
    invite(input: InviteInput): Promise<Invitation>;
    resendInvitation(id: string): Promise<Invitation>;
    revokeInvitation(id: string): Promise<void>;
    setMemberActive(membershipId: string, active: boolean): Promise<void>;
  };
  invitations: {
    preview(token: string): Promise<InvitationPreview>;
    /** `name` is needed only for a new account. Signs the person in. */
    accept(token: string, input: { name?: string; password: string }): Promise<Session>;
  };
  business: {
    update(patch: Partial<Omit<Business, 'id' | 'plan'>>): Promise<Business>;
  };
  appointments: {
    list(query: AppointmentQuery): Promise<Appointment[]>;
    get(id: string): Promise<Appointment>;
    availability(query: AvailabilityQuery): Promise<Slot[]>;
    create(input: CreateAppointmentInput): Promise<Appointment>;
    reschedule(id: string, input: RescheduleInput): Promise<Appointment>;
    cancel(id: string, reason: string): Promise<Appointment>;
    setStatus(id: string, status: Extract<AppointmentStatus, 'CONFIRMED' | 'COMPLETED' | 'NO_SHOW'>): Promise<Appointment>;
  };
  customers: {
    list(query: { search?: string }): Promise<Customer[]>;
    get(id: string): Promise<Customer>;
    history(id: string): Promise<Appointment[]>;
    create(input: CustomerInput): Promise<Customer>;
    update(id: string, patch: Partial<CustomerInput>): Promise<Customer>;
  };
  staff: {
    list(): Promise<StaffMember[]>;
    create(input: StaffInput): Promise<StaffMember>;
    update(id: string, patch: Partial<StaffInput>): Promise<StaffMember>;
    setActive(id: string, active: boolean): Promise<StaffMember>;
  };
  services: {
    list(): Promise<Service[]>;
    create(input: ServiceInput): Promise<Service>;
    update(id: string, patch: Partial<ServiceInput>): Promise<Service>;
  };
  cancellations: {
    list(status?: CancellationRequestStatus): Promise<CancellationRequest[]>;
    approve(id: string): Promise<CancellationRequest>;
    retain(id: string, note: string): Promise<CancellationRequest>;
  };
  analytics: {
    get(range: { from: string; to: string }): Promise<Analytics>;
  };
  activity: {
    list(limit: number): Promise<Activity[]>;
  };
  notifications: {
    list(): Promise<AppNotification[]>;
    markAllRead(): Promise<void>;
  };
  receptionist: {
    get(): Promise<ReceptionistConfig>;
    update(config: ReceptionistConfig): Promise<ReceptionistConfig>;
    test(message: string): Promise<ReceptionistTestReply>;
    /** Creates a voice test call; the browser joins it with the returned LiveKit token. */
    startTestCall(): Promise<TestCall>;
    calls(): Promise<Call[]>;
    call(id: string): Promise<CallDetail>;
  };
  integrations: {
    list(): Promise<Integration[]>;
    connect(id: string): Promise<Integration>;
    disconnect(id: string): Promise<Integration>;
  };
  billing: {
    subscription(): Promise<Subscription>;
    plans(): Promise<Plans>;
    /** Newest first. */
    payments(): Promise<Payment[]>;
    /** Starts a Safepay card payment on the backend and returns the hosted checkout URL. */
    createCheckout(input: { plan: PaidPlan; method?: 'SAFEPAY_CARD' | 'SAFEPAY_RECURRING'; returnPath: string }): Promise<{ url: string }>;
    /** Legacy Stripe Customer Portal; no longer used by the app. */
    createPortal(returnPath: string): Promise<{ url: string }>;
    bankDetails(): Promise<BankDetails>;
    /** Reports a bank transfer; it stays PENDING_REVIEW until the VoxDesk team verifies it. */
    submitBankTransfer(input: BankTransferInput): Promise<Payment>;
  };
  me: {
    schedule(from: string, to: string): Promise<StaffSchedule>;
    profile(): Promise<StaffProfile>;
    updateProfile(patch: ProfilePatch): Promise<StaffProfile>;
  };
  /** Public forms. No session needed; the backend rate-limits them. */
  public: {
    contact(input: ContactInput): Promise<{ reference: string }>;
    dataRequest(input: DataRequestInput): Promise<{ reference: string }>;
  };
}
