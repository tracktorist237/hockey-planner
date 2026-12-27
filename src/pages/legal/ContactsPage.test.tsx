import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ContactsPage } from "./ContactsPage";

function renderContacts() {
  render(
    <MemoryRouter>
      <ContactsPage />
    </MemoryRouter>,
  );
}

test("links to the two official Hockey Planner accounts in separate tabs", () => {
  renderContacts();

  const social = within(screen.getByRole("region", { name: "Hockey Planner в соцсетях" }));
  expect(social.getAllByRole("link")).toHaveLength(2);
  for (const [name, url] of [
    ["Telegram", "https://t.me/hockeyplanner"],
    ["ВКонтакте", "https://vk.ru/hockeyplanner"],
  ]) {
    const link = social.getByRole("link", { name });
    expect(link).toHaveAttribute("href", url);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  }
});

test("keeps email support and both social links reachable by keyboard", () => {
  renderContacts();

  const support = screen.getByRole("link", { name: "support@hockeyplanner.ru" });
  expect(support).toHaveAttribute("href", "mailto:support@hockeyplanner.ru");
  support.focus();
  userEvent.tab();
  expect(screen.getByRole("link", { name: "Telegram" })).toHaveFocus();
  userEvent.tab();
  expect(screen.getByRole("link", { name: "ВКонтакте" })).toHaveFocus();
});
