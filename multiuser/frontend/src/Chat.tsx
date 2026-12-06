import { collect, textIssue, useIssues } from "./formValidation";
import { useEffect, useRef, useId, useState } from "react";
import { errorMessage, forgetOperation, operationKey, request } from "./api";
import { Icon, Loading, Notice } from "./components";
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
  const messageInputId = useId();
  const [conversationId, setConversationId] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [generationQueued, setGenerationQueued] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setConversationId("");
    setMessages([]);
    setText("");
    setGenerationQueued(false);
    setLoading(true);
    setError("");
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
          setError(errorMessage(failure));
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
          setError("");
        }
      })
      .catch((failure) => {
        if (active) setError(errorMessage(failure));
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
    setError("");
    if (issues.show(collect({ text: textIssue(text, 6000) || textIssue(text.trim(), 6000, "Введите сообщение.") }), form)) return;
    const key = `chat:${conversationId}:${text.trim()}`;
    setSending(true);
    setError("");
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
      setRefresh((value) => value + 1);
    } catch (failure) {
      forgetOperation(operations.current, key, failure);
      if (!issues.capture(failure, ["text"], form)) setError(errorMessage(failure));
    } finally {
      setSending(false);
    }
  }
  async function regenerate() {
    if (!jobId || !documentKind || regenerating) return;
    const key = `document:${jobId}:${conversationId}:${documentKind}`;
    setRegenerating(true);
    setGenerationQueued(false);
    setError("");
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
      setError(errorMessage(failure));
    } finally {
      setRegenerating(false);
    }
  }
  return (
    <section className="chat-panel" aria-label="Диалог с агентом">
      <header className="chat-heading">
        <div>
          <h3>Обсудим детали</h3>
        </div>
        {onClose && (
          <button
            className="icon-button"
            onClick={onClose}
            aria-label="Закрыть диалог"
          >
            <Icon name="close" />
          </button>
        )}
      </header>
      <p className="muted chat-explanation">
        Расскажите о предпочтениях или уточните факты. Новые сведения нужно
        подтвердить в профиле перед созданием документов.
      </p>
      {error && <Notice>{error}</Notice>}
      <div className="messages" role="log" aria-label="Сообщения диалога" aria-relevant="additions text">
        {loading ? (
          <Loading />
        ) : messages.length === 0 ? (
          <div className="chat-empty">
            <Icon name="file" size={28} />
            <p>Здесь сохранится ваш диалог.</p>
            <span>
              Например: «Выдели подтверждённый опыт, подходящий вакансии».
            </span>
          </div>
        ) : (
          messages.map((message) => (
            <div
              key={message.id}
              className={`message message-${message.role === "user" ? "user" : "assistant"}`}
            >
              <span className="message-author">
                {message.role === "user" ? "Вы" : "Помощник"}
              </span>
              <p>{message.text}</p>
              {message.status && message.status !== "ready" && (
                <small>
                  {message.status === "queued"
                    ? "Ожидает ответа"
                    : message.status === "running"
                      ? "Помощник готовит ответ"
                      : "Ответ не получен. Попробуйте отправить сообщение снова."}
                </small>
              )}
            </div>
          ))
        )}
      </div>
      <form noValidate className="chat-form" onSubmit={send}>
        <label htmlFor={messageInputId}>
          Сообщение агенту
        </label>
        <textarea
          id={messageInputId}
          value={text}
          onChange={(event) => { setText(event.target.value); issues.clear("text"); }}
          {...issues.props("text")}
          placeholder="Написать сообщение…"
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
            {sending ? "Отправляем…" : "Отправить"}
            <Icon name="send" size={16} />
          </button>
        </div>
      </form>
      {jobId && documentKind && (
        <div className="chat-regenerate">
          {generationQueued && (
            <span role="status">Повторная генерация запущена.</span>
          )}
          <button
            type="button"
            className="button secondary"
            disabled={!conversationId || regenerating}
            onClick={() => void regenerate()}
          >
            <Icon name="refresh" size={16} />
            {regenerating ? "Создаём заново…" : "Сгенерировать заново"}
          </button>
        </div>
      )}
    </section>
  );
}
