import { ScrollView, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { ThemedView } from '@/components/themed-view';
import { Spacing } from '@/constants/theme';
import type { Card, Current, Day, Hour } from '@/lib/api';
import { hourOf, todayIst, weekday } from '@/lib/format';
import { useSettings } from '@/lib/settings';
import { sky } from '@/lib/strings';

const n = (v: number | null | undefined, unit = '') => (v == null ? '–' : `${Math.round(v)}${unit}`);
const mm = (v: number | null | undefined) => (v == null ? '–' : `${v} mm`);

export function CurrentCard({ data, place }: { data: Current; place: string }) {
  const { t } = useSettings();
  const s = sky(data.code, data.time);
  return (
    <ThemedView type="backgroundElement" style={styles.card}>
      <ThemedText type="smallBold">{place}</ThemedText>
      <View style={styles.row}>
        <ThemedText style={styles.big}>{n(data.temp_c, '°')}</ThemedText>
        <View>
          <ThemedText style={styles.icon} accessibilityElementsHidden importantForAccessibility="no">
            {s.icon}
          </ThemedText>
          <ThemedText>{t(s.key)}</ThemedText>
        </View>
      </View>
      <View style={styles.facts}>
        <ThemedText type="small">{t('feels')} {n(data.feels_like_c, '°')}</ThemedText>
        <ThemedText type="small">{t('humidity')} {n(data.humidity_pct, '%')}</ThemedText>
        <ThemedText type="small">{t('wind')} {n(data.wind_kmh, ' km/h')}</ThemedText>
        <ThemedText type="small">{t('rain')} {mm(data.rain_mm)}</ThemedText>
      </View>
    </ThemedView>
  );
}

export function HourStrip({ hours }: { hours: Hour[] }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.strip}>
      {hours.map((h) => (
        <ThemedView key={h.time} type="backgroundElement" style={styles.hour}>
          <ThemedText type="small" themeColor="textSecondary">{hourOf(h.time)}</ThemedText>
          <ThemedText style={styles.hourIcon}>{sky(h.code, h.time).icon}</ThemedText>
          <ThemedText type="smallBold">{n(h.temp_c, '°')}</ThemedText>
          <ThemedText type="small">💧{n(h.rain_chance_pct, '%')}</ThemedText>
        </ThemedView>
      ))}
    </ScrollView>
  );
}

export function DayRows({ days, place }: { days: Day[]; place?: string }) {
  const { t, settings } = useSettings();
  const today = todayIst();
  return (
    <ThemedView type="backgroundElement" style={styles.card}>
      {place && <ThemedText type="smallBold">{place}</ThemedText>}
      {days.map((d) => (
        <View key={d.time} style={styles.day} accessible>
          <ThemedText style={styles.dayName}>{d.time === today ? t('today') : weekday(d.time, settings.lang)}</ThemedText>
          <ThemedText accessibilityLabel={t(sky(d.code).key)}>{sky(d.code).icon}</ThemedText>
          <ThemedText type="small" style={styles.rain}>
            💧{n(d.rain_chance_pct, '%')} · {mm(d.rain_mm)}
          </ThemedText>
          <ThemedText type="smallBold">
            {n(d.min_c, '°')} / {n(d.max_c, '°')}
          </ThemedText>
        </View>
      ))}
    </ThemedView>
  );
}

export function ChatCard({ card }: { card: Card }) {
  if (card.type === 'current') return <CurrentCard data={card} place={card.place} />;
  if (card.type === 'daily') return <DayRows days={card.days} place={card.place} />;
  if (card.type === 'aviation')
    return (
      <ThemedView type="backgroundElement" style={styles.card}>
        <ThemedText type="smallBold">{card.icao}</ThemedText>
        {[card.metar, card.taf].filter(Boolean).map((r) => (
          <ThemedText key={r} type="code">{r}</ThemedText>
        ))}
      </ThemedView>
    );
  return (
    <ThemedView type="backgroundElement" style={styles.card}>
      <ThemedText type="smallBold">{card.place}</ThemedText>
      {card.years.map((y) => (
        <View key={y.year} style={styles.day}>
          <ThemedText type="small" style={styles.dayName}>{y.year}</ThemedText>
          <ThemedText type="small" style={styles.rain}>💧 {mm(y.total_rain_mm)}</ThemedText>
          <ThemedText type="smallBold">{n(y.avg_max_c, '°')}</ThemedText>
        </View>
      ))}
    </ThemedView>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: Spacing.three, padding: Spacing.three, gap: Spacing.two },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.four },
  big: { fontSize: 64, lineHeight: 76, fontWeight: 600 },
  icon: { fontSize: 32, lineHeight: 40 },
  facts: { flexDirection: 'row', flexWrap: 'wrap', columnGap: Spacing.three, rowGap: Spacing.one },
  strip: { gap: Spacing.two },
  hour: { borderRadius: Spacing.three, padding: Spacing.two, alignItems: 'center', minWidth: 68 },
  hourIcon: { fontSize: 22, lineHeight: 30 },
  day: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two, minHeight: 32 },
  dayName: { width: 64 },
  rain: { flex: 1 },
});
