import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DateTimeFields, formatTime, timeOptions } from "./DateTimeFields";

function Harness({ initial, min, max }: { initial: string; min: string; max: string }) {
  const [v, setV] = useState(initial);
  return (
    <>
      <DateTimeFields label="Departure" value={v} min={min} max={max} onChange={setV} />
      <output data-testid="value">{v}</output>
    </>
  );
}

describe("DateTimeFields", () => {
  it("labels times with AM and PM", () => {
    expect(formatTime("00:00")).toBe("12:00 AM");
    expect(formatTime("09:30")).toBe("9:30 AM");
    expect(formatTime("12:00")).toBe("12:00 PM");
    expect(formatTime("16:00")).toBe("4:00 PM");
    expect(timeOptions(60, "22:00")).toEqual(["22:00", "23:00"]);
  });

  it("splits date and time and offers no past days or hours", async () => {
    const user = userEvent.setup();
    render(<Harness initial="2026-12-26T18:00" min="2026-12-26T18:00" max="2026-12-29T17:00" />);

    await user.click(screen.getByRole("button", { name: "Departure time: 6:00 PM" }));
    const hours = screen.getAllByRole("option").map((o) => o.textContent);
    expect(hours[0]).toBe("6:00 PM");
    expect(hours).not.toContain("5:00 PM");
    expect(hours.at(-1)).toBe("11:00 PM");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Departure date: Sat, Dec 26, 2026/ }));
    expect(screen.getByRole("button", { name: "Fri, Dec 25, 2026" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Wed, Dec 30, 2026" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Previous month" })).toBeDisabled();

    // A later day keeps the chosen hour; the last day moves it back inside the window.
    await user.click(screen.getByRole("button", { name: "Mon, Dec 28, 2026" }));
    expect(screen.getByTestId("value")).toHaveTextContent("2026-12-28T18:00");
    await user.click(screen.getByRole("button", { name: /Departure date/ }));
    await user.click(screen.getByRole("button", { name: "Tue, Dec 29, 2026" }));
    expect(screen.getByTestId("value")).toHaveTextContent("2026-12-29T17:00");

    await user.click(screen.getByRole("button", { name: "Departure time: 5:00 PM" }));
    await user.click(screen.getByRole("option", { name: "9:00 AM" }));
    expect(screen.getByTestId("value")).toHaveTextContent("2026-12-29T09:00");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    // Arrow keys move through the list and Enter picks.
    await user.click(screen.getByRole("button", { name: "Departure time: 9:00 AM" }));
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(screen.getByTestId("value")).toHaveTextContent("2026-12-29T11:00");
  });
});
