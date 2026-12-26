import * as Location from 'expo-location';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, TextInput, View } from 'react-native';

import { Button } from '@/components/screen';
import { ThemedText } from '@/components/themed-text';
import { Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { searchPlaces } from '@/lib/api';
import { useSettings } from '@/lib/settings';
import type { Key } from '@/lib/strings';

export function PlacePicker() {
  const { t, settings, update } = useSettings();
  const theme = useTheme();
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Key | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 350);
    return () => clearTimeout(timer);
  }, [text]);

  const found = useQuery({
    queryKey: ['places', query, settings.lang],
    queryFn: ({ signal }) => searchPlaces(query, settings.lang, signal),
    enabled: query.length >= 2,
  });

  async function gps() {
    setBusy(true);
    setProblem(null);
    try {
      const { granted } = await Location.requestForegroundPermissionsAsync();
      if (!granted) return setProblem('gpsDenied');
      const { coords } = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      if (coords.latitude < 6 || coords.latitude > 38 || coords.longitude < 68 || coords.longitude > 98)
        return setProblem('outside');
      update({ place: { label: t('myLocation'), lat: coords.latitude, lon: coords.longitude } });
    } catch {
      setProblem('gpsFailed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={styles.box}>
      <Button label={`📍 ${t('useGps')}`} onPress={gps} disabled={busy} />
      <TextInput
        value={text}
        onChangeText={setText}
        placeholder={t('searchPlace')}
        accessibilityLabel={t('searchPlace')}
        placeholderTextColor={theme.textSecondary}
        autoCorrect={false}
        style={[styles.input, { color: theme.text, borderColor: theme.textSecondary }]}
      />
      {(busy || found.isFetching) && <ActivityIndicator />}
      {problem && <ThemedText accessibilityRole="alert">{t(problem)}</ThemedText>}
      {found.isError && <ThemedText accessibilityRole="alert">{t('loadFailed')}</ThemedText>}
      {found.data?.length === 0 && <ThemedText>{t('notFound')}</ThemedText>}
      {found.data?.map((p) => (
        <Button
          key={`${p.lat},${p.lon}`}
          label={[...new Set([p.name, p.district, p.state].filter(Boolean))].join(', ')}
          onPress={() => {
            update({ place: { label: p.name, lat: p.lat, lon: p.lon } });
            setText('');
          }}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: Spacing.two },
  input: { borderWidth: 1, borderRadius: Spacing.three, minHeight: 48, paddingHorizontal: Spacing.three, fontSize: 16 },
});
