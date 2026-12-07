import { useLocale } from "./locale";
import { collect, textIssue, useIssues } from "./formValidation";
import { useEffect, useRef, useId, useState } from "react";
import { errorMessage, forgetOperation, operationKey, request } from "./api";
import { Icon, Loading, Notice } from "./components";
import { useRevealOn } from "./revealElement";
import type { Message } from "./types";

export function Chat({
  snapshotId,
  templateId,
  jobId,
  documentKind,
  verifyOriginal,
  revision,
  onGenerated,
  onClose,
}: {
  snapshotId?: string;
  templateId?: string;
  jobId?: string;
  documentKind?: "cv" | "cover_letter";
  verifyOriginal?: boolean;
  revision: number;
  onGenerated?: () => void;
  onClose?: () => void;
}) {
  const { t } = useLocale();
  const messageInputId = useId();
  const [conversationId, setConversationId] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState<{ message: string; reveal?: boolean } | null>(null);
  const [sending, setSending] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [generationQueued, setGenerationQueued] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const chatHeading = useRevealOn<HTMLHeadingElement>(!!onClose, true);
  const generationStatus = useRevealOn<HTMLSpanElement>(generationQueued);
  const messageList = useRef<HTMLDivElement>(null);
  const followSend = useRef(false);
  useEffect(() => {
    if (!followSend.current || !messageList.current) return;
    messageList.current.scrollTop = messageList.current.scrollHeight;
    followSend.current = false;
  }, [messages]);
  useEffect(() => {
    let active = true;
    followSend.current = false;
    setConversationId("");
    setMessages([]);
    setText("");
    setGenerationQueued(false);
    setLoading(true);
    setError(null);
    request<{ id: string }>("/conversations", {
      method: "POST",
      body: {
        template_id: templateId,
        job_id: jobId,
        ...(snapshotId ? { snapshot_id: snapshotId } : {}),
      },
    })
      .then((value) => {
        if (active) setConversationId(value.id);
      })
      .catch((failure) => {
        if (active) {
          setError({ message: errorMessage(failure) });
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [templateId, jobId, snapshotId]);
  useEffect(() => {
    if (!conversationId) return;
    let active = true;
    request<{ items: Message[] }>(
      `/conversations/${encodeURIComponent(conversationId)}/messages`,
    )
      .then((value) => {
        if (active) {
          setMessages(value.items);
          setError(null);
        }
      })
      .catch((failure) => {
        if (active) setError({ message: errorMessage(failure), reveal: followSend.current });
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [conversationId, revision, refresh]);
  const operations = useRef(new Map<string, string>());
  const issues = useIssues();
  async function send(event: React.FormEvent) {
    event.preventDefault();
    if (!conversationId || sending) return;
    const form = event.currentTarget as HTMLFormElement;
    setError(null);
    if (issues.show(collect({ text: textIssue(text, 6000) || textIssue(text.trim(), 6000, "Введите сообщение.") }), form)) return;
    const key = `chat:${conversationId}:${text.trim()}`;
    setSending(true);
    try {
      await request(
        `/conversations/${encodeURIComponent(conversationId)}/messages`,
        {
          method: "POST",
          body: { text: text.trim(), request_id: operationKey(operations.current, key) },
        },
      );
      forgetOperation(operations.current, key);
      setText("");
      followSend.current = true;
      setRefresh((value) => value + 1);
    } catch (failure) {
      forgetOperation(operations.current, key, failure);
      if (!issues.capture(failure, ["text"], form)) setError({ message: errorMessage(failure), reveal: true });
    } finally {
      setSending(false);
    }
  }
  async function regenerate() {
    if (!jobId || !documentKind || regenerating) return;
    const key = `document:${jobId}:${conversationId}:${documentKind}`;
    setRegenerating(true);
    setGenerationQueued(false);
    setError(null);
    try {
      await request(`/jobs/${encodeURIComponent(jobId)}/documents`, {
        method: "POST",
        body: {
          kind: documentKind,
          language: documentKind === "cv" ? "en" : "auto",
          request_id: operationKey(operations.current, key),
          ...(conversationId ? { conversation_id: conversationId } : {}),
          ...(verifyOriginal ? { posting_mode: "verify" } : {}),
          ...(snapshotId ? { snapshot_id: snapshotId } : {}),
        },
      });
      forgetOperation(operations.current, key);
      setGenerationQueued(true);
      onGenerated?.();
    } catch (failure) {
      forgetOperation(operations.current, key, failure);
      setError({ message: errorMessage(failure), reveal: true });
    } finally {
      setRegenerating(false);
    }
  }
  return (
    <section className="chat-panel" aria-label={t("Диалог с агентом")}>
      <header className="chat-heading">
        <div>
          <h3 ref={chatHeading} tabIndex={-1}>{t("Обсудим детали")}</h3>
        </div>
        {onClose && (
          <button
            className="icon-button"
            onClick={onClose}
            aria-label={t("Закрыть диалог")}
          >
            <Icon name="close" />
          </button>
        )}
      </header>
      <p className="muted chat-explanation">
        {t("Расскажите о предпочтениях или уточните факты. Новые сведения нужно подтвердить в профиле перед созданием документов.")}
      </p>
      {error && <Notice reveal={error.reveal ? error.message : false}>{t(error.message)}</Notice>}
      <div ref={messageList} className="messages" role="log" aria-label={t("Сообщения диалога")} aria-relevant="additions text">
        {loading ? (
          <Loading />
        ) : messages.length === 0 ? (
          <div className="chat-empty">
            <Icon name="file" size={28} />
            <p>{t("Здесь сохранится ваш диалог.")}</p>
            <span>
              {t("Например: «Выдели подтверждённый опыт, подходящий вакансии».")}
            </span>
          </div>
        ) : (
          messages.map((message) => (
            <div
              key={message.id}
              className={`message message-${message.role === "user" ? "user" : "assistant"}`}
            >
              <span className="message-author">
                {message.role === "user" ? t("Вы") : t("Помощник")}
              </span>
              <p>{message.text}</p>
              {message.status && message.status !== "ready" && (
                <small>
                  {message.status === "queued"
                    ? t("Ожидает ответа")
                    : message.status === "running"
                      ? t("Помощник готовит ответ")
                      : t("Ответ не получен. Попробуйте отправить сообщение снова.")}
                </small>
              )}
            </div>
          ))
        )}
      </div>
      <form noValidate className="chat-form" onSubmit={send}>
        <label htmlFor={messageInputId}>
          {t("Сообщение агенту")}
        </label>
        <textarea
          id={messageInputId}
          value={text}
          onChange={(event) => { setText(event.target.value); issues.clear("text"); }}
          {...issues.props("text")}
          placeholder={t("Написать сообщение…")}
          rows={3}
          disabled={!conversationId}
        />
        {issues.message("text")}
        <div className="chat-form-bottom">
          <span>{[...text].length}/6000</span>
          <button
            className="button primary"
            disabled={!conversationId || sending}
          >
            {sending ? t("Отправляем…") : t("Отправить")}
            <Icon name="send" size={16} />
          </button>
        </div>
      </form>
      {jobId && documentKind && (
        <div className="chat-regenerate">
          {generationQueued && (
            <span ref={generationStatus} role="status">{t("Повторная генерация запущена.")}</span>
          )}
          <button
            type="button"
            className="button secondary"
            disabled={!conversationId || regenerating}
            onClick={() => void regenerate()}
          >
            <Icon name="refresh" size={16} />
            {regenerating ? t("Создаём заново…") : t("Сгенерировать заново")}
          </button>
        </div>
      )}
    </section>
  );
}
