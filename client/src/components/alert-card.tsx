import { Link } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { ThemedView } from '@/components/themed-view';
import { Spacing } from '@/constants/theme';
import type { Alert, AlertList, Severity } from '@/lib/api';
import { stamp } from '@/lib/format';
import { useSettings } from '@/lib/settings';

/** Severity is always shown as a word too, never by colour alone. */
export const SEVERITY_COLOR: Record<Severity, string> = {
  Extreme: '#B00020',
  Severe: '#D9480F',
  Moderate: '#B7791F',
  Minor: '#2B6CB0',
  Unknown: '#60646C',
};

export function SeverityTag({ severity }: { severity: Severity }) {
  const { t } = useSettings();
  return (
    <View style={[styles.tag, { backgroundColor: SEVERITY_COLOR[severity] ?? SEVERITY_COLOR.Unknown }]}>
      <ThemedText type="smallBold" style={styles.tagText}>
        ⚠ {t(severity in SEVERITY_COLOR ? severity : 'Unknown')}
      </ThemedText>
    </View>
  );
}

export function AlertCard({ alert }: { alert: Alert }) {
  const { t, settings } = useSettings();
  return (
    <Link href={{ pathname: '/alert/[id]', params: { id: alert.id } }} asChild>
      <Pressable accessibilityRole="link" style={({ pressed }) => pressed && styles.pressed}>
        <ThemedView
          type="backgroundElement"
          style={[styles.card, { borderLeftColor: SEVERITY_COLOR[alert.severity] ?? SEVERITY_COLOR.Unknown }]}>
          <View style={styles.row}>
            <SeverityTag severity={alert.severity} />
            <ThemedText type="smallBold" style={styles.flex}>
              {alert.event}
            </ThemedText>
          </View>
          <ThemedText numberOfLines={4}>{alert.headline}</ThemedText>
          <ThemedText type="small" themeColor="textSecondary">
            {alert.issuer} · {t('validUntil')} {stamp(alert.expires_at, settings.lang)}
          </ThemedText>
        </ThemedView>
      </Pressable>
    </Link>
  );
}

export function FeedWarning({ data }: { data?: { feed?: AlertList['feed']; offline?: boolean } }) {
  const { t } = useSettings();
  if (!data?.offline && !data?.feed?.delayed) return null;
  return (
    <ThemedView type="backgroundElement" style={[styles.card, { borderLeftColor: '#B7791F' }]} accessibilityRole="alert">
      <ThemedText type="smallBold">⚠ {t('delayed')}</ThemedText>
    </ThemedView>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: Spacing.two, borderLeftWidth: 6, padding: Spacing.three, gap: Spacing.two },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.two },
  flex: { flex: 1 },
  tag: { alignSelf: 'flex-start', borderRadius: Spacing.one, paddingHorizontal: Spacing.two, paddingVertical: Spacing.half },
  tagText: { color: '#fff' },
  pressed: { opacity: 0.7 },
});
