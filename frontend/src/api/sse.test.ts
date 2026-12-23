import { expect, test } from "vitest";
import { SseParser } from "./sse";

test("events are read whole, wherever the text is cut", () => {
  const text = 'event: step\ndata: {"a":1}\n\nevent: answer\ndata: {"b":2}\n\n';
  for (let cut = 0; cut <= text.length; cut++) {
    const parser = new SseParser();
    const events = [...parser.push(text.slice(0, cut)), ...parser.push(text.slice(cut))];
    expect(events).toEqual([
      { name: "step", data: '{"a":1}' },
      { name: "answer", data: '{"b":2}' },
    ]);
  }
});

test("an unfinished event is not returned", () => {
  expect(new SseParser().push("event: answer\ndata: {}")).toEqual([]);
});
