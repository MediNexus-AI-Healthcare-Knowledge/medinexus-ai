import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, askQuestion } from "../api/client";
import type { Conversation, Message, TraceStep } from "../api/types";
import { Answer } from "../components/Answer";
import { ErrorNotice } from "../components/Notice";

const EXAMPLES = [
  "When must the rapid response team be called after a positive sepsis screen?",
  "Is prior authorization required for an outpatient MRI?",
  "Which documents cover hand hygiene?",
];

export function AssistantPage() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [steps, setSteps] = useState<TraceStep[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const request = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const busy = steps !== null;

  const loadConversations = useCallback(() => {
    api<Conversation[]>("GET", "/conversations").then(setConversations, setError);
  }, []);

  useEffect(() => {
    loadConversations();
    return () => request.current?.abort();
  }, [loadConversations]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages, steps]);

  function startNew() {
    setConversationId(null);
    setMessages([]);
    setError(null);
  }

  async function openConversation(id: string) {
    setError(null);
    try {
      const detail = await api<{ messages: Message[] }>("GET", `/conversations/${id}`);
      setConversationId(id);
      setMessages(detail.messages);
    } catch (problem) {
      setError(problem);
    }
  }

  async function ask(text: string) {
    const asked = text.trim();
    if (asked.length < 2 || busy) return;
    const controller = new AbortController();
    request.current = controller;
    const pending: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: asked,
      outcome: null,
      generated_by: null,
      citations: null,
      notices: null,
      actions: null,
      trace: null,
    };
    setMessages((current) => [...current, pending]);
    setQuestion("");
    setError(null);
    setSteps([]);
    try {
      const onStep = (step: TraceStep) => setSteps((current) => [...(current ?? []), step]);
      const answer = await askQuestion(asked, conversationId, onStep, controller.signal);
      setConversationId(answer.conversation_id);
      setMessages((current) => [...current, answer.message]);
      loadConversations();
    } catch (problem) {
      if (controller.signal.aborted) return;
      // Give the question back, so that it can be sent again.
      setMessages((current) => current.filter((m) => m.id !== pending.id));
      setQuestion(asked);
      setError(problem);
    } finally {
      if (!controller.signal.aborted) setSteps(null);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  function submitOnEnter(event: KeyboardEvent) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void ask(question);
    }
  }

  return (
    <div className="assistant">
      <aside aria-label="Conversations">
        <button type="button" onClick={startNew} disabled={busy}>
          New conversation
        </button>
        <ul>
          {conversations.map((conversation) => (
            <li key={conversation.id}>
              <button
                type="button"
                className="quiet"
                aria-current={conversation.id === conversationId}
                disabled={busy}
                onClick={() => openConversation(conversation.id)}
              >
                {conversation.title}
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <main className="chat">
        <div className="messages">
          {messages.length === 0 && !busy && (
            <div className="welcome">
              <h1>Ask about a guideline, policy or procedure</h1>
              <p>Answers come only from approved, current documents that you can access.</p>
              <ul>
                {EXAMPLES.map((example) => (
                  <li key={example}>
                    <button type="button" className="example" onClick={() => ask(example)}>
                      {example}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {messages.map((message) =>
            message.role === "user" ? (
              <p className="question" key={message.id}>
                {message.content}
              </p>
            ) : (
              <Answer key={message.id} message={message} />
            ),
          )}
          {steps && (
            <p className="progress" role="status">
              {steps.at(-1)?.action ?? "Reading your question"}…
            </p>
          )}
          <ErrorNotice error={error} />
          <div ref={end} />
        </div>

        <form onSubmit={submit}>
          <label htmlFor="question" className="visually-hidden">
            Your question
          </label>
          <textarea
            id="question"
            rows={2}
            maxLength={2000}
            placeholder="Ask a question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={submitOnEnter}
          />
          <button type="submit" disabled={busy || question.trim().length < 2}>
            Ask
          </button>
        </form>
        <p className="muted disclaimer">
          This assistant doesn't diagnose or decide treatment. Don't enter patient details.
        </p>
      </main>
    </div>
  );
}
