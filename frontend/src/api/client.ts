import { SseParser } from "./sse";
import type { Message, TraceStep } from "./types";

const TOKEN_KEY = "medinexus.token";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly correlationId?: string,
  ) {
    super(message);
  }
}

// sessionStorage ends with the browser tab, which suits shared hospital computers.
export const devToken = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (value: string) => sessionStorage.setItem(TOKEN_KEY, value),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

// With Entra ID, the token comes from MSAL, which also renews it.
let tokenSource: () => string | null | Promise<string | null> = devToken.get;
export function setTokenSource(source: typeof tokenSource) {
  tokenSource = source;
}

let onSignedOut = () => {};
export function setSignedOutHandler(handler: () => void) {
  onSignedOut = handler;
}

export async function authorization(): Promise<Record<string, string>> {
  const current = await tokenSource();
  return current ? { Authorization: `Bearer ${current}` } : {};
}

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  // The page needs the sign-in settings before it knows who the user is.
  const headers = path.startsWith("/auth/") ? {} : await authorization();
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError("The server can't be reached. Check your connection and try again.", 0);
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) onSignedOut();
    const details = await response.json().catch(() => null);
    const error = details?.error;
    const fields: { field: string; problem: string }[] = Array.isArray(error?.details) ? error.details : [];
    const problems = fields.map((f) => `${f.field.replace(/^body\./, "")}: ${f.problem}`).join("; ");
    throw new ApiError(
      [error?.message ?? "The server didn't answer properly. Try again.", problems].filter(Boolean).join(" "),
      response.status,
      error?.correlation_id,
    );
  }
  return response;
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export async function download(path: string, fileName: string) {
  const url = URL.createObjectURL(await (await send("GET", path)).blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export interface ChatAnswer {
  conversation_id: string;
  message: Message;
}

export async function askQuestion(
  question: string,
  conversationId: string | null,
  onStep: (step: TraceStep) => void,
  signal: AbortSignal,
): Promise<ChatAnswer> {
  const response = await send("POST", "/chat/stream", { question, conversation_id: conversationId }, signal);
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (const event of parser.push(value)) {
      const data = JSON.parse(event.data);
      if (event.name === "step") onStep(data);
      if (event.name === "answer") return data;
      if (event.name === "error") throw new ApiError(data.message, 500, data.correlation_id);
    }
  }
  throw new ApiError("The connection closed before the answer was ready. Try again.", 0);
}
