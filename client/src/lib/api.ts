import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';
import { fetch } from 'expo/fetch';

function baseUrl() {
  if (process.env.EXPO_PUBLIC_API_URL) return process.env.EXPO_PUBLIC_API_URL.replace(/\/$/, '');
  // In development the API runs on the same machine as Metro, so phones can reach it by that host.
  const host = Constants.expoConfig?.hostUri?.split(':')[0];
  return `http://${host ?? 'localhost'}:8000`;
}
const BASE = baseUrl();

export type Lang = 'en' | 'hi' | 'ta';
export type Place = { label: string; lat: number; lon: number };
export type Severity = 'Extreme' | 'Severe' | 'Moderate' | 'Minor' | 'Unknown';

export type Current = {
  time: string;
  temp_c: number;
  feels_like_c: number;
  humidity_pct: number;
  rain_mm: number;
  wind_kmh: number;
  code: number;
};
export type Hour = { time: string; temp_c: number; rain_mm: number; rain_chance_pct: number | null; code: number };
export type Day = {
  time: string;
  max_c: number;
  min_c: number;
  rain_mm: number;
  rain_chance_pct: number | null;
  code: number;
};
export type Weather = {
  source: string;
  fetched_at: string;
  stale: boolean;
  district: string | null;
  state: string | null;
  current: Current;
  hourly: Hour[];
  daily: Day[];
};
export type Alert = {
  id: string;
  event: string;
  severity: Severity;
  headline: string;
  instruction: string;
  lang: string;
  issuer: string;
  area: string;
  sent_at: string;
  expires_at: string;
  status: string;
};
export type AlertDetail = Alert & {
  texts: Record<string, { headline: string; instruction: string }>;
  districts: string[];
};
export type AlertList = { alerts: Alert[]; feed: { last_checked: string | null; delayed: boolean } };
export type FoundPlace = { name: string; district: string | null; state: string | null; lat: number; lon: number };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request(path: string, init?: { method?: string; body?: unknown; headers?: Record<string, string>; signal?: AbortSignal; timeout?: number }) {
  const control = new AbortController();
  const timer = setTimeout(() => control.abort(), init?.timeout ?? 15000);
  init?.signal?.addEventListener('abort', () => control.abort());
  try {
    const r = await fetch(BASE + path, {
      method: init?.method ?? 'GET',
      headers: { ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...init?.headers },
      body: init?.body ? JSON.stringify(init.body) : undefined,
      signal: control.signal,
    });
    if (!r.ok) {
      const detail = await r.json().then((b) => b?.detail, () => null);
      throw new ApiError(r.status, typeof detail === 'string' ? detail : `HTTP ${r.status}`);
    }
    return r;
  } finally {
    clearTimeout(timer);
  }
}

/** Falls back to the last saved copy when the network fails, flagged so the UI can say so. */
async function withOffline<T extends object>(key: string, load: () => Promise<T>): Promise<T & { offline?: boolean }> {
  try {
    const v: T = await load();
    AsyncStorage.setItem(key, JSON.stringify(v)).catch(() => {});
    return v;
  } catch (e) {
    const saved = await AsyncStorage.getItem(key).catch(() => null);
    if (saved) return { ...JSON.parse(saved), offline: true };
    throw e;
  }
}

const at = (p: Place) => `lat=${p.lat.toFixed(3)}&lon=${p.lon.toFixed(3)}`;

export const getWeather = (p: Place) =>
  withOffline<Weather>(`wx:${at(p)}`, async () => (await request(`/v1/weather?${at(p)}`)).json());

export const getAlerts = (p: Place | null, lang: Lang) =>
  withOffline<AlertList>(`alerts:${p ? at(p) : 'all'}:${lang}`, async () =>
    (await request(`/v1/alerts?lang=${lang}${p ? `&${at(p)}` : ''}`)).json(),
  );

export const getAlert = async (id: string, lang: Lang): Promise<AlertDetail> =>
  (await request(`/v1/alerts/${encodeURIComponent(id)}?lang=${lang}`)).json();

export const searchPlaces = async (q: string, lang: Lang, signal?: AbortSignal): Promise<FoundPlace[]> =>
  (await request(`/v1/locations/search?q=${encodeURIComponent(q)}&lang=${lang}`, { signal })).json();

export type DeviceBody = {
  push_token: string | null;
  lang: Lang;
  min_severity: Exclude<Severity, 'Unknown'>;
  quiet_start: number | null;
  quiet_end: number | null;
  places: Place[];
};
export type DeviceKey = { id: string; secret: string };

export const registerDevice = async (body: DeviceBody): Promise<DeviceKey> =>
  (await request('/v1/devices', { method: 'POST', body })).json();
export const updateDevice = (k: DeviceKey, body: DeviceBody) =>
  request(`/v1/devices/${k.id}`, { method: 'PUT', body, headers: { 'X-Device-Secret': k.secret } });
export const deleteDevice = (k: DeviceKey) =>
  request(`/v1/devices/${k.id}`, { method: 'DELETE', headers: { 'X-Device-Secret': k.secret } });

export type Card =
  | ({ type: 'current'; place: string; stale: boolean } & Current)
  | { type: 'daily'; place: string; stale: boolean; days: Day[] }
  | { type: 'climate'; place: string; month: number; years: { year: number; total_rain_mm: number; avg_max_c: number }[] }
  | { type: 'aviation'; icao: string; metar: string | null; taf: string | null };
export type Source = { name: string; at: string | null; note: string };
export type ChatEvent =
  | { event: 'alert'; data: { alerts: Alert[]; feed?: AlertList['feed'] } }
  | { event: 'status'; data: { tools: string[] } }
  | { event: 'card'; data: Card }
  | { event: 'token' | 'replace'; data: { text: string } }
  | { event: 'sources'; data: { items: Source[] } }
  | { event: 'done'; data: { text: string; fallback: boolean } }
  | { event: 'error'; data: { message: string } };

export type SavedTurn = { question: string; answer: string; at: string; fallback: boolean };

const conversationHeader = (token: string) => ({ 'X-Conversation': token });
export const startConversation = async (): Promise<string> =>
  (await (await request('/v1/conversations', { method: 'POST' })).json()).token;
export const readConversation = async (token: string): Promise<SavedTurn[]> =>
  (await (await request('/v1/conversations/current', { headers: conversationHeader(token) })).json()).turns;
export const deleteConversation = (token: string) =>
  request('/v1/conversations/current', { method: 'DELETE', headers: conversationHeader(token) });

export async function* chat(
  body: { message: string; history: { role: 'user' | 'assistant'; content: string }[]; lang: Lang; place: Place | null },
  signal: AbortSignal,
  conversation: string | null,
): AsyncGenerator<ChatEvent> {
  const r = await request('/v1/chat', {
    method: 'POST',
    body,
    signal,
    timeout: 120000,
    headers: conversation ? conversationHeader(conversation) : undefined,
  });
  if (!r.body) throw new Error('No response stream');
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });
      let end;
      while ((end = buffer.indexOf('\n\n')) >= 0) {
        const [head, ...rest] = buffer.slice(0, end).split('\n');
        buffer = buffer.slice(end + 2);
        yield { event: head.slice(7), data: JSON.parse(rest.join('\n').slice(6)) } as ChatEvent;
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
