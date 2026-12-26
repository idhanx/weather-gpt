import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { AlertCard, FeedWarning } from '@/components/alert-card';
import { Button, Failed, Loading, Screen } from '@/components/screen';
import { ThemedText } from '@/components/themed-text';
import { Spacing } from '@/constants/theme';
import { getAlerts } from '@/lib/api';
import { stamp } from '@/lib/format';
import { useSettings } from '@/lib/settings';

export default function AlertsScreen() {
  const { settings, t } = useSettings();
  const { lang } = settings;
  const [all, setAll] = useState(false);
  const place = all ? null : settings.place;
  const q = useQuery({
    queryKey: ['alerts', place?.lat ?? 'all', place?.lon ?? 'all', lang],
    queryFn: () => getAlerts(place, lang),
    refetchInterval: 120_000,
  });
  return (
    <Screen refreshing={q.isRefetching} onRefresh={q.refetch}>
      {settings.place && (
        <View style={styles.row} accessibilityRole="radiogroup">
          <Button role="radio" label={settings.place.label} selected={!all} onPress={() => setAll(false)} />
          <Button role="radio" label={t('allIndia')} selected={all} onPress={() => setAll(true)} />
        </View>
      )}
      <FeedWarning data={q.data} />
      {q.isPending && <Loading />}
      {q.isError && <Failed onRetry={q.refetch} />}
      {q.data?.alerts.length === 0 && !q.data.offline && !q.data.feed.delayed && (
        <View style={styles.none}>
          <ThemedText>{t('noAlerts')}</ThemedText>
          <ThemedText type="small" themeColor="textSecondary">{t('notSafe')}</ThemedText>
        </View>
      )}
      {q.data?.alerts.map((a) => <AlertCard key={a.id} alert={a} />)}
      {q.data && (
        <ThemedText type="small" themeColor="textSecondary">
          {t('source')}: NDMA SACHET
          {q.data.feed.last_checked && ` · ${t('updated')} ${stamp(q.data.feed.last_checked, lang)}`}
        </ThemedText>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
  none: { gap: Spacing.one },
});
