import type { ReactNode } from 'react';
import { ActivityIndicator, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ThemedText } from '@/components/themed-text';
import { ThemedView } from '@/components/themed-view';
import { BottomTabInset, MaxContentWidth, Spacing } from '@/constants/theme';
import { useSettings } from '@/lib/settings';

const WEB_TAB_BAR = Platform.OS === 'web' ? 72 : 0;

export function Screen({ children, refreshing, onRefresh, inset = true }: {
  children: ReactNode;
  refreshing?: boolean;
  onRefresh?: () => void;
  inset?: boolean;
}) {
  return (
    <ThemedView style={styles.fill}>
      <SafeAreaView style={styles.fill} edges={inset ? ['top', 'left', 'right'] : ['left', 'right']}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={[styles.content, inset && { paddingTop: WEB_TAB_BAR + Spacing.three }]}
          refreshControl={onRefresh ? <RefreshControl refreshing={!!refreshing} onRefresh={onRefresh} /> : undefined}>
          {children}
        </ScrollView>
      </SafeAreaView>
    </ThemedView>
  );
}

export function Loading() {
  return <ActivityIndicator style={styles.loading} />;
}

export function Failed({ onRetry }: { onRetry: () => void }) {
  const { t } = useSettings();
  return (
    <View style={styles.failed} accessibilityRole="alert">
      <ThemedText>{t('loadFailed')}</ThemedText>
      <Button label={t('retry')} onPress={onRetry} />
    </View>
  );
}

export function Button({ label, onPress, selected, disabled, role = 'button' }: {
  label: string;
  onPress: () => void;
  selected?: boolean;
  disabled?: boolean;
  role?: 'button' | 'radio';
}) {
  return (
    <Pressable
      accessibilityRole={role}
      accessibilityState={role === 'radio' ? { checked: !!selected, disabled } : { disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => (pressed || disabled) && styles.dim}>
      <ThemedView type={selected ? 'backgroundSelected' : 'backgroundElement'} style={[styles.button, selected && styles.selected]}>
        <ThemedText type={selected ? 'smallBold' : 'small'}>{label}</ThemedText>
      </ThemedView>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: {
    width: '100%',
    maxWidth: MaxContentWidth,
    alignSelf: 'center',
    padding: Spacing.three,
    paddingBottom: BottomTabInset + Spacing.five,
    gap: Spacing.three,
  },
  loading: { margin: Spacing.five },
  failed: { gap: Spacing.two, alignItems: 'flex-start' },
  button: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: Spacing.three,
    borderRadius: Spacing.three,
    borderWidth: 2,
    borderColor: 'transparent',
  },
  selected: { borderColor: '#208AEF' },
  dim: { opacity: 0.6 },
});
