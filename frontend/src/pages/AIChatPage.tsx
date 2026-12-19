import { useState, useRef, useEffect, useCallback } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import Cookies from 'js-cookie';
import { Send, Bot, User, RotateCcw, Copy, Check, Trash2, Scale } from 'lucide-react';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  error?: boolean;
}

type ServerStatus = 'checking' | 'waking' | 'online' | 'offline';

const GREETING: Message = {
  role: 'assistant',
  content:
    "Hello! 👋 I'm your AI Legal Assistant. Ask me about any **IPC section** (e.g. *IPC 302*) or a legal situation, and I'll explain it in simple words.",
};

const SUGGESTIONS = [
  'What does IPC section 420 say?',
  'What is the punishment for theft?',
  'Explain IPC 498A in simple words',
  'What can I do if someone threatens me?',
];

const STORAGE_KEY = 'legal-aid-chat';
const REQUEST_TIMEOUT_MS = 120_000; // free-tier backend can take ~1-2 min to wake
const SLOW_HINT_MS = 8_000;
const HISTORY_LIMIT = 10;

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');

function loadSaved(): Message[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    if (Array.isArray(parsed) && parsed.length) return parsed;
  } catch {
    /* storage unavailable */
  }
  return [GREETING];
}

async function postJSON(path: string, body: unknown, signal: AbortSignal) {
  const token = Cookies.get('authToken');
  const res = await fetch(`${BASE_URL}/${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Token ${token}` }),
    },
    body: JSON.stringify(body),
    signal,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
  return data;
}

export function AIChatPage() {
  const [messages, setMessages] = useState<Message[]>(loadSaved);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [slow, setSlow] = useState(false);
  const [status, setStatus] = useState<ServerStatus>('checking');
  const [copied, setCopied] = useState<number | null>(null);

  const chatEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Persist conversation
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
    } catch {
      /* ignore */
    }
  }, [messages]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  // Wake the backend as soon as the page opens, so it's ready by the time the user types
  useEffect(() => {
    const ctrl = new AbortController();
    const wakingTimer = setTimeout(() => setStatus((s) => (s === 'checking' ? 'waking' : s)), 3000);
    const timeout = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS);
    fetch(`${BASE_URL}/diagnostics/`, { signal: ctrl.signal })
      .then((r) => setStatus(r.ok ? 'online' : 'offline'))
      .catch(() => setStatus((s) => (ctrl.signal.aborted && s !== 'waking' ? s : 'offline')))
      .finally(() => {
        clearTimeout(wakingTimer);
        clearTimeout(timeout);
      });
    return () => {
      ctrl.abort();
      clearTimeout(wakingTimer);
      clearTimeout(timeout);
    };
  }, []);

  // Auto-grow the input box
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  const send = useCallback(
    async (text: string, base: Message[]) => {
      const question = text.trim();
      if (!question || loading) return;

      const history: Message[] = [...base.filter((m) => !m.error), { role: 'user', content: question }];
      setMessages(history);
      setInput('');
      setLoading(true);
      setSlow(false);

      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const slowTimer = setTimeout(() => setSlow(true), SLOW_HINT_MS);
      const timeout = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS);

      try {
        const payload = history
          .filter((m) => m !== GREETING && m.content !== GREETING.content)
          .slice(-HISTORY_LIMIT)
          .map(({ role, content }) => ({ role, content }));

        const data = await postJSON('ai-chat/', { chat_history: payload }, ctrl.signal);
        const reply: string = data?.response || data?.reply || data?.ai_answer;
        setStatus('online');
        setMessages((prev) => [
          ...prev,
          reply
            ? { role: 'assistant', content: reply }
            : { role: 'assistant', content: 'I received an empty answer. Please try again.', error: true },
        ]);
      } catch (err: any) {
        const timedOut = err?.name === 'AbortError';
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            error: true,
            content: timedOut
              ? 'The server took too long to respond. It may still be starting up — please retry in a moment.'
              : "I couldn't reach the server. Please check your connection and retry.",
          },
        ]);
        if (!timedOut) setStatus('offline');
      } finally {
        clearTimeout(slowTimer);
        clearTimeout(timeout);
        abortRef.current = null;
        setLoading(false);
        setSlow(false);
        textareaRef.current?.focus();
      }
    },
    [loading]
  );

  const retry = () => {
    // Resend the last user question
    const lastUserIdx = messages.map((m) => m.role).lastIndexOf('user');
    if (lastUserIdx < 0) return;
    send(messages[lastUserIdx].content, messages.slice(0, lastUserIdx));
  };

  const clearChat = () => {
    abortRef.current?.abort();
    setMessages([GREETING]);
  };

  const copy = async (text: string, i: number) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(i);
      setTimeout(() => setCopied(null), 1500);
    } catch {
      /* ignore */
    }
  };

  const statusDot: Record<ServerStatus, { color: string; label: string }> = {
    checking: { color: 'bg-gray-400', label: 'Connecting…' },
    waking: { color: 'bg-amber-400 animate-pulse', label: 'Server waking up (up to a minute)…' },
    online: { color: 'bg-green-500', label: 'Online' },
    offline: { color: 'bg-red-500', label: 'Server unreachable' },
  };

  const showSuggestions = messages.length <= 1 && !loading;

  return (
    <div className="flex flex-col h-[85vh] max-w-4xl mx-auto p-4 bg-white dark:bg-gray-900 shadow-lg rounded-xl border border-gray-200 dark:border-gray-700 mt-4">
      {/* Header */}
      <div className="flex items-center gap-3 pb-4 border-b border-gray-200 dark:border-gray-700">
        <Bot className="w-8 h-8 text-blue-600" />
        <div className="flex-1">
          <h2 className="text-xl font-bold text-gray-800 dark:text-gray-100">AI Legal Chatbot</h2>
          <p className="flex items-center gap-1.5 text-xs text-gray-500">
            <span className={`inline-block w-2 h-2 rounded-full ${statusDot[status].color}`} />
            {statusDot[status].label}
          </p>
        </div>
        {messages.length > 1 && (
          <button
            onClick={clearChat}
            title="New chat"
            className="flex items-center gap-1 text-xs text-gray-500 hover:text-red-600 px-2 py-1 rounded-md hover:bg-gray-100 dark:hover:bg-gray-800"
          >
            <Trash2 size={14} /> New chat
          </button>
        )}
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto my-4 space-y-4 pr-2" aria-live="polite">
        {messages.map((msg, index) => (
          <div
            key={index}
            className={`group flex items-start gap-2.5 ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {msg.role === 'assistant' && (
              <div className="w-8 h-8 shrink-0 rounded-full bg-blue-100 flex items-center justify-center text-blue-600">
                <Bot size={18} />
              </div>
            )}

            <div className="max-w-[80%]">
              <div
                className={`p-3.5 rounded-2xl text-sm leading-relaxed ${
                  msg.role === 'user'
                    ? 'bg-blue-600 text-white rounded-br-none'
                    : msg.error
                    ? 'bg-red-50 text-red-700 border border-red-200 rounded-bl-none'
                    : 'bg-gray-100 dark:bg-gray-800 text-gray-800 dark:text-gray-100 rounded-bl-none border border-gray-200 dark:border-gray-700'
                }`}
              >
                {msg.role === 'user' ? (
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                ) : (
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm]}
                    components={{
                      p: (p) => <p className="mb-2 last:mb-0" {...p} />,
                      ul: (p) => <ul className="list-disc pl-5 mb-2 space-y-1" {...p} />,
                      ol: (p) => <ol className="list-decimal pl-5 mb-2 space-y-1" {...p} />,
                      h1: (p) => <h3 className="font-semibold text-base mb-1" {...p} />,
                      h2: (p) => <h3 className="font-semibold text-base mb-1" {...p} />,
                      h3: (p) => <h4 className="font-semibold mb-1" {...p} />,
                      strong: (p) => <strong className="font-semibold" {...p} />,
                      a: (p) => <a className="text-blue-600 underline" target="_blank" rel="noreferrer" {...p} />,
                      table: (p) => (
                        <div className="overflow-x-auto mb-2">
                          <table className="text-xs border-collapse" {...p} />
                        </div>
                      ),
                      th: (p) => <th className="border border-gray-300 px-2 py-1 bg-gray-200 dark:bg-gray-700 text-left" {...p} />,
                      td: (p) => <td className="border border-gray-300 px-2 py-1 align-top" {...p} />,
                      code: (p) => <code className="bg-gray-200 dark:bg-gray-700 rounded px-1" {...p} />,
                    }}
                  >
                    {msg.content}
                  </ReactMarkdown>
                )}
              </div>

              {msg.role === 'assistant' && index > 0 && (
                <div className="flex gap-2 mt-1 ml-1">
                  {msg.error ? (
                    <button
                      onClick={retry}
                      disabled={loading}
                      className="flex items-center gap-1 text-xs text-red-600 hover:underline disabled:opacity-50"
                    >
                      <RotateCcw size={12} /> Retry
                    </button>
                  ) : (
                    <button
                      onClick={() => copy(msg.content, index)}
                      className="flex items-center gap-1 text-xs text-gray-400 hover:text-gray-700 opacity-0 group-hover:opacity-100 focus:opacity-100 transition-opacity"
                    >
                      {copied === index ? <Check size={12} /> : <Copy size={12} />}
                      {copied === index ? 'Copied' : 'Copy'}
                    </button>
                  )}
                </div>
              )}
            </div>

            {msg.role === 'user' && (
              <div className="w-8 h-8 shrink-0 rounded-full bg-gray-700 flex items-center justify-center text-white">
                <User size={18} />
              </div>
            )}
          </div>
        ))}

        {showSuggestions && (
          <div className="grid sm:grid-cols-2 gap-2 pt-2">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                onClick={() => send(s, messages)}
                className="text-left text-sm px-3 py-2.5 rounded-lg border border-gray-200 dark:border-gray-700 hover:border-blue-400 hover:bg-blue-50 dark:hover:bg-gray-800 text-gray-700 dark:text-gray-200 transition-colors"
              >
                <Scale size={14} className="inline mr-1.5 text-blue-500" />
                {s}
              </button>
            ))}
          </div>
        )}

        {loading && (
          <div className="flex items-start gap-2.5">
            <div className="w-8 h-8 shrink-0 rounded-full bg-blue-100 flex items-center justify-center text-blue-600">
              <Bot size={18} />
            </div>
            <div className="bg-gray-100 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-2xl rounded-bl-none px-4 py-3">
              <div className="flex gap-1">
                <span className="w-2 h-2 bg-gray-400 rounded-full animate-bounce [animation-delay:-0.3s]" />
                <span className="w-2 h-2 bg-gray-400 rounded-full animate-bounce [animation-delay:-0.15s]" />
                <span className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" />
              </div>
              {slow && (
                <p className="text-xs text-gray-500 mt-2">
                  Still working… the server may be waking up, this can take up to a minute.
                </p>
              )}
            </div>
          </div>
        )}
        <div ref={chatEndRef} />
      </div>

      {/* Input */}
      <div className="pt-2 border-t border-gray-200 dark:border-gray-700">
        <div className="flex items-end gap-2">
          <textarea
            ref={textareaRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send(input, messages);
              }
            }}
            maxLength={2000}
            placeholder="Ask a legal question… (Shift+Enter for a new line)"
            className="flex-1 resize-none py-3 px-3 text-sm rounded-lg border border-gray-300 dark:border-gray-600 bg-transparent focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            onClick={() => send(input, messages)}
            disabled={loading || !input.trim()}
            aria-label="Send"
            className="p-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 transition-all"
          >
            <Send size={18} />
          </button>
        </div>
        <p className="text-[11px] text-gray-400 mt-2 text-center">
          General legal information only, not legal advice. For your case, consult a lawyer or call the free NALSA
          legal aid helpline 15100.
        </p>
      </div>
    </div>
  );
}
