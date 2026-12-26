import { useState } from 'react';
import { StyleSheet, Switch, View } from 'react-native';

import { PlacePicker } from '@/components/place-picker';
import { Button, Screen } from '@/components/screen';
import { ThemedText } from '@/components/themed-text';
import { Spacing } from '@/constants/theme';
import { deleteDevice, registerDevice, type Lang } from '@/lib/api';
import { getPushToken } from '@/lib/push';
import { deviceBody, useSettings } from '@/lib/settings';
import type { Key } from '@/lib/strings';

const LANGS: [Lang, string][] = [['en', 'English'], ['hi', 'हिन्दी'], ['ta', 'தமிழ்']];
const LEVELS = ['Minor', 'Moderate', 'Severe', 'Extreme'] as const;

export default function SettingsScreen() {
  const { settings, update, t } = useSettings();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Key | null>(null);

  async function toggle(on: boolean) {
    setBusy(true);
    setProblem(null);
    try {
      if (!on) {
        if (settings.device) await deleteDevice(settings.device);
        update({ device: null, pushToken: null });
        return;
      }
      const r = await getPushToken();
      if ('problem' in r) return setProblem(r.problem);
      const next = { ...settings, pushToken: r.token };
      update({ pushToken: r.token, device: await registerDevice(deviceBody(next)) });
    } catch {
      setProblem('notifyFailed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <ThemedText type="smallBold">{t('language')}</ThemedText>
      <View style={styles.row} accessibilityRole="radiogroup">
        {LANGS.map(([code, name]) => (
          <Button key={code} role="radio" label={name} selected={settings.lang === code} onPress={() => update({ lang: code })} />
        ))}
      </View>

      <ThemedText type="smallBold">
        {t('place')}: {settings.place?.label ?? '–'}
      </ThemedText>
      <PlacePicker />

      <View style={styles.switch}>
        <View style={styles.flex}>
          <ThemedText type="smallBold">{t('notify')}</ThemedText>
          <ThemedText type="small" themeColor="textSecondary">{t('notifyHint')}</ThemedText>
        </View>
        <Switch
          value={!!settings.device}
          onValueChange={toggle}
          disabled={busy || !settings.place}
          accessibilityLabel={t('notify')}
        />
      </View>
      {problem && <ThemedText accessibilityRole="alert">{t(problem)}</ThemedText>}
      {settings.device && (
        <>
          <ThemedText type="small">{t('minSeverity')}</ThemedText>
          <View style={styles.row} accessibilityRole="radiogroup">
            {LEVELS.map((l) => (
              <Button key={l} role="radio" label={t(l)} selected={settings.minSeverity === l} onPress={() => update({ minSeverity: l })} />
            ))}
          </View>
          <View style={styles.switch}>
            <View style={styles.flex}>
              <ThemedText type="smallBold">{t('quiet')}</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">{t('quietHint')}</ThemedText>
            </View>
            <Switch value={settings.quiet} onValueChange={(quiet) => update({ quiet })} accessibilityLabel={t('quiet')} />
          </View>
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
  switch: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three },
  flex: { flex: 1 },
});
