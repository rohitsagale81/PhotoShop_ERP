import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import {
  BookOpen,
  MessageSquare,
  Mic,
  MicOff,
  Send,
  Square,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1';
const POPUP_SESSION_KEY = 'photostudio_chatbot_popup_seen';
const AUTO_POPUP_DELAY_MS = 15000;

// Dedicated anonymous client: never attaches Authorization tokens or auth cookies.
const publicChatClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
});

const LOCALE_COPY = {
  en: {
    label: 'EN',
    speechLang: 'en-IN',
    title: 'Studio ERP Assistant',
    groundedBadge: 'Grounded in Studio ERP docs',
    popupTitle: 'Have a question before requesting access?',
    popupBody:
      'Ask about pricing, GST & FY numbering, thermal printing, or approval-gated onboarding.',
    startChat: 'Open Chat',
    welcome:
      'Hello! Ask me anything about PhotoStudio ERP MVP — pricing tiers, GST invoices, A4/thermal slips, bookings vs orders, or security.',
    placeholder: 'Ask a question (e.g. pricing, GST, thermal print)...',
    suggestions: [
      'What are the pricing plans?',
      'How does approval before login work?',
      'Does it support 58mm & 80mm thermal print?',
      'How is GST and FY numbering handled?',
    ],
  },
  hi: {
    label: 'हिं',
    speechLang: 'hi-IN',
    title: 'Studio ERP सहायक',
    groundedBadge: 'Studio ERP दस्तावेज़ों पर आधारित',
    popupTitle: 'एक्सेस अनुरोध से पहले कोई सवाल है?',
    popupBody: 'Pricing, GST/FY नंबरिंग, थर्मल प्रिंट या अप्रूवल प्रक्रिया के बारे में पूछें।',
    startChat: 'चैट खोलें',
    welcome:
      'नमस्ते! PhotoStudio ERP MVP के प्लान, GST बिलिंग, A4/थर्मल स्लिप, बुकिंग बनाम ऑर्डर या सुरक्षा के बारे में पूछें।',
    placeholder: 'अपना सवाल लिखें...',
    suggestions: [
      'Basic, Advanced, Premium प्लान की कीमत क्या है?',
      'रजिस्ट्रेशन के बाद लॉगिन कैसे अप्रूव होता है?',
      'क्या 58mm और 80mm थर्मल प्रिंट मिलता है?',
    ],
  },
  mr: {
    label: 'मरा',
    speechLang: 'mr-IN',
    title: 'Studio ERP सहाय्यक',
    groundedBadge: 'Studio ERP दस्तऐवजांवर आधारित',
    popupTitle: 'प्रवेशाची विनंती करण्यापूर्वी प्रश्न आहे का?',
    popupBody: 'किंमत, GST/FY क्रमांकन, थर्मल प्रिंट किंवा मंजुरी प्रक्रियेबद्दल विचारा.',
    startChat: 'चॅट सुरू करा',
    welcome:
      'नमस्कार! PhotoStudio ERP MVP चे प्लॅन्स, GST बिलिंग, A4/थर्मल प्रिंट, बुकिंग व ऑर्डर किंवा सुरक्षेबद्दल विचारा.',
    placeholder: 'तुमचा प्रश्न येथे लिहा...',
    suggestions: [
      'Basic आणि Advanced प्लॅनची किंमत काय आहे?',
      'पहिल्या लॉगिनसाठी मंजुरी कशी मिळते?',
      '58mm आणि 80mm थर्मल प्रिंट आहे का?',
    ],
  },
};

function hasSeenPopup() {
  try {
    return window.sessionStorage.getItem(POPUP_SESSION_KEY) === '1';
  } catch {
    return false;
  }
}

function markPopupSeen() {
  try {
    window.sessionStorage.setItem(POPUP_SESSION_KEY, '1');
  } catch {
    // Ignore restricted storage environments.
  }
}

export function LandingChatbot({ suppressed = false }) {
  const [panelOpen, setPanelOpen] = useState(false);
  const [popupOpen, setPopupOpen] = useState(false);
  const [locale, setLocale] = useState('en');
  const [sessionCreds, setSessionCreds] = useState(null); // { sessionId, visitorToken } in memory only
  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState('');
  const [sending, setSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const [speakingId, setSpeakingId] = useState(null);
  const [listening, setListening] = useState(false);

  const timerRef = useRef(null);
  const listEndRef = useRef(null);
  const recognitionRef = useRef(null);
  const userInteractedRef = useRef(false);

  const copy = LOCALE_COPY[locale] || LOCALE_COPY.en;

  const ttsSupported = useMemo(
    () => typeof window !== 'undefined' && 'speechSynthesis' in window,
    []
  );
  const sttSupported = useMemo(
    () =>
      typeof window !== 'undefined' &&
      Boolean(window.SpeechRecognition || window.webkitSpeechRecognition),
    []
  );

  const stopSpeaking = useCallback(() => {
    if (!ttsSupported) return;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore synthesis errors.
    }
    setSpeakingId(null);
  }, [ttsSupported]);

  const speakMessage = useCallback(
    (msgId, text) => {
      if (!ttsSupported || !text) return;
      try {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = copy.speechLang;
        utterance.rate = 0.98;
        utterance.onend = () => setSpeakingId(null);
        utterance.onerror = () => setSpeakingId(null);
        setSpeakingId(msgId);
        window.speechSynthesis.speak(utterance);
      } catch {
        setSpeakingId(null);
      }
    },
    [ttsSupported, copy.speechLang]
  );

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore stop errors.
      }
      recognitionRef.current = null;
    }
    setListening(false);
  }, []);

  const ensureSession = useCallback(
    async (openedVia) => {
      if (sessionCreds) return sessionCreds;
      const { data } = await publicChatClient.post('/public/chat/session', {
        startedPage: window.location.pathname || '/',
        openedVia,
        locale,
      });
      const next = {
        sessionId: data.data.sessionId,
        visitorToken: data.data.visitorToken,
      };
      setSessionCreds(next);
      return next;
    },
    [sessionCreds, locale]
  );

  // 15-second delayed welcome pop-up (once per browser session via sessionStorage UI flag only).
  useEffect(() => {
    if (hasSeenPopup()) return undefined;
    timerRef.current = window.setTimeout(() => {
      if (userInteractedRef.current || hasSeenPopup()) return;
      markPopupSeen();
      setPopupOpen(true);
      // Record anonymous auto_15s_popup session without blocking UI.
      publicChatClient
        .post('/public/chat/session', {
          startedPage: window.location.pathname || '/',
          openedVia: 'auto_15s_popup',
          locale: 'en',
        })
        .then((res) => {
          setSessionCreds((prev) =>
            prev || {
              sessionId: res.data.data.sessionId,
              visitorToken: res.data.data.visitorToken,
            }
          );
        })
        .catch(() => {});
    }, AUTO_POPUP_DELAY_MS);

    return () => {
      if (timerRef.current) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  // Scroll to bottom when new messages arrive.
  useEffect(() => {
    if (panelOpen && listEndRef.current) {
      listEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, panelOpen, sending]);

  // Clean up speech APIs on unmount.
  useEffect(() => {
    return () => {
      stopSpeaking();
      stopListening();
    };
  }, [stopSpeaking, stopListening]);

  function openChatPanel(via = 'icon_click') {
    userInteractedRef.current = true;
    if (timerRef.current) {
      window.clearTimeout(timerRef.current);
    }
    markPopupSeen();
    setPopupOpen(false);
    setPanelOpen(true);
    setErrorMsg(null);
    if (!sessionCreds) {
      ensureSession(via).catch(() => {});
    }
  }

  function dismissPopup() {
    userInteractedRef.current = true;
    if (timerRef.current) {
      window.clearTimeout(timerRef.current);
    }
    markPopupSeen();
    setPopupOpen(false);
  }

  function closeChatPanel() {
    stopSpeaking();
    stopListening();
    setPanelOpen(false);
  }

  async function handleAsk(rawText) {
    const question = (rawText ?? inputValue).trim();
    if (!question || sending) return;

    setInputValue('');
    setErrorMsg(null);
    setSending(true);

    const tempUserId = `u-${Date.now()}`;
    setMessages((prev) => [...prev, { id: tempUserId, role: 'user', text: question }]);

    try {
      const creds = await ensureSession('icon_click');
      const { data } = await publicChatClient.post('/public/chat/ask', {
        sessionId: creds.sessionId,
        visitorToken: creds.visitorToken,
        question,
        locale,
      });
      const reply = data.data;
      const assistantItem = {
        id: reply.messageId,
        role: 'assistant',
        text: reply.answer,
        citations: reply.citations || [],
        grounded: Boolean(reply.grounded),
        confidenceScore: reply.confidenceScore,
        vote: null,
      };
      setMessages((prev) => [...prev, assistantItem]);
      if (autoSpeak && ttsSupported) {
        speakMessage(assistantItem.id, assistantItem.text);
      }
    } catch (err) {
      const msg =
        err?.response?.data?.error?.message ||
        'Unable to reach the assistant right now. Please try again in a moment.';
      setErrorMsg(msg);
    } finally {
      setSending(false);
    }
  }

  async function handleFeedback(messageId, vote) {
    if (!sessionCreds) return;
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, vote } : m))
    );
    try {
      await publicChatClient.post('/public/chat/feedback', {
        sessionId: sessionCreds.sessionId,
        visitorToken: sessionCreds.visitorToken,
        messageId,
        vote,
      });
    } catch {
      // Non-blocking feedback logging.
    }
  }

  function toggleVoiceInput() {
    if (!sttSupported) return;
    if (listening) {
      stopListening();
      return;
    }
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) return;

    try {
      stopSpeaking();
      const rec = new SpeechRec();
      rec.lang = copy.speechLang;
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      rec.onresult = (event) => {
        const transcript = event?.results?.[0]?.[0]?.transcript || '';
        if (transcript.trim()) {
          setInputValue((prev) => (prev ? `${prev} ${transcript}` : transcript));
        }
      };
      rec.onerror = () => setListening(false);
      rec.onend = () => {
        setListening(false);
        recognitionRef.current = null;
      };
      recognitionRef.current = rec;
      setListening(true);
      rec.start();
    } catch {
      setListening(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    handleAsk(inputValue);
  }

  // Dismiss welcome popup cleanly if the Request Access modal takes focus.
  useEffect(() => {
    if (suppressed) {
      setPopupOpen(false);
    }
  }, [suppressed]);

  return (
    <div
      className={`fixed z-40 flex flex-col items-end gap-3 transition-opacity duration-200 ${
        panelOpen
          ? 'inset-x-3 bottom-3 sm:inset-x-auto sm:bottom-5 sm:right-5'
          : 'bottom-4 right-4 sm:bottom-5 sm:right-5'
      } ${suppressed ? 'pointer-events-none opacity-0' : 'opacity-100'}`}
      style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}
    >
      {/* 15-Second Delayed Welcome Pop-up Card */}
      {popupOpen && !panelOpen && (
        <div
          role="dialog"
          aria-label="Studio ERP Assistant Welcome"
          className="w-72 rounded-xl border border-[#E7E0D5] bg-white p-4 shadow-[0_18px_40px_-16px_rgba(28,25,23,0.28)] sm:w-80"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[#E7E0D5] bg-[#FAF7F2] text-[#9A3412]">
                <BookOpen className="h-3.5 w-3.5" />
              </span>
              <p className="text-xs font-bold leading-snug text-[#1C1917]">{copy.popupTitle}</p>
            </div>
            <button
              type="button"
              onClick={dismissPopup}
              aria-label="Dismiss welcome message"
              className="rounded p-0.5 text-[#78716C] hover:bg-[#FAF7F2] hover:text-[#1C1917]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <p className="mt-2 text-[11px] leading-relaxed text-[#57534E]">{copy.popupBody}</p>
          <div className="mt-3 flex items-center justify-between gap-2">
            <span className="text-[10px] font-medium text-[#2F6F5E]">{copy.groundedBadge}</span>
            <button
              type="button"
              onClick={() => openChatPanel('auto_15s_popup')}
              className="rounded-lg bg-[#9A3412] px-3 py-1.5 text-[11px] font-semibold text-white transition-colors hover:bg-[#7C2D12]"
            >
              {copy.startChat}
            </button>
          </div>
        </div>
      )}

      {/* Main Chat Drawer Panel */}
      {panelOpen && (
        <section
          aria-label="Studio ERP Product Assistant"
          className="flex max-h-[82dvh] h-[78dvh] w-full flex-col overflow-hidden rounded-2xl border border-[#E7E0D5] bg-[#FAF7F2] shadow-[0_24px_60px_-20px_rgba(28,25,23,0.32)] sm:h-[520px] sm:w-[390px]"
        >
          {/* Header */}
          <div className="border-b border-[#302A26] bg-[#1C1917] px-4 py-3 text-[#FAF7F2]">
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#9A3412] text-white">
                  <MessageSquare className="h-4 w-4" />
                </span>
                <div className="min-w-0 leading-tight">
                  <p className="truncate text-xs font-bold tracking-tight text-white">
                    {copy.title}
                  </p>
                  <p className="mt-0.5 flex items-center gap-1 truncate text-[10px] text-[#9ED3C3]">
                    <BookOpen className="h-2.5 w-2.5 shrink-0" />
                    {copy.groundedBadge}
                  </p>
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-1.5">
                {/* Locale Selector */}
                <div className="inline-flex rounded border border-[#3A332E] bg-[#26211E] p-0.5 text-[10px]">
                  {(['en', 'hi', 'mr']).map((code) => (
                    <button
                      key={code}
                      type="button"
                      onClick={() => setLocale(code)}
                      className={`rounded px-1.5 py-0.5 font-semibold transition-colors ${
                        locale === code
                          ? 'bg-[#9A3412] text-white'
                          : 'text-stone-400 hover:text-white'
                      }`}
                    >
                      {LOCALE_COPY[code].label}
                    </button>
                  ))}
                </div>

                {/* Speak / Auto-TTS Toggle */}
                {ttsSupported && (
                  <button
                    type="button"
                    onClick={() => {
                      if (autoSpeak) stopSpeaking();
                      setAutoSpeak((prev) => !prev);
                    }}
                    title={autoSpeak ? 'Mute auto read-aloud' : 'Enable auto read-aloud'}
                    aria-label={autoSpeak ? 'Disable read-aloud' : 'Enable read-aloud'}
                    className={`rounded-md border p-1.5 transition-colors ${
                      autoSpeak
                        ? 'border-[#9A3412] bg-[#9A3412]/25 text-amber-300'
                        : 'border-[#3A332E] bg-[#26211E] text-stone-300 hover:text-white'
                    }`}
                  >
                    {autoSpeak ? (
                      <Volume2 className="h-3.5 w-3.5" />
                    ) : (
                      <VolumeX className="h-3.5 w-3.5" />
                    )}
                  </button>
                )}

                <button
                  type="button"
                  onClick={closeChatPanel}
                  aria-label="Close assistant"
                  className="rounded-md p-1.5 text-stone-400 transition-colors hover:bg-[#302A26] hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>

          {/* Messages */}
          <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
            {/* Initial Greeting + Quick Chips */}
            <div className="rounded-xl border border-[#E7E0D5] bg-white p-3 text-xs leading-relaxed text-[#1C1917]">
              <p>{copy.welcome}</p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {copy.suggestions.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    disabled={sending}
                    onClick={() => handleAsk(suggestion)}
                    className="rounded-lg border border-[#E7E0D5] bg-[#FAF7F2] px-2.5 py-1 text-left text-[11px] font-medium text-[#57534E] transition-colors hover:border-[#D6A58A] hover:bg-white hover:text-[#1C1917] disabled:opacity-50"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>

            {messages.map((msg) =>
              msg.role === 'user' ? (
                <div key={msg.id} className="flex justify-end">
                  <div className="max-w-[85%] rounded-xl rounded-tr-sm bg-[#1C1917] px-3.5 py-2.5 text-xs leading-relaxed text-[#FAF7F2]">
                    {msg.text}
                  </div>
                </div>
              ) : (
                <div key={msg.id} className="flex justify-start">
                  <div className="max-w-[92%] rounded-xl rounded-tl-sm border border-[#E7E0D5] bg-white px-3.5 py-2.5 text-xs leading-relaxed text-[#1C1917]">
                    <p>{msg.text}</p>

                    {msg.citations?.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1 border-t border-[#EFEAE2] pt-2">
                        {msg.citations.map((cite) => (
                          <span
                            key={cite.docId}
                            className="inline-flex items-center gap-1 rounded border border-[#BDD9CF] bg-[#EAF4F0] px-1.5 py-0.5 text-[10px] font-medium text-[#2F6F5E]"
                          >
                            {cite.title}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="mt-2 flex items-center justify-between gap-2 border-t border-[#EFEAE2] pt-1.5">
                      <div className="flex items-center gap-1">
                        {ttsSupported && (
                          <button
                            type="button"
                            onClick={() =>
                              speakingId === msg.id
                                ? stopSpeaking()
                                : speakMessage(msg.id, msg.text)
                            }
                            aria-label={speakingId === msg.id ? 'Stop reading' : 'Read reply aloud'}
                            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium text-[#57534E] transition-colors hover:bg-[#FAF7F2] hover:text-[#1C1917]"
                          >
                            {speakingId === msg.id ? (
                              <>
                                <Square className="h-2.5 w-2.5 fill-current text-[#9A3412]" />
                                Stop
                              </>
                            ) : (
                              <>
                                <Volume2 className="h-3 w-3" />
                                Listen
                              </>
                            )}
                          </button>
                        )}
                      </div>

                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleFeedback(msg.id, 'up')}
                          aria-label="Helpful"
                          className={`rounded p-1 transition-colors ${
                            msg.vote === 'up'
                              ? 'bg-[#EAF4F0] text-[#2F6F5E]'
                              : 'text-[#78716C] hover:bg-[#FAF7F2] hover:text-[#1C1917]'
                          }`}
                        >
                          <ThumbsUp className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleFeedback(msg.id, 'down')}
                          aria-label="Not helpful"
                          className={`rounded p-1 transition-colors ${
                            msg.vote === 'down'
                              ? 'bg-rose-50 text-rose-700'
                              : 'text-[#78716C] hover:bg-[#FAF7F2] hover:text-[#1C1917]'
                          }`}
                        >
                          <ThumbsDown className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              )
            )}

            {sending && (
              <div className="flex justify-start">
                <div className="rounded-xl border border-[#E7E0D5] bg-white px-3.5 py-2.5 text-[11px] text-[#57534E]">
                  Checking verified docs...
                </div>
              </div>
            )}

            {errorMsg && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-800">
                {errorMsg}
              </div>
            )}

            <div ref={listEndRef} />
          </div>

          {/* Input Bar */}
          <form
            onSubmit={handleSubmit}
            className="flex items-center gap-2 border-t border-[#E7E0D5] bg-white px-3 py-2.5"
          >
            {sttSupported && (
              <button
                type="button"
                onClick={toggleVoiceInput}
                title={listening ? 'Stop voice input' : 'Voice input'}
                aria-label={listening ? 'Stop voice input' : 'Start voice input'}
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border transition-colors ${
                  listening
                    ? 'border-[#9A3412] bg-[#FEF2EC] text-[#9A3412]'
                    : 'border-[#E7E0D5] bg-[#FAF7F2] text-[#57534E] hover:text-[#1C1917]'
                }`}
              >
                {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
            )}
            <input
              type="text"
              maxLength={600}
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              placeholder={copy.placeholder}
              disabled={sending}
              className="min-h-[44px] min-w-0 flex-1 rounded-lg border border-[#E7E0D5] bg-[#FAF7F2] px-3 py-2 text-base text-[#1C1917] placeholder-[#78716C] focus:border-[#9A3412] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#9A3412]/20 disabled:opacity-60 sm:min-h-[38px] sm:text-xs"
            />
            <button
              type="submit"
              disabled={sending || !inputValue.trim()}
              aria-label="Send question"
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-[#9A3412] text-white transition-colors hover:bg-[#7C2D12] disabled:opacity-45 sm:h-9 sm:w-9"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </section>
      )}

      {/* Floating Bottom-Right Chatbot Icon Button (hidden on mobile while panel is open to keep input bar clear) */}
      <button
        type="button"
        onClick={() => (panelOpen ? closeChatPanel() : openChatPanel('icon_click'))}
        aria-label={panelOpen ? 'Close Studio ERP Assistant' : 'Open Studio ERP Assistant'}
        className={`relative h-[52px] w-[52px] items-center justify-center rounded-full border border-[#302A26] bg-[#1C1917] text-[#FAF7F2] shadow-[0_10px_28px_-10px_rgba(28,25,23,0.45)] transition-transform hover:scale-[1.03] hover:bg-[#2B2521] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#9A3412]/50 ${
          panelOpen ? 'hidden sm:flex' : 'flex'
        }`}
      >
        {panelOpen ? (
          <X className="h-5 w-5" />
        ) : (
          <MessageSquare className="h-5 w-5" />
        )}
        {!panelOpen && (
          <span className="absolute right-0.5 top-0.5 h-3 w-3 rounded-full border-2 border-[#FAF7F2] bg-[#9A3412]" />
        )}
      </button>
    </div>
  );
}
