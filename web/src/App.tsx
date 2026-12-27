import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Chat, type ChatHead, type Draft, type Info } from "./api";
import type { Question, StreamEvent } from "./api";
import { Composer } from "./components/Composer";
import { type Actions, Exchange, type Live } from "./components/Exchange";
import { emptyDraft } from "./components/Fields";
import { Icon, Logo } from "./components/Icon";
import { Sidebar, type Theme } from "./components/Sidebar";
import { Sources } from "./components/Sources";

const UNDO_MS = 6000;
const NARROW = "(max-width: 760px)";

const stored = {
  get: (key: string) => {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set: (key: string, value: string | null) => {
    try {
      if (value === null) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch {
      /* storage blocked: the choice lasts until the page is closed */
    }
  },
};

const chatInAddress = () => location.hash.slice(1) || null;

interface Toast {
  text: string;
  undo?: () => void;
}

export function App() {
  const [info, setInfo] = useState<Info | null>(null);
  const [offline, setOffline] = useState(false);
  const [closed, setClosed] = useState(false);

  const connect = useCallback(() => {
    api.info().then(
      (reply) => {
        setInfo(reply);
        setOffline(false);
      },
      () => setOffline(true),
    );
  }, []);
  useEffect(connect, [connect]);

  if (closed) {
    return <Notice title="AI-ANSWERME is closed" text="You can close this tab." />;
  }
  if (offline) {
    return (
      <Notice
        title="AI-ANSWERME is not running"
        text="Start it again from the project folder, then try again. Your chats are saved."
        action={{ label: "Try again", run: connect }}
      />
    );
  }
  if (!info) return null; // answered by this computer within milliseconds
  return <Main info={info} onOffline={() => setOffline(true)} onClosed={() => setClosed(true)} />;
}

function Notice(props: {
  title: string;
  text: string;
  action?: { label: string; run: () => void };
}) {
  return (
    <main className="full">
      <Logo />
      <h1>{props.title}</h1>
      <p>{props.text}</p>
      {props.action && (
        <button type="button" className="button primary" onClick={props.action.run}>
          {props.action.label}
        </button>
      )}
    </main>
  );
}

interface MainProps {
  info: Info;
  onOffline: () => void;
  onClosed: () => void;
}

function Main({ info, onOffline, onClosed }: MainProps) {
  const [chats, setChats] = useState<ChatHead[] | null>(null);
  const [chat, setChat] = useState<Chat | null>(null);
  const [live, setLive] = useState<Live | null>(null);
  const [asking, setAsking] = useState(false); // sent, not yet accepted
  const [stopping, setStopping] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [source, setSource] = useState<{ question: string; label: string | null } | null>(null);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set()); // deleted, undo possible
  const [toast, setToast] = useState<Toast | null>(null);
  const [draft, setDraft] = useState<Draft>(() => {
    const last = stored.get("subject");
    return emptyDraft(info.subjects.some((s) => s.id === last) ? last! : "all");
  });
  const [sidebar, setSidebar] = useState(() => !matchMedia(NARROW).matches);
  const [theme, setTheme] = useState<Theme>(() => {
    const choice = document.documentElement.dataset.theme;
    return choice === "light" || choice === "dark" ? choice : "system";
  });
  const input = useRef<HTMLTextAreaElement>(null);
  const openId = useRef<string | null>(chatInAddress()); // the chat on screen; null: a new one
  const commit = useRef<(() => void) | null>(null); // the deletion waiting for its undo time
  const stick = useRef(true); // keep the newest text in view

  // Read by callbacks that must not change with every piece of an arriving answer.
  const questions = chat?.questions.filter((q) => !hidden.has(q.id)) ?? [];
  const now = useRef({ live, questions });
  useEffect(() => {
    now.current = { live, questions };
  });

  // --- Messages and errors ---

  const toastTimer = useRef(0);
  const show = useCallback((next: Toast) => {
    clearTimeout(toastTimer.current);
    setToast(next);
    toastTimer.current = window.setTimeout(() => setToast(null), UNDO_MS);
  }, []);

  const report = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 0) onOffline();
      else show({ text: error instanceof Error ? error.message : "Something went wrong." });
    },
    [onOffline, show],
  );

  // --- Chats ---

  const refreshChats = useCallback(() => api.chats().then(setChats, report), [report]);

  const loadChat = useCallback(
    async (id: string) => {
      try {
        const reply = await api.chat(id);
        if (openId.current === id) setChat(reply);
      } catch (error) {
        if (openId.current !== id) return;
        openId.current = null;
        history.replaceState(null, "", "/");
        setChat(null);
        report(error);
      }
    },
    [report],
  );

  const view = useCallback(
    (id: string | null) => {
      openId.current = id;
      setEditing(null);
      setSource(null);
      setChat(null);
      stick.current = true; // a chat opens at its latest answer
      if (id) void loadChat(id);
    },
    [loadChat],
  );

  const open = useCallback(
    (id: string | null) => {
      if (matchMedia(NARROW).matches) setSidebar(false);
      if (!id) input.current?.focus();
      if (id === openId.current && (id === null || chat)) return;
      history.pushState(null, "", id ? `#${id}` : "/");
      view(id);
    },
    [chat, view],
  );

  useEffect(() => {
    void refreshChats();
    if (openId.current) void loadChat(openId.current);
    const onAddress = () => view(chatInAddress());
    addEventListener("popstate", onAddress);
    return () => removeEventListener("popstate", onAddress);
  }, [refreshChats, loadChat, view]);

  // An answer started before this page was opened: wait for it to be saved.
  const waiting = chat?.running && live?.questionId !== chat.running ? chat.id : null;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void loadChat(waiting), 1500);
    return () => clearInterval(timer);
  }, [waiting, loadChat]);

  const stop = useCallback(() => {
    setStopping(true);
    api.stop().then(
      () => {
        // An answer started before a reload has no stream here that would report its end.
        if (!now.current.live) setStopping(false);
      },
      (error) => {
        setStopping(false);
        report(error);
      },
    );
  }, [report]);

  // --- Deleting, with time to undo. Nothing is deleted if the page is closed first. ---

  const remove = useCallback(
    (id: string, text: string, run: () => Promise<unknown>, onUndo?: () => void) => {
      commit.current?.();
      setHidden((all) => new Set(all).add(id));
      const unhide = () =>
        setHidden((all) => {
          const rest = new Set(all);
          rest.delete(id);
          return rest;
        });
      const finish = () => {
        clearTimeout(timer);
        commit.current = null;
        run()
          .then(refreshChats)
          .catch((error: unknown) => {
            unhide();
            report(error);
          });
      };
      const timer = window.setTimeout(finish, UNDO_MS);
      commit.current = finish;
      show({
        text,
        undo: () => {
          clearTimeout(timer);
          commit.current = null;
          unhide();
          setToast(null);
          onUndo?.();
        },
      });
    },
    [refreshChats, report, show],
  );

  const removeChat = useCallback(
    (id: string) => {
      if (now.current.live?.chatId === id) stop();
      const wasOpen = openId.current === id;
      if (wasOpen) open(null);
      remove(id, "Chat deleted", () => api.deleteChat(id), () => wasOpen && open(id));
    },
    [open, remove, stop],
  );

  // --- Questions ---

  const put = useCallback((chatId: string, question: Question, head?: ChatHead) => {
    setChat((now) => {
      if (openId.current !== chatId) return now;
      if (!now && !head) return now; // still loading; the saved answer comes with it
      const base = now ?? { ...head!, questions: [], running: null };
      const known = base.questions.some((q) => q.id === question.id);
      const questions = known
        ? base.questions.map((q) => (q.id === question.id ? question : q))
        : [...base.questions, question];
      return { ...base, questions, running: null };
    });
  }, []);

  const answer = useCallback(
    async (
      request: (on: (event: StreamEvent) => void) => Promise<void>,
      onAccepted?: (chat: ChatHead) => void,
    ) => {
      let chatId = "";
      setAsking(true);
      try {
        await request((event) => {
          if (event.type === "started") {
            chatId = event.chat.id;
            onAccepted?.(event.chat);
            setLive({
              chatId,
              questionId: event.question.id,
              stage: "searching",
              seconds: 0,
              text: "",
            });
            put(chatId, event.question, event.chat);
            void refreshChats();
          } else if (event.type === "status") {
            const { stage, seconds } = event;
            setLive((now) => now && { ...now, stage, seconds });
          } else if (event.type === "text") {
            setLive((now) => now && { ...now, text: event.text });
          } else {
            put(chatId, event.question);
            if (!event.saved) show({ text: "This answer could not be saved." });
          }
        });
      } catch (error) {
        report(error);
      } finally {
        setLive(null);
        setAsking(false);
        setStopping(false);
        void refreshChats();
      }
    },
    [put, refreshChats, report, show],
  );

  const ask = (sent: Draft) => {
    const from = openId.current;
    void answer(
      (on) => api.ask(from, sent, on),
      (head) => {
        setDraft((now) => ({ ...emptyDraft(now.subject) })); // kept if the app refuses it
        if (openId.current === from && from === null) {
          openId.current = head.id;
          history.pushState(null, "", `#${head.id}`);
        }
        stick.current = true;
      },
    );
  };

  const actions = useMemo<Actions>(
    () => ({
      startEdit: setEditing,
      saveEdit: (id, changed) => {
        const chatId = openId.current;
        if (!chatId) return;
        setEditing(null);
        setSource(null);
        void answer((on) => api.edit(chatId, id, changed, on));
      },
      retry: (id) => {
        const chatId = openId.current;
        if (chatId) void answer((on) => api.retry(chatId, id, on));
      },
      remove: (id) => {
        const chatId = openId.current;
        if (!chatId) return;
        setSource(null);
        if (now.current.live?.questionId === id) stop();
        const others = now.current.questions.some((q) => q.id !== id);
        if (others) remove(id, "Question deleted", () => api.deleteQuestion(chatId, id));
        else removeChat(chatId); // a chat has at least one question
      },
      rate: (id, rating, note) => {
        const chatId = openId.current;
        if (!chatId) return;
        api.rate(chatId, id, rating, note).then((question) => put(chatId, question), report);
      },
      cite: (question, label) =>
        setSource((now) =>
          now?.question === question && (now.label === label || label === null)
            ? null
            : { question, label },
        ),
    }),
    [answer, put, remove, removeChat, report, stop],
  );

  // --- Following the answer to the bottom, unless the student scrolled up ---

  const scroller = useRef<HTMLDivElement>(null);
  const talk = useRef<HTMLDivElement>(null);
  const [away, setAway] = useState(false);
  const toBottom = (smooth = false) =>
    scroller.current?.scrollTo({
      top: scroller.current.scrollHeight,
      behavior: smooth ? "smooth" : "instant",
    });
  useEffect(() => {
    if (!talk.current) return;
    const watch = new ResizeObserver(() => stick.current && toBottom());
    watch.observe(talk.current);
    return () => watch.disconnect();
  }, []);
  const onScroll = () => {
    const box = scroller.current!;
    const near = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    stick.current = near && liveHere;
    setAway(!near);
  };

  // --- The rest of the page ---

  useEffect(() => {
    document.title = chat ? `${chat.title} · AI-ANSWERME` : "AI-ANSWERME";
  }, [chat]);

  const changeTheme = (next: Theme) => {
    setTheme(next);
    stored.set("theme", next === "system" ? null : next);
    if (next === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = next;
  };

  const changeDraft = (change: Partial<Draft>) => {
    if (change.subject) stored.set("subject", change.subject);
    setDraft((now) => ({ ...now, ...change }));
  };

  const closeApp = () => {
    commit.current = null; // not deleted unless its time is over
    api.close().then(onClosed, onClosed);
  };

  const head = chats?.find((c) => c.id === openId.current);
  const title = head?.title ?? chat?.title;
  const busy = asking || live !== null || Boolean(chat?.running);
  const liveHere = live !== null && live.chatId === chat?.id;
  const shown = source && questions.find((q) => q.id === source.question)?.answer;
  const isNew = openId.current === null;

  return (
    <div
      className="app"
      data-sidebar={sidebar || undefined}
      onKeyDown={(e) => e.key === "Escape" && !e.defaultPrevented && setSource(null)}
    >
      <Sidebar
        chats={chats?.filter((c) => !hidden.has(c.id)) ?? null}
        current={openId.current}
        running={live?.chatId ?? waiting}
        config={info.config}
        theme={theme}
        onTheme={changeTheme}
        onNew={() => open(null)}
        onOpen={open}
        onRename={(id, name) => {
          setChats((all) => all?.map((c) => (c.id === id ? { ...c, title: name } : c)) ?? null);
          api.rename(id, name).then(refreshChats, (error) => {
            report(error);
            void refreshChats();
          });
        }}
        onDelete={removeChat}
        onHide={() => setSidebar(false)}
        onCloseApp={closeApp}
      />
      <button
        type="button"
        className="shade"
        tabIndex={-1}
        aria-label="Hide sidebar"
        onClick={() => setSidebar(false)}
      />
      <main>
        <header className="top">
          {!sidebar && (
            <>
              <button
                type="button"
                className="square-button"
                aria-label="Show sidebar"
                title="Show sidebar"
                onClick={() => setSidebar(true)}
              >
                <Icon name="sidebar" />
              </button>
              <button
                type="button"
                className="square-button"
                aria-label="New chat"
                title="New chat"
                onClick={() => open(null)}
              >
                <Icon name="compose" />
              </button>
            </>
          )}
          <h1>{title}</h1>
        </header>
        <div ref={scroller} className="scroll" onScroll={onScroll}>
          <div ref={talk} className="talk">
            {isNew && (
              <section className="welcome">
                <h1>What are you studying?</h1>
                <p>Answers come from your lecture notes, with the slides to check.</p>
                <div>
                  {info.examples.map((example) => (
                    <button
                      key={example.question}
                      type="button"
                      disabled={busy}
                      onClick={() => ask({ ...emptyDraft(example.subject), question: example.question })}
                    >
                      {example.question}
                    </button>
                  ))}
                </div>
              </section>
            )}
            {questions.map((question) => {
              const mine = live?.questionId === question.id;
              return (
                <Exchange
                  key={question.id}
                  info={info}
                  question={question}
                  editing={editing === question.id}
                  live={mine ? live : null}
                  running={mine || chat?.running === question.id}
                  busy={busy}
                  source={source?.question === question.id ? source.label : undefined}
                  actions={actions}
                />
              );
            })}
          </div>
        </div>
        <Composer
          info={info}
          draft={draft}
          onChange={changeDraft}
          onSend={() => ask(draft)}
          onStop={stop}
          busy={busy}
          stopping={stopping}
          inputRef={input}
        >
          {away && questions.length > 0 && (
            <button
              type="button"
              className="to-bottom"
              aria-label="Go to the latest answer"
              onClick={() => toBottom(true)}
            >
              <Icon name="arrowDown" />
            </button>
          )}
        </Composer>
      </main>
      {source && shown && (
        <Sources answer={shown} active={source.label} onClose={() => setSource(null)} />
      )}
      {toast && (
        <div className="toast" role="status">
          {toast.text}
          {toast.undo && (
            <button type="button" onClick={toast.undo}>
              Undo
            </button>
          )}
        </div>
      )}
    </div>
  );
}
