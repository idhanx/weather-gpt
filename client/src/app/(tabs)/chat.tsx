import { useCallback, useEffect, useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AlertCard, FeedWarning } from '@/components/alert-card';
import { Button } from '@/components/screen';
import { ThemedText } from '@/components/themed-text';
import { ThemedView } from '@/components/themed-view';
import { ChatCard } from '@/components/weather';
import { BottomTabInset, MaxContentWidth, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { ApiError, chat, deleteConversation, readConversation, startConversation, type Alert, type AlertList, type Card, type Source } from '@/lib/api';
import { stamp } from '@/lib/format';
import { useSettings } from '@/lib/settings';

type Turn = {
  id: number;
  question: string;
  answer: string;
  alerts: Alert[];
  feed?: AlertList['feed'];
  cards: Card[];
  sources: Source[];
  fallback: boolean;
  state: 'busy' | 'done' | 'error';
  error?: string;
  /** Set on turns loaded from the server: when they were asked. */
  at?: string;
};

const notFound = (e: unknown) => e instanceof ApiError && e.status === 404;

export default function ChatScreen() {
  const { settings, update, t } = useSettings();
  const theme = useTheme();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState('');
  const [deleteFailed, setDeleteFailed] = useState(false);
  const conversation = useRef(settings.conversation);
  const abort = useRef<AbortController | null>(null);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const busy = turns.at(-1)?.state === 'busy';

  useEffect(() => () => abort.current?.abort(), []);

  const setConversation = useCallback(
    (token: string | null) => {
      conversation.current = token;
      update({ conversation: token });
    },
    [update],
  );

  useEffect(() => {
    const token = conversation.current;
    if (!token) return;
    readConversation(token).then(
      (saved) =>
        // Old alerts and forecasts are not restored: they could be mistaken for current ones.
        setTurns((now) => [
          ...saved.map((x, i) => ({ ...x, id: i, alerts: [], cards: [], sources: [], state: 'done' as const })),
          ...now,
        ]),
      (e) => {
        if (notFound(e) && conversation.current === token) setConversation(null);
      },
    );
  }, [setConversation]);

  /** Chat still works, unsaved, when a conversation cannot be created. */
  async function ensureConversation() {
    if (!conversation.current) {
      const token = await startConversation().catch(() => null);
      if (token) setConversation(token);
    }
    return conversation.current;
  }

  async function newChat() {
    const token = conversation.current;
    setDeleteFailed(false);
    try {
      if (token) await deleteConversation(token);
    } catch (e) {
      if (!notFound(e)) return setDeleteFailed(true); // keep the token, or the chat could never be deleted
    }
    setConversation(null);
    setTurns([]);
  }

  async function ask(question: string) {
    question = question.trim();
    if (!question || busy) return;
    setText('');
    const id = Date.now();
    const patch = (f: (t: Turn) => Partial<Turn>) =>
      setTurns((ts) => ts.map((x) => (x.id === id ? { ...x, ...f(x) } : x)));
    const history = turns
      .filter((x) => x.state === 'done' && x.answer)
      .slice(-5)
      .flatMap((x) => [
        { role: 'user' as const, content: x.question },
        { role: 'assistant' as const, content: x.answer.slice(0, 4000) },
      ]);
    setTurns((ts) => [
      ...ts,
      { id, question, answer: '', alerts: [], cards: [], sources: [], fallback: false, state: 'busy' },
    ]);
    const control = new AbortController();
    abort.current = control;
    let finished = false;
    try {
      const body = { message: question, history, lang: settings.lang, place: settings.place };
      const open = async () => {
        const events = chat(body, control.signal, await ensureConversation());
        return { events, first: await events.next() };
      };
      const { events, first } = await open().catch((e) => {
        if (!notFound(e)) throw e;
        setConversation(null); // expired on the server: start a new one
        return open();
      });
      const all = async function* () {
        if (!first.done) yield first.value;
        yield* events;
      };
      for await (const e of all()) {
        if (e.event === 'token') patch((x) => ({ answer: x.answer + e.data.text }));
        else if (e.event === 'replace') patch(() => ({ answer: e.data.text }));
        else if (e.event === 'card') patch((x) => ({ cards: [...x.cards, e.data] }));
        else if (e.event === 'alert') patch((x) => ({ alerts: [...x.alerts, ...e.data.alerts], feed: e.data.feed ?? x.feed }));
        else if (e.event === 'sources') patch(() => ({ sources: e.data.items }));
        else if (e.event === 'error') throw new Error(e.data.message);
        else if (e.event === 'done') {
          finished = true;
          patch(() => ({ state: 'done', fallback: e.data.fallback }));
        }
      }
      if (!finished) throw new Error('stream ended early');
    } catch (e) {
      if (control.signal.aborted) patch((x) => ({ state: x.answer ? 'done' : 'error' }));
      else patch(() => ({ state: 'error', error: e instanceof ApiError && e.status === 429 ? e.message : undefined }));
    }
  }

  return (
    <ThemedView style={styles.fill}>
      <SafeAreaView style={styles.fill} edges={['top', 'left', 'right']}>
        <KeyboardAvoidingView style={styles.fill} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
          <ScrollView
            ref={scroll}
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={styles.list}
            onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
            {turns.length === 0 && (
              <>
                <ThemedText type="subtitle">{t('askHint')}</ThemedText>
                {(['ex1', 'ex2', 'ex3'] as const).map((k) => (
                  <Button key={k} label={t(k)} onPress={() => ask(t(k))} />
                ))}
              </>
            )}
            {turns.length > 0 && (
              <View style={styles.saved}>
                <ThemedText type="small" themeColor="textSecondary" style={styles.fill}>
                  {settings.conversation && t('chatSaved')}
                </ThemedText>
                <Button label={t('newChat')} onPress={newChat} disabled={busy} />
              </View>
            )}
            {deleteFailed && <ThemedText accessibilityRole="alert">{t('deleteFailed')}</ThemedText>}
            {turns.map((x) => (
              <View key={x.id} style={styles.turn}>
                <ThemedView type="backgroundSelected" style={styles.question}>
                  <ThemedText>{x.question}</ThemedText>
                </ThemedView>
                <FeedWarning data={x} />
                {x.alerts.map((a) => <AlertCard key={a.id} alert={a} />)}
                {x.cards.map((c, i) => <ChatCard key={i} card={c} />)}
                {!!x.at && (
                  <ThemedText type="small" themeColor="textSecondary">
                    {stamp(x.at, settings.lang)}
                  </ThemedText>
                )}
                {!!x.answer && <ThemedText accessibilityLiveRegion="polite">{x.answer}</ThemedText>}
                {x.state === 'busy' && !x.answer && (
                  <View style={styles.busy}>
                    <ActivityIndicator />
                    <ThemedText type="small">{t('thinking')}</ThemedText>
                  </View>
                )}
                {x.state === 'error' && <ThemedText accessibilityRole="alert">{x.error ?? t('chatFailed')}</ThemedText>}
                {x.sources.length > 0 && (
                  <ThemedText type="small" themeColor="textSecondary">
                    {t('source')}: {x.sources.map((s) => s.name + (s.at ? ` (${stamp(s.at, settings.lang)})` : '')).join(', ')}
                    {x.fallback && ` · ${t('fromData')}`}
                  </ThemedText>
                )}
              </View>
            ))}
          </ScrollView>
          <View style={styles.bar}>
            <TextInput
              value={text}
              onChangeText={setText}
              onSubmitEditing={() => ask(text)}
              placeholder={t('askHint')}
              accessibilityLabel={t('askHint')}
              placeholderTextColor={theme.textSecondary}
              maxLength={1000}
              returnKeyType="send"
              style={[styles.input, { color: theme.text, borderColor: theme.textSecondary }]}
            />
            {busy ? (
              <Button label={t('stop')} onPress={() => abort.current?.abort()} />
            ) : (
              <Button label={t('send')} onPress={() => ask(text)} disabled={!text.trim()} />
            )}
          </View>
        </KeyboardAvoidingView>
      </SafeAreaView>
    </ThemedView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  list: {
    width: '100%',
    maxWidth: MaxContentWidth,
    alignSelf: 'center',
    padding: Spacing.three,
    paddingTop: Platform.OS === 'web' ? 88 : Spacing.three,
    gap: Spacing.three,
  },
  turn: { gap: Spacing.two },
  question: { alignSelf: 'flex-end', maxWidth: '85%', borderRadius: Spacing.three, padding: Spacing.three },
  saved: { flexDirection: 'row', gap: Spacing.two, alignItems: 'center' },
  busy: { flexDirection: 'row', gap: Spacing.two, alignItems: 'center' },
  bar: {
    flexDirection: 'row',
    gap: Spacing.two,
    alignItems: 'center',
    width: '100%',
    maxWidth: MaxContentWidth,
    alignSelf: 'center',
    padding: Spacing.three,
    paddingBottom: BottomTabInset + Spacing.three,
  },
  input: { flex: 1, borderWidth: 1, borderRadius: Spacing.three, minHeight: 48, paddingHorizontal: Spacing.three, fontSize: 16 },
});
