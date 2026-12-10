// Exercises the demo API (src/mocks) end to end: roles, tenant isolation,
// availability, idempotent bookings, cancellations and billing (bank transfer, Safepay card).
// Run with: pnpm check:mock
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const root = fileURLToPath(new URL('..', import.meta.url));

const store = new Map();
globalThis.sessionStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

const server = await createServer({ root, configFile: false, server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' });
const { mockApi: api, demoStripe } = await server.ssrLoadModule('/src/mocks/mockApi.ts');
const { createFormatter } = await server.ssrLoadModule('/src/lib/format.ts');
const time = await server.ssrLoadModule('/src/lib/time.ts');

let pass = 0, fail = 0;
const ok = (cond, msg) => { if (cond) { pass++; console.log('  ok  ', msg); } else { fail++; console.log('  FAIL', msg); } };
const code = async (p) => { try { await p; return 'NO_ERROR'; } catch (e) { return e.code ?? e.message; } };

const tz = 'Asia/Karachi';
const fmt = createFormatter({ timeZone: tz, currency: 'PKR', locale: 'en-PK', dateFormat: 'medium' });
console.log('format:', fmt.money(486500), '|', fmt.time('2026-11-17T10:30:00Z'), '|', fmt.date('2026-11-17T10:30:00Z'), '|', fmt.duration(135));
ok(fmt.money(1500).startsWith('Rs'), 'money uses Rs');
ok(fmt.time('2026-11-17T10:30:00Z') === '3:30 PM', '12-hour time in business zone');
ok(time.zonedToUtc('2026-11-17', '15:30', tz).toISOString() === '2026-11-17T10:30:00.000Z', 'zonedToUtc Karachi');

console.log('auth');
ok((await code(api.auth.login('sara@maisonstudio.pk', 'wrong'))) === 'UNAUTHENTICATED', 'wrong password rejected');
ok((await code(api.appointments.list({}))) === 'UNAUTHENTICATED', 'no session -> 401');

console.log('reception');
await api.auth.login('nida@maisonstudio.pk', 'demo1234');
ok((await code(api.analytics.get({ from: '2026-11-01', to: '2026-11-17' }))) === 'FORBIDDEN', 'reception cannot read analytics');
ok((await code(api.receptionist.get())) === 'FORBIDDEN', 'reception cannot read AI config');
ok((await code(api.billing.subscription())) === 'FORBIDDEN', 'reception cannot see billing');
ok((await code(api.staff.create({ name: 'x', title: 'x', phone: '03001234567', email: '', serviceIds: [], workingHours: [] }))) === 'FORBIDDEN', 'reception cannot add staff');
const all = await api.appointments.list({});
ok(all.length > 100 && all.every((a) => a.businessId === 'biz-maison'), `reception sees ${all.length} Maison appointments only`);
ok(all.some((a) => a.customerPhone), 'reception sees phone numbers');

const today = time.todayKey(tz);
const date = time.addDays(today, 2);
let slots = [];
let day = date;
for (let i = 0; i < 6 && !slots.length; i++) { day = time.addDays(date, i); slots = await api.appointments.availability({ serviceId: 'svc-cut', date: day }); }
ok(slots.length > 0, `availability returns ${slots.length} haircut slots on ${day}`);
const slot = slots[0];
const customers = await api.customers.list({ search: 'mahnoor' });
ok(customers.length === 1, 'customer search by name');
const key = 'test-key-1';
const [b1, b2] = await Promise.all([
  api.appointments.create({ customerId: customers[0].id, serviceId: 'svc-cut', staffId: slot.staffId, start: slot.start, idempotencyKey: key }),
  api.appointments.create({ customerId: customers[0].id, serviceId: 'svc-cut', staffId: slot.staffId, start: slot.start, idempotencyKey: key }).catch((e) => e),
]);
ok(b1.status === 'CONFIRMED', 'booking confirmed by API');
ok(b2.id === b1.id || b2.code === 'SLOT_UNAVAILABLE', 'same idempotency key does not create a second booking');
const dupCount = (await api.appointments.list({ staffId: slot.staffId })).filter((a) => a.start === slot.start && a.status !== 'CANCELLED').length;
ok(dupCount === 1, 'exactly one appointment in that slot');
ok((await code(api.appointments.create({ customerId: customers[0].id, serviceId: 'svc-cut', staffId: slot.staffId, start: slot.start, idempotencyKey: 'other' }))) === 'SLOT_UNAVAILABLE', 'second booking of same slot -> SLOT_UNAVAILABLE');
const after = await api.appointments.availability({ serviceId: 'svc-cut', date: day, staffId: slot.staffId });
ok(!after.some((s) => s.start === slot.start), 'booked slot no longer offered');
ok((await code(api.appointments.create({ customerId: customers[0].id, serviceId: 'svc-balayage', staffId: 'st-bilal', start: slot.start, idempotencyKey: 'k3' }))) === 'VALIDATION', 'staff who does not offer a service cannot be booked for it');

const moveTo = after.find((s) => s.start > slot.start);
const moved = await api.appointments.reschedule(b1.id, { start: moveTo.start, staffId: moveTo.staffId, idempotencyKey: 'r1' });
ok(moved.start === moveTo.start, 'reschedule moves the booking');
const freed = await api.appointments.availability({ serviceId: 'svc-cut', date: day, staffId: slot.staffId });
ok(freed.some((s) => s.start === slot.start), 'old slot is free again after reschedule');
const cancelled = await api.appointments.cancel(b1.id, 'test');
ok(cancelled.status === 'CANCELLED', 'cancel works');
ok((await code(api.appointments.cancel(b1.id, 'again'))) === 'CONFLICT', 'cannot cancel twice');

const open = await api.cancellations.list('OPEN');
ok(open.length === 2, `${open.length} open cancellation requests`);
const kept = await api.cancellations.retain(open[0].id, 'agreed');
ok(kept.status === 'RETAINED' && !kept.appointment.cancelRequested, 'retain keeps the booking');
const approved = await api.cancellations.approve(open[1].id);
ok(approved.status === 'APPROVED' && approved.appointment.status === 'CANCELLED', 'approve cancels the booking');
ok((await code(api.cancellations.approve(open[1].id))) === 'CONFLICT', 'request cannot be handled twice');

console.log('staff');
await api.auth.logout();
await api.auth.login('ayesha@maisonstudio.pk', 'demo1234');
const mine = await api.appointments.list({});
ok(mine.length > 0 && mine.every((a) => a.staffId === 'st-ayesha'), `staff sees only own ${mine.length} appointments`);
ok(mine.every((a) => a.customerPhone === undefined && a.price === undefined), 'staff gets no phone numbers or prices');
const myCustomers = await api.customers.list({});
ok(myCustomers.every((c) => c.phone === undefined), 'staff customers have no contact details');
const otherApptId = all.find((a) => a.staffId !== 'st-ayesha').id;
ok((await code(api.appointments.get(otherApptId))) === 'NOT_FOUND', 'staff cannot open another staff member’s appointment');
ok((await code(api.staff.list())) === 'FORBIDDEN', 'staff cannot list staff');
ok((await code(api.appointments.availability({ serviceId: 'svc-cut', date: day }))) === 'FORBIDDEN', 'staff cannot book');
const sched = await api.me.schedule(today, time.addDays(today, 6));
ok(sched.days.length === 7 && sched.appointments.every((a) => a.staffId === 'st-ayesha'), 'staff schedule is own week');
ok((await code(api.me.updateProfile({ email: 'BILAL@maisonstudio.pk' }))) === 'CONFLICT', 'cannot take another user’s login email');

console.log('owner');
await api.auth.logout();
await api.auth.login('sara@maisonstudio.pk', 'demo1234');
const a = await api.analytics.get({ from: time.startOfMonth(today), to: today });
console.log(`  analytics: ${a.appointments} appts, revenue ${fmt.money(a.revenue)}, cancel rate ${fmt.percent(a.cancellationRate)}`);
ok(a.daily.length > 0 && a.staff.length === 4, 'analytics has daily and staff breakdown');
ok((await api.billing.createCheckout({ plan: 'PRO', returnPath: '/owner/settings' })).url.startsWith('/demo-stripe?'), 'Pro owner can renew early by card');
const test = await api.receptionist.test('I want to book a haircut tomorrow');
ok(test.intent === 'BOOK', 'receptionist test detects booking intent');
const svcBase = { description: '', durationMin: 30, price: 1, staffIds: [], active: true };
ok((await code(api.services.create({ ...svcBase, name: ' haircut ' }))) === 'CONFLICT', 'service names are unique per business, ignoring case');
const color = (await api.services.list()).find((s) => s.id !== 'svc-cut');
ok((await code(api.services.update(color.id, { name: 'HAIRCUT' }))) === 'CONFLICT', 'cannot rename a service onto another’s name');
ok((await code(api.services.update('svc-cut', { name: 'Haircut' }))) === 'NO_ERROR', 'a service can keep its own name');
const { newUuid } = await server.ssrLoadModule('/src/lib/id.ts');
const uuidV4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
ok(uuidV4.test(newUuid()), 'browser-made ids (FAQs, idempotency keys) are UUIDs the backend accepts');

console.log('free plan, other tenant');
await api.auth.logout();
await api.auth.login('omar@urbancuts.pk', 'demo1234');
ok((await code(api.services.create({ name: 'x', description: '', durationMin: 30, price: 1, staffIds: [], active: true }))) === 'PLAN_REQUIRED', 'Free plan cannot manage services');
const urban = await api.appointments.list({});
ok(urban.every((x) => x.businessId === 'biz-urban'), `tenant isolation: Urban Cuts sees ${urban.length} of its own only`);
ok((await code(api.appointments.get(all[0].id))) === 'NOT_FOUND', 'cannot open another business’s appointment');

console.log('billing (demo): plans, minutes, bank transfer, then card');
const before = await api.billing.subscription();
ok(before.plan === 'FREE' && !before.pendingPayment, 'Free owner starts with no subscription');
ok(before.minutes.remaining === 10 && before.minutes.extraLeft === 10 && !before.minutes.messageOnly, 'Free owner has the 10 trial minutes');
const plans = await api.billing.plans();
ok(plans.plans.map((p) => `${p.plan}:${p.minutes}:${p.price}`).join() === 'STARTER:300:6999,PRO:500:10999,PROFESSIONAL:1000:19999' && plans.extraMinutePrice === 25,
  'plans and prices match the backend');
ok((await code(api.billing.createCheckout({ plan: 'PRO', method: 'SAFEPAY_RECURRING', returnPath: '/owner/settings' }))) === 'SERVER', 'auto-renew not offered yet');
const bank = await api.billing.bankDetails();
ok(bank.reference.startsWith('VDX-') && bank.amount === undefined, 'bank details show a reference code; the amount depends on what is bought');
const transferIn = { purpose: 'PLAN', plan: 'STARTER', transactionReference: 'demo ref 001', paidOn: today, payerName: 'Omar', payerBank: 'HBL' };
ok((await code(api.billing.submitBankTransfer({ ...transferIn, purpose: 'MINUTES', plan: undefined, minutes: 10 }))) === 'VALIDATION', 'too few extra minutes rejected');
ok((await code(api.billing.submitBankTransfer({ ...transferIn, transactionReference: '!' }))) === 'VALIDATION', 'bad reference rejected');
const submitted = await api.billing.submitBankTransfer(transferIn);
ok(submitted.status === 'PENDING_REVIEW' && submitted.transactionReference === 'DEMOREF001' && submitted.amount === 6999 && submitted.plan === 'STARTER', 'Starter transfer recorded as under review');
const underReview = await api.billing.subscription();
ok(underReview.plan === 'FREE' && underReview.pendingPayment?.id === submitted.id, 'submitting a transfer does not grant a plan');
ok((await code(api.billing.submitBankTransfer({ ...transferIn, transactionReference: 'OTHER-002' }))) === 'CONFLICT', 'one transfer under review at a time');
await new Promise((r) => setTimeout(r, 8500));
const afterReview = await api.billing.subscription();
ok(afterReview.plan === 'STARTER' && afterReview.method === 'BANK_TRANSFER' && !afterReview.pendingPayment, 'Starter once the transfer is verified');
ok(afterReview.minutes.included === 300 && afterReview.minutes.remaining === 310, 'Starter adds 300 plan minutes to the trial minutes');
ok((await code(api.services.create({ name: 'Fade', description: '', durationMin: 30, price: 1000, staffIds: [], active: true }))) === 'NO_ERROR', 'services unlock on any paid plan');
const extra = await api.billing.submitBankTransfer({ purpose: 'MINUTES', minutes: 120, transactionReference: 'demo ref 002', paidOn: today, payerName: 'Omar', payerBank: 'HBL' });
ok(extra.amount === 3000 && extra.minutes === 120, '120 extra minutes cost Rs 3,000');
await new Promise((r) => setTimeout(r, 8500));
const afterMinutes = await api.billing.subscription();
ok(afterMinutes.plan === 'STARTER' && afterMinutes.minutes.extraLeft === 130, 'extra minutes are added without changing the plan');

const { url } = await api.billing.createCheckout({ plan: 'PROFESSIONAL', returnPath: '/owner/settings' });
ok(url.startsWith('/demo-stripe?') && url.includes('mode=checkout'), 'card renewal returns a hosted page URL');
await demoStripe.pay(new URLSearchParams(url.split('?')[1]).get('session'));
ok((await api.billing.subscription()).currentPeriodEnd === afterReview.currentPeriodEnd, 'period does not change at redirect time, only after the webhook');
await new Promise((r) => setTimeout(r, 3000));
const afterPay = await api.billing.subscription();
ok(new Date(afterPay.currentPeriodEnd) > new Date(afterReview.currentPeriodEnd) && afterPay.method === 'SAFEPAY_CARD', 'early card payment adds a month to the end');
ok(afterPay.plan === 'STARTER' && afterPay.nextPlan === 'PROFESSIONAL', 'a different plan starts when the current month ends');
const history = await api.billing.payments();
ok(history.length === 3 && history.every((p) => p.status === 'SUCCEEDED'), 'payment history lists all three payments');

console.log('sign-up and team invitations (demo)');
await api.auth.logout();
ok((await code(api.auth.signUp({ businessName: 'Glow', name: 'Hira', email: 'bad', password: 'short' }))) === 'VALIDATION', 'sign-up validates input');
const signed = await api.auth.signUp({ businessName: 'Glow Studio', name: 'Hira Shah', email: 'hira@glow.pk', password: 'glow-pass-1' });
ok(signed.demoLink?.startsWith('/verify-email/'), 'sign-up returns a confirmation link (demo)');
ok((await code(api.auth.login('hira@glow.pk', 'glow-pass-1'))) === 'EMAIL_NOT_VERIFIED', 'cannot sign in before confirming the email');
const again = await api.auth.signUp({ businessName: 'Copy', name: 'X', email: 'sara@maisonstudio.pk', password: 'whatever-1' });
ok(again.message === signed.message && !again.demoLink, 'registered email gets the same answer and no link');
const verifyToken = signed.demoLink.split('/').pop();
const owner = await api.auth.verifyEmail(verifyToken);
ok(owner.user.role === 'OWNER' && owner.business.name === 'Glow Studio' && owner.business.plan === 'FREE', 'confirmation link signs the new owner in');
ok((await code(api.auth.verifyEmail(verifyToken))) === 'INVALID_LINK', 'confirmation link works once');

const desk = await api.team.invite({ email: 'desk@glow.pk', role: 'RECEPTIONIST', name: 'Zara' });
ok(desk.demoLink?.startsWith('/invite/') && desk.role === 'RECEPTIONIST', 'owner invites a receptionist by email');
ok((await code(api.team.invite({ email: 'hira@glow.pk', role: 'RECEPTIONIST' }))) === 'CONFLICT', 'cannot invite someone already on the team');
const glowStaff = await api.staff.create({ name: 'Mehak', title: 'Stylist', phone: '0300 000 0000', email: 'mehak@glow.pk', serviceIds: [], workingHours: owner.business.workingHours });
ok(glowStaff.login === 'NONE', 'new staff member starts without a login');
const staffInvite = await api.team.invite({ email: 'mehak@glow.pk', role: 'STAFF', staffId: glowStaff.id });
ok((await api.staff.list()).find((s) => s.id === glowStaff.id).login === 'INVITED', 'staff shows as invited');
ok((await api.team.get()).invitations.length === 2, 'team lists open invitations');

await api.auth.logout();
const deskToken = desk.demoLink.split('/').pop();
const preview = await api.invitations.preview(deskToken);
ok(preview.businessName === 'Glow Studio' && preview.role === 'RECEPTIONIST' && !preview.hasAccount, 'invitation preview shows salon and role');
const deskSession = await api.invitations.accept(deskToken, { name: 'Zara Ali', password: 'desk-pass-1' });
ok(deskSession.user.role === 'RECEPTIONIST' && deskSession.business.name === 'Glow Studio', 'accepting signs the receptionist in');
ok((await code(api.invitations.preview(deskToken))) === 'INVALID_LINK', 'invitation link works once');
await api.auth.logout();
const staffSession = await api.invitations.accept(staffInvite.demoLink.split('/').pop(), { password: 'staff-pass-1' });
ok(staffSession.user.role === 'STAFF' && staffSession.user.staffId === glowStaff.id, 'staff invitation links the staff profile');

await api.auth.logout();
await api.auth.login('hira@glow.pk', 'glow-pass-1');
const zara = (await api.team.get()).members.find((m) => m.email === 'desk@glow.pk');
await api.team.setMemberActive(zara.id, false);
await api.auth.logout();
ok((await code(api.auth.login('desk@glow.pk', 'desk-pass-1'))) === 'FORBIDDEN', 'removed member cannot sign in');

console.log('forgot password (demo)');
const unknown = await api.auth.forgotPassword('nobody@nowhere.pk');
const known = await api.auth.forgotPassword('hira@glow.pk');
ok(unknown.message === known.message && !unknown.demoLink && known.demoLink?.startsWith('/reset-password/'), 'same answer for unknown emails; link only for real ones');
const resetToken = known.demoLink.split('/').pop();
ok((await code(api.auth.resetPassword(resetToken, 'short'))) === 'VALIDATION', 'short new password rejected');
const resetSession = await api.auth.resetPassword(resetToken, 'glow-new-pass-2');
ok(resetSession.user.email === 'hira@glow.pk', 'reset signs the owner in');
ok((await code(api.auth.resetPassword(resetToken, 'glow-new-pass-3'))) === 'INVALID_LINK', 'reset link works once');
await api.auth.logout();
ok((await code(api.auth.login('hira@glow.pk', 'glow-pass-1'))) === 'UNAUTHENTICATED', 'old password no longer works');
ok((await api.auth.login('hira@glow.pk', 'glow-new-pass-2')).user.role === 'OWNER', 'new password works');

console.log('ai receptionist calls (demo)');
ok((await code(api.receptionist.startTestCall())) === 'SERVER', 'voice test calls explain they need the real server');
const demoCalls = await api.receptionist.calls();
ok(demoCalls.length === 1 && demoCalls[0].outcome === 'BOOKED' && !('transcript' in demoCalls[0]), 'recent calls list (no transcript in the list)');
ok((await api.receptionist.call(demoCalls[0].id)).transcript.length > 0, 'call detail has the transcript');

console.log('customer edits');
await api.auth.logout();
await api.auth.login('nida@maisonstudio.pk', 'demo1234');
const person = await api.customers.create({ name: 'Clear Me', phone: '0300 5550001', email: 'clear@me.pk', notes: 'old' });
const partial = await api.customers.update(person.id, { name: 'Clear Me 2', email: undefined });
ok(partial.email === 'clear@me.pk' && partial.notes === 'old', 'fields left out of an update are kept');
const cleared = await api.customers.update(person.id, { email: '', notes: '' });
ok(cleared.email === undefined && cleared.notes === undefined, 'empty email and notes clear the saved values');
const person2 = await api.customers.create({ name: 'Other', phone: '0300 5550002' });
ok((await code(api.customers.update(person2.id, { phone: '0300-5550001' }))) === 'CONFLICT', 'cannot change a phone to another customer’s number');

console.log('public forms');
await api.auth.logout();
const msg = { name: 'Ali', email: 'ali@example.com', topic: 'QUESTION', message: 'Hello, a question about plans.', adult: true, consent: true };
ok((await api.public.contact(msg)).reference.startsWith('MSG-'), 'contact form works without a session');
ok((await code(api.public.contact({ ...msg, consent: false }))) === 'VALIDATION', 'contact form refused without consent');
ok((await code(api.public.contact({ ...msg, adult: false }))) === 'VALIDATION', 'contact form refused without the 18+ confirmation');
ok((await code(api.public.contact({ ...msg, email: 'nope' }))) === 'VALIDATION', 'contact form checks the email');
const dr = { kind: 'DELETE', role: 'SALON_CUSTOMER', name: 'Ali', email: 'ali@example.com', consent: true };
ok((await api.public.dataRequest(dr)).reference.startsWith('DR-'), 'data request works without a session');
ok((await code(api.public.dataRequest({ ...dr, consent: false }))) === 'VALIDATION', 'data request refused without consent');

console.log('http client');
globalThis.window = { location: { origin: 'http://localhost' } };
const { httpApi } = await server.ssrLoadModule('/src/api/http.ts');
const { onUnauthenticated } = await server.ssrLoadModule('/src/api/session.ts');
const { isUncertain } = await server.ssrLoadModule('/src/api/errors.ts');
const realFetch = globalThis.fetch;
let reply = () => new Response('{}'), sent, signals = 0;
globalThis.fetch = async (url, init) => { sent = { url: String(url), ...init }; return reply(); };
onUnauthenticated(() => signals++);
await httpApi.customers.update('c1', { name: 'A', phone: '1', email: '', notes: '' });
ok(JSON.parse(sent.body).email === '' && JSON.parse(sent.body).notes === '', 'cleared fields are sent to the server');
reply = () => new Response('{}', { status: 401 });
ok((await httpApi.auth.getSession()) === null && signals === 0, 'session check 401 means signed out, not expired');
ok((await code(httpApi.auth.login('a', 'b'))) === 'UNAUTHENTICATED' && signals === 0, 'wrong password is not an expired session');
ok((await code(httpApi.appointments.list({}))) === 'UNAUTHENTICATED' && signals === 1, '401 on other calls signals an expired session');
ok((await code(httpApi.auth.logout())) === 'NO_ERROR', 'signing out of an ended session succeeds');
const failure = async (p) => { try { await p; } catch (e) { return e; } };
reply = () => { throw new TypeError('offline'); };
ok(isUncertain(await failure(httpApi.appointments.list({}))), 'a dropped connection leaves the result uncertain');
reply = () => new Response('', { status: 502 });
ok(isUncertain(await failure(httpApi.appointments.list({}))), 'a server failure leaves the result uncertain');
reply = () => new Response('{"code":"VALIDATION"}', { status: 422 });
ok(!isUncertain(await failure(httpApi.appointments.list({}))), 'a rejected request is certain');
reply = () => new Response('{"reference":"MSG-1"}');
await httpApi.public.dataRequest({ kind: 'ACCESS', role: 'STAFF', name: 'A', email: 'a@b.co', consent: true });
ok(sent.url.endsWith('/api/public/data-requests') && sent.method === 'POST' && !('phone' in JSON.parse(sent.body)), 'data request posts only the fields given');
globalThis.fetch = realFetch;

console.log(`\n${pass} passed, ${fail} failed`);
await server.close();
process.exit(fail ? 1 : 0);
