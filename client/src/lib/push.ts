import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import type { Key } from './strings';

export type PushResult = { token: string } | { problem: Key };

export async function getPushToken(): Promise<PushResult> {
  const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  if (Platform.OS === 'web' || !Device.isDevice || !projectId) return { problem: 'notifyUnavailable' };
  try {
    if (Platform.OS === 'android') {
      // Channel ids must match server/app/services/push.py.
      await Notifications.setNotificationChannelAsync('alerts-urgent', {
        name: 'Severe and extreme alerts',
        importance: Notifications.AndroidImportance.MAX,
      });
      await Notifications.setNotificationChannelAsync('alerts', {
        name: 'Other alerts',
        importance: Notifications.AndroidImportance.DEFAULT,
      });
    }
    const { granted } = await Notifications.requestPermissionsAsync();
    if (!granted) return { problem: 'notifyDenied' };
    return { token: (await Notifications.getExpoPushTokenAsync({ projectId })).data };
  } catch {
    return { problem: 'notifyFailed' };
  }
}
