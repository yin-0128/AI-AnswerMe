import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { AnswerText } from "./AnswerText";

test("known labels become numbered buttons and unknown ones stay text", () => {
  const onCite = vi.fn();
  render(<AnswerText text="One [S4]. Two [S9]." labels={["S4"]} onCite={onCite} />);
  screen.getByRole("button", { name: "Show slide 1" }).click();
  expect(onCite).toHaveBeenCalledWith("S4");
  expect(screen.getByText(/\[S9\]/)).toBeTruthy();
});

test("HTML, links and images from the model are never live", () => {
  const text = [
    "<img src=x onerror=alert(1)> <script>alert(1)</script>",
    "[click](https://example.com) ![pic](https://example.com/a.png)",
    "https://example.com",
    String.raw`$$\href{https://example.com}{x}$$`,
  ].join("\n\n");
  const { container } = render(<AnswerText text={text} labels={[]} />);
  expect(container.querySelector("a, img, script, iframe")).toBeNull();
  expect(container.textContent).toContain("click");
});

test("tables, code and formulas are formatted; labels inside code are not", () => {
  const text = "| a | b |\n|---|---|\n| 1 | 2 |\n\n`x[S1]`\n\n\\(n^2\\)";
  const { container } = render(<AnswerText text={text} labels={["S1"]} />);
  expect(container.querySelector(".table table")).toBeTruthy();
  expect(container.querySelector("code")?.textContent).toBe("x[S1]");
  expect(container.querySelector(".katex")).toBeTruthy();
});
