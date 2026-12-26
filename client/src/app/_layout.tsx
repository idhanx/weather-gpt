import { focusManager, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DarkTheme, DefaultTheme, router, Stack, ThemeProvider } from 'expo-router';
import * as Notifications from 'expo-notifications';
import * as SplashScreen from 'expo-splash-screen';
import { useCallback, useEffect } from 'react';
import { AppState, Platform, useColorScheme } from 'react-native';

import { AnimatedSplashOverlay } from '@/components/animated-icon';
import { SettingsProvider } from '@/lib/settings';

SplashScreen.preventAutoHideAsync();

const queries = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, retry: 1 } } });

if (Platform.OS !== 'web') {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
}

function openAlert(response: Notifications.NotificationResponse | null) {
  const id = response?.notification.request.content.data?.alertId;
  if (typeof id === 'string') router.push({ pathname: '/alert/[id]', params: { id } });
}

export default function RootLayout() {
  const scheme = useColorScheme();
  const ready = useCallback(() => SplashScreen.hide(), []);

  useEffect(() => {
    const app = AppState.addEventListener('change', (s) => focusManager.setFocused(s === 'active'));
    return () => app.remove();
  }, []);

  useEffect(() => {
    if (Platform.OS === 'web') return;
    openAlert(Notifications.getLastNotificationResponse()); // opened from a closed state
    const sub = Notifications.addNotificationResponseReceivedListener(openAlert);
    return () => sub.remove();
  }, []);

  return (
    <QueryClientProvider client={queries}>
      <ThemeProvider value={scheme === 'dark' ? DarkTheme : DefaultTheme}>
        <SettingsProvider onReady={ready}>
          <Stack>
            <Stack.Screen name="(tabs)" options={{ headerShown: false, title: 'Weather-GPT' }} />
          </Stack>
        </SettingsProvider>
        <AnimatedSplashOverlay />
      </ThemeProvider>
    </QueryClientProvider>
  );
}
