import { expect, test } from "vitest";
import { duration, percent, words } from "./format";

test("values that don't exist are not shown as zero", () => {
  expect(duration(null)).toBe("No data");
  expect(percent(0, 0)).toBe("No data");
  expect(percent(0, 4)).toBe("0%");
});

test("durations and names are readable", () => {
  expect(duration(840)).toBe("840 ms");
  expect(duration(1250)).toBe("1.3 s");
  expect(words("chat.completed")).toBe("Chat completed");
});
