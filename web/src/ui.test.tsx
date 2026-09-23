import { expect, test } from "vitest";
import { roundUp } from "./pages/usage";
import { ago } from "./ui";

test("times are shown in the largest unit that fits", () => {
  const now = Date.parse("2030-01-10T12:00:00Z");
  expect(ago("2030-01-10T11:59:30Z", now)).toBe("just now");
  expect(ago("2030-01-10T12:00:05Z", now)).toBe("just now");
  expect(ago("2030-01-10T11:58:59Z", now)).toBe("1 minute ago");
  expect(ago("2030-01-10T09:00:00Z", now)).toBe("3 hours ago");
  expect(ago("2030-01-07T12:00:00Z", now)).toBe("3 days ago");
});

test("the chart scale ends at a round number", () => {
  expect([0, 1, 7, 2460, 5000, 5001].map(roundUp)).toEqual([1, 1, 10, 5000, 5000, 10000]);
});
