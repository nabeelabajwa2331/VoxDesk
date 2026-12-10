import { useEffect, useRef, useState } from 'react';
import type { Room } from 'livekit-client';
import { api, errorMessage, USING_MOCKS } from '../../api';
import { invalidate, useQuery } from '../../lib/query';
import type { CallDetail, CallOutcome } from '../../types/domain';
import { useFormat } from '../auth/AuthProvider';
import { Card, CardHeader } from '../../components/ui/Card';
import { AiPill, Badge, type BadgeTone } from '../../components/ui/Badge';
import { Button, ButtonLink } from '../../components/ui/Button';
import { Banner, Loading, Spinner } from '../../components/ui/States';
import { Phone, PhoneOff } from '../../components/icons';

type AgentState = 'connecting' | 'initializing' | 'idle' | 'listening' | 'thinking' | 'speaking';
interface Line {
  id: string;
  who: 'you' | 'agent';
  text: string;
}

const STATE_LABEL: Record<AgentState, string> = {
  connecting: 'Connecting…',
  initializing: 'Starting the receptionist…',
  idle: 'Ready',
  listening: 'Listening…',
  thinking: 'Thinking…',
  speaking: 'Speaking…',
};

/**
 * Talk to the AI receptionist from the browser. The backend creates a LiveKit room and a
 * join token for this one call; the voice agent joins the same room. The microphone is
 * only used while the call is on.
 */
export function VoiceCallCard() {
  const [room, setRoom] = useState<Room | null>(null);
  const [state, setState] = useState<AgentState>('connecting');
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState<unknown>(undefined);
  const [starting, setStarting] = useState(false);
  const [messageOnly, setMessageOnly] = useState(false);
  const roomRef = useRef<Room | null>(null);
  // Test calls use the salon's AI minutes like real calls (owners only reach this page).
  const billing = useQuery(['billing'], () => (USING_MOCKS ? Promise.resolve(undefined) : api.billing.subscription()), []);
  const minutes = billing.data?.minutes;
  const audioHost = useRef<HTMLDivElement>(null);

  useEffect(() => () => void roomRef.current?.disconnect(), []); // leave the call if the page closes

  async function start() {
    setStarting(true);
    setError(undefined);
    setLines([]);
    setState('connecting');
    try {
      const call = await api.receptionist.startTestCall();
      setMessageOnly(!!call.messageOnly);
      const { Room, RoomEvent, Track } = await import('livekit-client'); // loaded only when a call starts
      const r = new Room({ adaptiveStream: true, dynacast: true });
      roomRef.current = r;

      r.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio) audioHost.current?.appendChild(track.attach());
      });
      r.on(RoomEvent.ParticipantAttributesChanged, (changed) => {
        const s = changed['lk.agent.state'] as AgentState | undefined;
        if (s) setState(s);
      });
      r.on(RoomEvent.Disconnected, () => {
        setRoom(null);
        roomRef.current = null;
        if (audioHost.current) audioHost.current.innerHTML = '';
        invalidate('calls'); // the agent saves (and charges) the call when it ends
        setTimeout(() => invalidate('calls', 'billing'), 3000);
      });
      // Live transcript: one text stream per spoken segment, for both sides.
      r.registerTextStreamHandler('lk.transcription', async (reader) => {
        const attrs = reader.info.attributes ?? {};
        const id = attrs['lk.segment_id'] ?? reader.info.id;
        const mine = r.localParticipant.getTrackPublication(Track.Source.Microphone)?.trackSid;
        const who: Line['who'] = mine && attrs['lk.transcribed_track_id'] === mine ? 'you' : 'agent';
        let text = '';
        for await (const chunk of reader) {
          text += chunk;
          const current = text;
          setLines((ls) => (ls.some((l) => l.id === id) ? ls.map((l) => (l.id === id ? { ...l, text: current } : l)) : [...ls, { id, who, text: current }]));
        }
      });

      await r.connect(call.url, call.token);
      await r.localParticipant.setMicrophoneEnabled(true);
      await r.startAudio();
      setState('initializing');
      setRoom(r);
    } catch (err) {
      setError(err);
      await roomRef.current?.disconnect();
      roomRef.current = null;
    } finally {
      setStarting(false);
    }
  }

  async function end() {
    await roomRef.current?.disconnect();
  }

  return (
    <Card className="self-start">
      <CardHeader
        title="Talk to your receptionist"
        description="Speak to the AI in Urdu or English, just like a caller. Works even before you switch it on. Bookings it makes are real."
      />
      <div className="flex flex-col gap-4 px-6 pb-6">
        {error !== undefined && <Banner tone="danger">{errorMessage(error)}</Banner>}
        {room ? (
          <>
            {messageOnly && (
              <Banner tone="warning">Out of minutes: the AI will only take a message, and the call ends after about a minute.</Banner>
            )}
            <p className="flex items-center gap-2 font-semibold" aria-live="polite">
              {state === 'listening' ? <span className="size-2.5 rounded-full bg-success-fg" aria-hidden="true" /> : <Spinner size={16} />}
              {STATE_LABEL[state]}
            </p>
            <ol className="flex max-h-80 flex-col gap-2 overflow-y-auto" aria-live="polite">
              {lines.map((l) => (
                <li key={l.id} className={l.who === 'you' ? 'self-end rounded-lg bg-surface px-3 py-2' : 'flex flex-col gap-1 rounded-lg border border-line px-3 py-2'}>
                  {l.who === 'agent' && <AiPill className="self-start" />}
                  <span dir="auto">{l.text}</span>
                </li>
              ))}
            </ol>
            <Button variant="danger" icon={<PhoneOff size={18} strokeWidth={1.75} aria-hidden="true" />} onClick={end} className="self-start">
              End call
            </Button>
          </>
        ) : (
          <>
            <p className="type-body-sm text-ink-muted">
              {USING_MOCKS
                ? 'Voice calls need the real VoxDesk server, so they are off in this demo. Use the text test below.'
                : 'Your browser will ask to use the microphone. Try: “Kal shaam haircut ka time hai?”'}
            </p>
            {minutes && (
              <p className="m-0 type-body-sm">
                <span className="font-semibold">{minutes.remaining.toLocaleString('en-PK')} AI minutes left.</span>{' '}
                <span className="text-ink-muted">Test calls use them too.</span>
              </p>
            )}
            {minutes?.messageOnly && (
              <Banner tone="warning">
                <span className="flex flex-col gap-2">
                  You&apos;re out of AI minutes, so the receptionist only takes messages and keeps calls to about a minute.
                  <ButtonLink to="/owner/settings#billing" size="sm" className="self-start">
                    Buy minutes or choose a plan
                  </ButtonLink>
                </span>
              </Banner>
            )}
            <Button
              variant="primary"
              icon={<Phone size={18} strokeWidth={1.75} aria-hidden="true" />}
              loading={starting}
              onClick={start}
              className="self-start"
            >
              Start test call
            </Button>
          </>
        )}
        <div ref={audioHost} hidden />
      </div>
    </Card>
  );
}

const OUTCOME: Record<CallOutcome, { label: string; tone: BadgeTone }> = {
  IN_PROGRESS: { label: 'In progress', tone: 'warning' },
  BOOKED: { label: 'Booked', tone: 'success' },
  CANCEL_REQUESTED: { label: 'Cancel requested', tone: 'warning' },
  CANCELLED: { label: 'Cancelled', tone: 'neutral' },
  MESSAGE: { label: 'Message', tone: 'neutral' },
  TRANSFER_REQUESTED: { label: 'Wants a call back', tone: 'warning' },
  INFO: { label: 'Answered', tone: 'success' },
  ABANDONED: { label: 'No conversation', tone: 'neutral' },
};

const duration = (s?: number) => (s === undefined ? '' : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`);

/** The receptionist's latest calls, with the transcript on demand. */
export function RecentCallsCard() {
  const fmt = useFormat();
  const q = useQuery(['calls'], () => api.receptionist.calls(), []);
  const [open, setOpen] = useState<string | null>(null);

  return (
    <Card className="self-start">
      <CardHeader title="Recent calls" description="What the receptionist handled. Test calls are marked." />
      <div className="flex flex-col px-6 pb-6">
        {q.error && !q.data ? (
          <Banner tone="danger">{errorMessage(q.error)}</Banner>
        ) : !q.data ? (
          <Loading rows={2} />
        ) : q.data.length === 0 ? (
          <p className="type-body-sm text-ink-muted">No calls yet. Start a test call to see one here.</p>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {q.data.map((c) => (
              <li key={c.id} className="border-t border-line py-3 first:border-t-0">
                <button type="button" className="flex w-full flex-wrap items-start justify-between gap-2 text-left" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? null : c.id)}>
                  <span className="min-w-0">
                    <span className="block">{c.summary ?? (c.callerName ? `Call from ${c.callerName}` : 'Call')}</span>
                    <span className="block type-body-sm text-ink-muted">
                      {fmt.dateTime(c.createdAt)}
                      {c.durationSeconds !== undefined && ` · ${duration(c.durationSeconds)}`}
                      {c.mode === 'BROWSER_TEST' && ' · test call'}
                    </span>
                  </span>
                  <Badge tone={OUTCOME[c.outcome].tone}>{OUTCOME[c.outcome].label}</Badge>
                </button>
                {open === c.id && <Transcript id={c.id} />}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

function Transcript({ id }: { id: string }) {
  const q = useQuery(['calls'], () => api.receptionist.call(id), [id]);
  if (q.error && !q.data) return <Banner tone="danger">{errorMessage(q.error)}</Banner>;
  if (!q.data) return <Loading rows={2} />;
  const call: CallDetail = q.data;
  if (!call.transcript.length) return <p className="mt-2 type-body-sm text-ink-muted">No transcript was saved for this call.</p>;
  return (
    <ol className="mt-3 flex flex-col gap-2">
      {call.transcript.map((t, i) => (
        <li key={i} className={t.role === 'caller' ? 'self-end rounded-lg bg-surface px-3 py-2' : 'flex flex-col gap-1 rounded-lg border border-line px-3 py-2'}>
          {t.role !== 'caller' && <AiPill className="self-start" />}
          <span dir="auto">{t.text}</span>
        </li>
      ))}
    </ol>
  );
}
