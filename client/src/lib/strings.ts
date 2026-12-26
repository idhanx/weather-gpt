import type { Lang } from './api';

/** Hindi and Tamil need review by a native speaker before release. */
const en = {
  home: 'Home', chat: 'Ask', alerts: 'Alerts', settings: 'Settings',
  now: 'Now', next24: 'Next 24 hours', week: '7 days', feels: 'Feels like', humidity: 'Humidity', wind: 'Wind', rain: 'Rain',
  today: 'Today', updated: 'Updated', source: 'Source', modelNote: 'Weather model estimate, not a station reading',
  offline: 'You are offline. Showing saved data from', old: 'The weather source is not responding. Showing older data from',
  loadFailed: 'Could not load. Check your connection.', retry: 'Try again',
  noAlerts: 'No official alert found for this place', notSafe: 'This does not mean conditions are safe. Follow local authorities.',
  delayed: 'Alerts may be delayed or missing. Check local news and call 112 in an emergency.',
  here: 'Here', allIndia: 'All India', validUntil: 'Valid until', issuedBy: 'Issued by', issued: 'Issued', whatToDo: 'What to do',
  cancelled: 'This alert was cancelled', expired: 'This alert has expired', districts: 'Districts',
  officialText: 'Official text, shown exactly as issued', english: 'Shown in English: the issuer gave no version in your language',
  emergency: 'Emergency number: 112',
  askHint: 'Ask about the weather', send: 'Send', stop: 'Stop', thinking: 'Checking the weather data...',
  chatFailed: 'Could not get an answer. Please try again.', fromData: 'Written directly from the data',
  newChat: 'New chat', chatSaved: 'Saved for 30 days after last use. "New chat" deletes it.', deleteFailed: 'Could not delete the chat. Please try again.',
  ex1: 'Will it rain tomorrow?', ex2: 'Is there any warning for my area?', ex3: 'How hot is it usually in May?',
  place: 'Your place', choosePlace: 'Choose your place to begin', useGps: 'Use my current location', searchPlace: 'Search town or village',
  notFound: 'No place found. Try the nearest town.', gpsDenied: 'Location permission is off. Search for your town instead.',
  gpsFailed: 'Could not get your location. Search for your town instead.', outside: 'This app covers India only.', myLocation: 'My location',
  language: 'Language', notify: 'Alert notifications', notifyHint: 'Get official alerts for your place',
  notifyDenied: 'Notifications are blocked. Allow them in your phone settings.',
  notifyUnavailable: 'Notifications need the installed app on a real phone.', notifyFailed: 'Could not turn on notifications. Try again.',
  minSeverity: 'Notify me from', quiet: 'Quiet from 10 pm to 6 am', quietHint: 'Severe and Extreme alerts always come through',
  Minor: 'Minor', Moderate: 'Moderate', Severe: 'Severe', Extreme: 'Extreme', Unknown: 'Unrated',
  clear: 'Clear', cloudy: 'Cloudy', fog: 'Fog', drizzle: 'Drizzle', rainy: 'Rain', heavyRain: 'Heavy rain', snow: 'Snow', thunder: 'Thunderstorm',
}; // prettier-ignore
export type Key = keyof typeof en;

const hi: Record<Key, string> = {
  home: 'होम', chat: 'पूछें', alerts: 'चेतावनी', settings: 'सेटिंग',
  now: 'अभी', next24: 'अगले 24 घंटे', week: '7 दिन', feels: 'महसूस', humidity: 'नमी', wind: 'हवा', rain: 'बारिश',
  today: 'आज', updated: 'अपडेट', source: 'स्रोत', modelNote: 'मौसम मॉडल का अनुमान, स्टेशन का माप नहीं',
  offline: 'आप ऑफ़लाइन हैं। सहेजा हुआ डेटा:', old: 'मौसम स्रोत जवाब नहीं दे रहा। पुराना डेटा:',
  loadFailed: 'लोड नहीं हो सका। अपना कनेक्शन देखें।', retry: 'फिर कोशिश करें',
  noAlerts: 'इस जगह के लिए कोई सरकारी चेतावनी नहीं मिली', notSafe: 'इसका मतलब यह नहीं कि स्थिति सुरक्षित है। स्थानीय प्रशासन की बात मानें।',
  delayed: 'चेतावनियाँ देर से आ सकती हैं या छूट सकती हैं। स्थानीय समाचार देखें और आपात स्थिति में 112 पर कॉल करें।',
  here: 'यहाँ', allIndia: 'पूरा भारत', validUntil: 'मान्य', issuedBy: 'जारीकर्ता', issued: 'जारी', whatToDo: 'क्या करें',
  cancelled: 'यह चेतावनी रद्द कर दी गई है', expired: 'यह चेतावनी समाप्त हो चुकी है', districts: 'ज़िले',
  officialText: 'सरकारी संदेश, जैसा जारी हुआ', english: 'अंग्रेज़ी में: जारीकर्ता ने आपकी भाषा में संदेश नहीं दिया',
  emergency: 'आपातकालीन नंबर: 112',
  askHint: 'मौसम के बारे में पूछें', send: 'भेजें', stop: 'रोकें', thinking: 'मौसम का डेटा देखा जा रहा है...',
  chatFailed: 'जवाब नहीं मिल सका। फिर कोशिश करें।', fromData: 'सीधे डेटा से लिखा गया',
  newChat: 'नई चैट', chatSaved: 'आखिरी उपयोग के 30 दिन बाद तक सहेजी जाती है। "नई चैट" इसे हटा देती है।', deleteFailed: 'चैट हटाई नहीं जा सकी। फिर कोशिश करें।',
  ex1: 'क्या कल बारिश होगी?', ex2: 'क्या मेरे इलाके के लिए कोई चेतावनी है?', ex3: 'मई में आमतौर पर कितनी गर्मी होती है?',
  place: 'आपकी जगह', choosePlace: 'शुरू करने के लिए अपनी जगह चुनें', useGps: 'मेरी मौजूदा जगह लें', searchPlace: 'शहर या गाँव खोजें',
  notFound: 'जगह नहीं मिली। पास का शहर लिखें।', gpsDenied: 'लोकेशन की अनुमति बंद है। अपना शहर खोजें।',
  gpsFailed: 'आपकी जगह नहीं मिल सकी। अपना शहर खोजें।', outside: 'यह ऐप केवल भारत के लिए है।', myLocation: 'मेरी जगह',
  language: 'भाषा', notify: 'चेतावनी सूचनाएँ', notifyHint: 'अपनी जगह की सरकारी चेतावनियाँ पाएँ',
  notifyDenied: 'सूचनाएँ बंद हैं। फ़ोन की सेटिंग में अनुमति दें।',
  notifyUnavailable: 'सूचनाओं के लिए असली फ़ोन पर इंस्टॉल किया ऐप चाहिए।', notifyFailed: 'सूचनाएँ चालू नहीं हो सकीं। फिर कोशिश करें।',
  minSeverity: 'इस स्तर से सूचित करें', quiet: 'रात 10 से सुबह 6 तक शांत', quietHint: 'गंभीर और अति गंभीर चेतावनियाँ हमेशा आएँगी',
  Minor: 'हल्की', Moderate: 'मध्यम', Severe: 'गंभीर', Extreme: 'अति गंभीर', Unknown: 'स्तर अज्ञात',
  clear: 'साफ़', cloudy: 'बादल', fog: 'कोहरा', drizzle: 'बूंदाबांदी', rainy: 'बारिश', heavyRain: 'भारी बारिश', snow: 'बर्फ़बारी', thunder: 'आंधी-तूफ़ान',
}; // prettier-ignore

const ta: Record<Key, string> = {
  home: 'முகப்பு', chat: 'கேளுங்கள்', alerts: 'எச்சரிக்கை', settings: 'அமைப்புகள்',
  now: 'இப்போது', next24: 'அடுத்த 24 மணி நேரம்', week: '7 நாட்கள்', feels: 'உணர்வு', humidity: 'ஈரப்பதம்', wind: 'காற்று', rain: 'மழை',
  today: 'இன்று', updated: 'புதுப்பிப்பு', source: 'ஆதாரம்', modelNote: 'வானிலை மாதிரி மதிப்பீடு, நிலைய அளவீடு அல்ல',
  offline: 'இணைய இணைப்பு இல்லை. சேமித்த தரவு:', old: 'வானிலை ஆதாரம் பதிலளிக்கவில்லை. பழைய தரவு:',
  loadFailed: 'ஏற்ற முடியவில்லை. இணைப்பைச் சரிபார்க்கவும்.', retry: 'மீண்டும் முயற்சி',
  noAlerts: 'இந்த இடத்திற்கு அதிகாரப்பூர்வ எச்சரிக்கை இல்லை', notSafe: 'இதனால் நிலைமை பாதுகாப்பானது என்று பொருள் அல்ல. உள்ளூர் அதிகாரிகளைப் பின்பற்றவும்.',
  delayed: 'எச்சரிக்கைகள் தாமதமாகலாம் அல்லது விடுபடலாம். உள்ளூர் செய்திகளைப் பார்க்கவும், அவசரத்தில் 112 அழைக்கவும்.',
  here: 'இங்கே', allIndia: 'இந்தியா முழுவதும்', validUntil: 'செல்லுபடி', issuedBy: 'வெளியிட்டவர்', issued: 'வெளியீடு', whatToDo: 'என்ன செய்வது',
  cancelled: 'இந்த எச்சரிக்கை ரத்து செய்யப்பட்டது', expired: 'இந்த எச்சரிக்கை காலாவதியானது', districts: 'மாவட்டங்கள்',
  officialText: 'அதிகாரப்பூர்வ செய்தி, வெளியிட்டபடியே', english: 'ஆங்கிலத்தில்: வெளியிட்டவர் உங்கள் மொழியில் தரவில்லை',
  emergency: 'அவசர எண்: 112',
  askHint: 'வானிலை பற்றி கேளுங்கள்', send: 'அனுப்பு', stop: 'நிறுத்து', thinking: 'வானிலை தரவைப் பார்க்கிறது...',
  chatFailed: 'பதில் கிடைக்கவில்லை. மீண்டும் முயற்சிக்கவும்.', fromData: 'தரவிலிருந்து நேரடியாக எழுதப்பட்டது',
  newChat: 'புதிய உரையாடல்', chatSaved: 'கடைசி பயன்பாட்டிற்குப் பின் 30 நாட்கள் சேமிக்கப்படும். "புதிய உரையாடல்" இதை நீக்கும்.', deleteFailed: 'உரையாடலை நீக்க முடியவில்லை. மீண்டும் முயற்சிக்கவும்.',
  ex1: 'நாளை மழை பெய்யுமா?', ex2: 'என் பகுதிக்கு எச்சரிக்கை உள்ளதா?', ex3: 'மே மாதத்தில் வழக்கமாக எவ்வளவு வெப்பம்?',
  place: 'உங்கள் இடம்', choosePlace: 'தொடங்க உங்கள் இடத்தைத் தேர்வு செய்யவும்', useGps: 'என் தற்போதைய இடம்', searchPlace: 'ஊர் அல்லது கிராமம் தேடுக',
  notFound: 'இடம் கிடைக்கவில்லை. அருகிலுள்ள ஊரை முயற்சிக்கவும்.', gpsDenied: 'இட அனுமதி இல்லை. உங்கள் ஊரைத் தேடவும்.',
  gpsFailed: 'உங்கள் இடத்தைப் பெற முடியவில்லை. ஊரைத் தேடவும்.', outside: 'இந்தச் செயலி இந்தியாவுக்கு மட்டும்.', myLocation: 'என் இடம்',
  language: 'மொழி', notify: 'எச்சரிக்கை அறிவிப்புகள்', notifyHint: 'உங்கள் இடத்திற்கான அதிகாரப்பூர்வ எச்சரிக்கைகள்',
  notifyDenied: 'அறிவிப்புகள் தடுக்கப்பட்டுள்ளன. தொலைபேசி அமைப்பில் அனுமதிக்கவும்.',
  notifyUnavailable: 'அறிவிப்புகளுக்கு உண்மையான தொலைபேசியில் நிறுவிய செயலி தேவை.', notifyFailed: 'அறிவிப்புகளை இயக்க முடியவில்லை. மீண்டும் முயற்சிக்கவும்.',
  minSeverity: 'இந்த நிலையிலிருந்து அறிவி', quiet: 'இரவு 10 முதல் காலை 6 வரை அமைதி', quietHint: 'கடுமையான எச்சரிக்கைகள் எப்போதும் வரும்',
  Minor: 'லேசான', Moderate: 'மிதமான', Severe: 'கடுமையான', Extreme: 'மிகக் கடுமையான', Unknown: 'நிலை தெரியவில்லை',
  clear: 'தெளிவு', cloudy: 'மேகமூட்டம்', fog: 'மூடுபனி', drizzle: 'தூறல்', rainy: 'மழை', heavyRain: 'கனமழை', snow: 'பனிப்பொழிவு', thunder: 'இடியுடன் மழை',
}; // prettier-ignore

export const STRINGS: Record<Lang, Record<Key, string>> = { en, hi, ta };

/** `time` is an IST wall-clock string; pass it for hourly and current data so nights show a moon. */
export function sky(code: number, time?: string): { icon: string; key: Key } {
  const hour = time ? Number(time.slice(11, 13)) : 12;
  if (code <= 1) return { icon: hour < 6 || hour >= 18 ? '🌙' : '☀️', key: 'clear' };
  if (code <= 3) return { icon: '☁️', key: 'cloudy' };
  if (code <= 48) return { icon: '🌫️', key: 'fog' };
  if (code <= 57) return { icon: '🌦️', key: 'drizzle' };
  if (code === 65 || code === 67 || code === 82) return { icon: '🌧️', key: 'heavyRain' };
  if (code <= 67 || code === 80 || code === 81) return { icon: '🌧️', key: 'rainy' };
  if (code <= 86) return { icon: '🌨️', key: 'snow' };
  return { icon: '⛈️', key: 'thunder' };
}
