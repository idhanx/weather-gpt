import { useQuery } from '@tanstack/react-query';
import { Stack, useLocalSearchParams } from 'expo-router';

import { SeverityTag } from '@/components/alert-card';
import { Failed, Loading, Screen } from '@/components/screen';
import { ThemedText } from '@/components/themed-text';
import { getAlert } from '@/lib/api';
import { stamp } from '@/lib/format';
import { useSettings } from '@/lib/settings';

export default function AlertScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { t, settings } = useSettings();
  const { lang } = settings;
  const q = useQuery({ queryKey: ['alert', id, lang], queryFn: () => getAlert(id, lang) });
  const a = q.data;
  return (
    <Screen inset={false}>
      <Stack.Screen options={{ title: a?.event ?? t('alerts') }} />
      {q.isPending && <Loading />}
      {q.isError && <Failed onRetry={q.refetch} />}
      {a && (
        <>
          {(a.status === 'cancelled' || a.status === 'expired') && (
            <ThemedText type="smallBold" accessibilityRole="alert">{t(a.status)}</ThemedText>
          )}
          <SeverityTag severity={a.severity} />
          <ThemedText style={{ fontSize: 20, lineHeight: 30 }}>{a.headline}</ThemedText>
          {!!a.instruction && (
            <ThemedText>
              <ThemedText type="smallBold">{t('whatToDo')}: </ThemedText>
              {a.instruction}
            </ThemedText>
          )}
          {a.lang !== 'en' && a.texts.en && (
            <ThemedText themeColor="textSecondary">English: {a.texts.en.headline}</ThemedText>
          )}
          <ThemedText type="small">
            {t('issuedBy')}: {a.issuer}
            {'\n'}
            {t('issued')}: {stamp(a.sent_at, lang)}
            {'\n'}
            {t('validUntil')}: {stamp(a.expires_at, lang)}
          </ThemedText>
          {a.districts.length > 0 && (
            <ThemedText type="small">
              {t('districts')}: {a.districts.join(', ')}
            </ThemedText>
          )}
          <ThemedText type="smallBold">{t('emergency')}</ThemedText>
          <ThemedText type="small" themeColor="textSecondary">
            {t('officialText')}. {t('source')}: NDMA SACHET.{a.lang !== lang ? ` ${t('english')}.` : ''}
          </ThemedText>
        </>
      )}
    </Screen>
  );
}
