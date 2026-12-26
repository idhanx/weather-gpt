import { useQuery } from '@tanstack/react-query';

import { AlertCard, FeedWarning } from '@/components/alert-card';
import { PlacePicker } from '@/components/place-picker';
import { Failed, Loading, Screen } from '@/components/screen';
import { ThemedText } from '@/components/themed-text';
import { CurrentCard, DayRows, HourStrip } from '@/components/weather';
import { getAlerts, getWeather, type Place } from '@/lib/api';
import { nowIst, stamp } from '@/lib/format';
import { useSettings } from '@/lib/settings';

export default function HomeScreen() {
  const { settings, t } = useSettings();
  if (!settings.place)
    return (
      <Screen>
        <ThemedText type="subtitle">{t('choosePlace')}</ThemedText>
        <PlacePicker />
      </Screen>
    );
  return <PlaceWeather place={settings.place} />;
}

function PlaceWeather({ place }: { place: Place }) {
  const { settings, t } = useSettings();
  const { lang } = settings;
  const wx = useQuery({ queryKey: ['weather', place.lat, place.lon], queryFn: () => getWeather(place) });
  const alerts = useQuery({
    queryKey: ['alerts', place.lat, place.lon, lang],
    queryFn: () => getAlerts(place, lang),
    refetchInterval: 120_000,
  });
  const w = wx.data;
  const where = [...new Set([place.label, w?.district, w?.state].filter(Boolean))].join(', ');
  const from = nowIst();

  return (
    <Screen
      refreshing={wx.isRefetching}
      onRefresh={() => {
        wx.refetch();
        alerts.refetch();
      }}>
      <FeedWarning data={alerts.isError ? { offline: true } : alerts.data} />
      {alerts.data?.alerts.map((a) => <AlertCard key={a.id} alert={a} />)}
      {wx.isPending && <Loading />}
      {wx.isError && <Failed onRetry={wx.refetch} />}
      {w && (
        <>
          {(w.offline || w.stale) && (
            <ThemedText type="smallBold" accessibilityRole="alert">
              ⚠ {t(w.offline ? 'offline' : 'old')} {stamp(w.fetched_at, lang)}
            </ThemedText>
          )}
          <CurrentCard data={w.current} place={where} />
          <ThemedText type="smallBold">{t('next24')}</ThemedText>
          <HourStrip hours={w.hourly.filter((h) => h.time.slice(0, 13) >= from).slice(0, 24)} />
          <ThemedText type="smallBold">{t('week')}</ThemedText>
          <DayRows days={w.daily} />
          <ThemedText type="small" themeColor="textSecondary">
            {t('source')}: {w.source} (CC BY 4.0) · {t('updated')} {stamp(w.fetched_at, lang)}
            {'\n'}
            {t('modelNote')}
          </ThemedText>
        </>
      )}
    </Screen>
  );
}
