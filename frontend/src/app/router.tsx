import { lazy, type ComponentType, type ReactNode } from 'react';
import { createBrowserRouter, Link, type RouteObject } from 'react-router';
import type { Role } from '../types/domain';
import { AppShell } from '../components/layout/AppShell';
import { IntroGate, RequireAuth, RequireRole } from '../features/auth/guards';
import { LoginPage } from '../features/auth/LoginPage';
import { PublicLayout } from '../features/legal/PublicLayout';

function page<M extends Record<string, unknown>>(load: () => Promise<M>, name: keyof M) {
  return lazy(async () => ({ default: (await load())[name] as ComponentType }));
}

const OwnerOverview = page(() => import('../features/overview/OwnerOverview'), 'OwnerOverview');
const ReceptionOverview = page(() => import('../features/overview/ReceptionOverview'), 'ReceptionOverview');
const StaffOverview = page(() => import('../features/staff-portal/StaffOverview'), 'StaffOverview');
const CalendarPage = page(() => import('../features/calendar/CalendarPage'), 'CalendarPage');
const StaffPage = page(() => import('../features/staff-management/StaffPage'), 'StaffPage');
const AnalyticsPage = page(() => import('../features/analytics/AnalyticsPage'), 'AnalyticsPage');
const ServicesPage = page(() => import('../features/services/ServicesPage'), 'ServicesPage');
const CustomersPage = page(() => import('../features/customers/CustomersPage'), 'CustomersPage');
const ReceptionistPage = page(() => import('../features/receptionist/ReceptionistPage'), 'ReceptionistPage');
const IntegrationsPage = page(() => import('../features/integrations/IntegrationsPage'), 'IntegrationsPage');
const SettingsPage = page(() => import('../features/settings/SettingsPage'), 'SettingsPage');
const BookingPage = page(() => import('../features/booking/BookingPage'), 'BookingPage');
const CancellationRequestsPage = page(() => import('../features/cancellations/CancellationRequestsPage'), 'CancellationRequestsPage');
const MySchedulePage = page(() => import('../features/staff-portal/MySchedulePage'), 'MySchedulePage');
const MyProfilePage = page(() => import('../features/staff-portal/MyProfilePage'), 'MyProfilePage');
const IntroPage = page(() => import('../features/intro/IntroPage'), 'IntroPage');
const PrivacyPage = page(() => import('../features/legal/PrivacyPage'), 'PrivacyPage');
const TermsPage = page(() => import('../features/legal/TermsPage'), 'TermsPage');
const RefundPage = page(() => import('../features/legal/RefundPage'), 'RefundPage');
const CookiePage = page(() => import('../features/legal/CookiePage'), 'CookiePage');
const ContactPage = page(() => import('../features/legal/ContactPage'), 'ContactPage');
const DataRequestPage = page(() => import('../features/legal/DataRequestPage'), 'DataRequestPage');
// Inside the condition, so builds without demo mode leave out this page and the mock API it imports.
const DemoStripePage = import.meta.env.VITE_USE_MOCKS === 'true' ? page(() => import('../features/billing/DemoStripePage'), 'DemoStripePage') : null;
const SignUpPage = page(() => import('../features/auth/SignUpPage'), 'SignUpPage');
const VerifyEmailPage = page(() => import('../features/auth/VerifyEmailPage'), 'VerifyEmailPage');
const AcceptInvitePage = page(() => import('../features/auth/AcceptInvitePage'), 'AcceptInvitePage');
const ForgotPasswordPage = page(() => import('../features/auth/ForgotPasswordPage'), 'ForgotPasswordPage');
const ResetPasswordPage = page(() => import('../features/auth/ResetPasswordPage'), 'ResetPasswordPage');

const AppointmentsModule = () => import('../features/appointments/AppointmentsPage');
const ManageAppointments = lazy(async () => {
  const { AppointmentsPage } = await AppointmentsModule();
  return { default: () => <AppointmentsPage mode="manage" /> };
});
const AppointmentHistory = lazy(async () => {
  const { AppointmentsPage } = await AppointmentsModule();
  return { default: () => <AppointmentsPage mode="history" /> };
});
const MyAppointments = lazy(async () => {
  const { AppointmentsPage } = await AppointmentsModule();
  return { default: () => <AppointmentsPage mode="mine" /> };
});

function NotFound() {
  return (
    <div className="flex flex-col items-start gap-3">
      <h1 className="type-heading-lg">Page not found</h1>
      <p className="text-ink-muted">The link may be old, or this page is not part of your dashboard.</p>
      <Link to="/">Go to your overview</Link>
    </div>
  );
}

function roleSection(path: string, role: Role, children: RouteObject[]): RouteObject {
  const guard = (el: ReactNode) => <RequireRole role={role}>{el}</RequireRole>;
  return { path, children: children.map((c) => ({ ...c, element: guard(c.element) })) };
}

export const router = createBrowserRouter([
  { index: true, element: <IntroGate><IntroPage /></IntroGate> },
  { path: '/login', element: <LoginPage /> },
  { path: '/signup', element: <SignUpPage /> },
  { path: '/verify-email/:token', element: <VerifyEmailPage /> },
  { path: '/invite/:token', element: <AcceptInvitePage /> },
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/reset-password/:token', element: <ResetPasswordPage /> },
  // Public: readable signed in or out.
  {
    element: <PublicLayout />,
    children: [
      { path: '/privacy', element: <PrivacyPage /> },
      { path: '/terms', element: <TermsPage /> },
      { path: '/refunds', element: <RefundPage /> },
      { path: '/cookies', element: <CookiePage /> },
      { path: '/contact', element: <ContactPage /> },
      { path: '/data-request', element: <DataRequestPage /> },
    ],
  },
  ...(DemoStripePage ? [{ path: '/demo-stripe', element: <DemoStripePage /> }] : []),
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      roleSection('owner', 'OWNER', [
        { index: true, element: <OwnerOverview /> },
        { path: 'appointments', element: <ManageAppointments /> },
        { path: 'calendar', element: <CalendarPage /> },
        { path: 'staff', element: <StaffPage /> },
        { path: 'analytics', element: <AnalyticsPage /> },
        { path: 'services', element: <ServicesPage /> },
        { path: 'customers', element: <CustomersPage /> },
        { path: 'receptionist', element: <ReceptionistPage /> },
        { path: 'integrations', element: <IntegrationsPage /> },
        { path: 'settings', element: <SettingsPage /> },
      ]),
      roleSection('reception', 'RECEPTIONIST', [
        { index: true, element: <ReceptionOverview /> },
        { path: 'appointments', element: <ManageAppointments /> },
        { path: 'book', element: <BookingPage /> },
        { path: 'cancellations', element: <CancellationRequestsPage /> },
        { path: 'history', element: <AppointmentHistory /> },
        { path: 'customers', element: <CustomersPage /> },
      ]),
      roleSection('staff', 'STAFF', [
        { index: true, element: <StaffOverview /> },
        { path: 'appointments', element: <MyAppointments /> },
        { path: 'schedule', element: <MySchedulePage /> },
        { path: 'customers', element: <CustomersPage /> },
        { path: 'profile', element: <MyProfilePage /> },
      ]),
      { path: '*', element: <NotFound /> },
    ],
  },
]);
