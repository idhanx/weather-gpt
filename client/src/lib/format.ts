import type { Lang } from './api';

/** Forecast times arrive as IST wall-clock strings without an offset, so read the digits directly. */
export const hourOf = (t: string) => t.slice(11, 16);

export const weekday = (t: string, lang: Lang) =>
  new Date(`${t.slice(0, 10)}T12:00:00Z`).toLocaleDateString(`${lang}-IN`, { weekday: 'short', timeZone: 'UTC' });

/** Timestamps with an offset, shown in IST wherever the phone is. */
export const stamp = (iso: string, lang: Lang) =>
  new Date(iso).toLocaleString(`${lang}-IN`, {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'Asia/Kolkata',
  });

export const todayIst = () => new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 10);
export const nowIst = () => new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 13);
