import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { updateDevice, type DeviceBody, type DeviceKey, type Lang, type Place } from './api';
import { STRINGS, type Key } from './strings';

export type Settings = {
  lang: Lang;
  place: Place | null;
  device: DeviceKey | null;
  pushToken: string | null;
  minSeverity: DeviceBody['min_severity'];
  quiet: boolean;
  /** Token for the chat saved on the server, if there is one. */
  conversation: string | null;
};
const DEFAULTS: Settings = { lang: 'en', place: null, device: null, pushToken: null, minSeverity: 'Moderate', quiet: false, conversation: null };
const KEY = 'settings';

export const deviceBody = (s: Settings): DeviceBody => ({
  push_token: s.pushToken,
  lang: s.lang,
  min_severity: s.minSeverity,
  quiet_start: s.quiet ? 22 : null,
  quiet_end: s.quiet ? 6 : null,
  places: s.place ? [s.place] : [],
});

type Value = { settings: Settings; update: (p: Partial<Settings>) => void; t: (k: Key) => string };
const Ctx = createContext<Value | null>(null);

export function SettingsProvider({ children, onReady }: { children: ReactNode; onReady: () => void }) {
  const [settings, setSettings] = useState<Settings | null>(null);

  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((v) => setSettings({ ...DEFAULTS, ...(v ? JSON.parse(v) : {}) }))
      .catch(() => setSettings(DEFAULTS))
      .finally(onReady);
  }, [onReady]);

  useEffect(() => {
    if (!settings) return;
    AsyncStorage.setItem(KEY, JSON.stringify(settings)).catch(() => {});
    if (!settings.device) return;
    // Runs on every launch and change, so a sync missed while offline is repaired next time.
    const timer = setTimeout(() => {
      updateDevice(settings.device!, deviceBody(settings)).catch(() => {});
    }, 500);
    return () => clearTimeout(timer);
  }, [settings]);

  const update = useCallback((p: Partial<Settings>) => setSettings((s) => ({ ...(s ?? DEFAULTS), ...p })), []);
  const value = useMemo(
    () => settings && { settings, update, t: (k: Key) => STRINGS[settings.lang][k] },
    [settings, update],
  );
  return value ? <Ctx.Provider value={value}>{children}</Ctx.Provider> : null;
}

export function useSettings() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useSettings needs SettingsProvider');
  return v;
}
