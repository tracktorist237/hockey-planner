import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { getEvents } from "src/api/events";
import { getTeam, getTeamMembers, getTeamNews, updateTeam } from "src/api/teams";
import { UserRole } from "src/constants/roles";
import { TeamDto, TeamVisibility } from "src/types/teams";
import { TeamDetailsPage } from "./TeamDetailsPage";
import { TeamManagePage } from "./TeamManagePage";

jest.mock("src/api/teams");
jest.mock("src/api/events");
jest.mock("src/components/NotificationBell", () => ({ NotificationBell: () => null }));
jest.mock("./TeamExternalLeagueSettings", () => ({ TeamExternalLeagueSettings: () => null }));

const user = { id: "u", role: UserRole.Player, firstName: null, lastName: null, jerseyNumber: null };
const region = { name: "Заполненность профиля команды" };

function openTeam(myRole: TeamDto["myRole"], path = "/teams/t") {
  const team: TeamDto = {
    id: "t", name: "ХК Пример", visibility: TeamVisibility.Public,
    createdByUserId: "owner", membersCount: 2, myRole,
  };
  jest.mocked(getTeam).mockResolvedValue(team);
  jest.mocked(getTeamMembers).mockResolvedValue([]);
  jest.mocked(getTeamNews).mockResolvedValue([]);
  jest.mocked(getEvents).mockResolvedValue({ events: [] });
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/teams/:id" element={
          <TeamDetailsPage currentUser={user} currentTeamId={null} onTeamChange={jest.fn()} />
        } />
        <Route path="/teams/:id/manage" element={<TeamManagePage currentUser={user} />} />
      </Routes>
    </MemoryRouter>,
  );
  return team;
}

test.each([1, 2])("team manager (role %i) sees the summary and can open the checklist", async role => {
  openTeam(role);
  const compact = within(await screen.findByRole("region", region));
  expect(compact.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "1");
  expect(compact.queryByRole("list")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Настройки" }));
  const checklist = await screen.findByRole("list", { name: "Поля профиля" });
  expect(within(checklist).getAllByRole("listitem")).toHaveLength(5);
});

test.each([3, null])("member or guest (role %s) cannot see the summary", async role => {
  openTeam(role);
  await screen.findByRole("heading", { name: "ХК Пример" });
  expect(screen.queryByRole("region", region)).not.toBeInTheDocument();
});

test.each([3, null])("direct settings link hides the checklist from role %s", async role => {
  openTeam(role, "/teams/t/manage");
  await screen.findByText("Недостаточно прав");
  expect(screen.queryByRole("region", region)).not.toBeInTheDocument();
});

test("the checklist reflects the server response, including after a failed save", async () => {
  const team = openTeam(2, "/teams/t/manage");
  const profile = within(await screen.findByRole("region", region));
  const progress = () => profile.getByRole("progressbar");
  const save = () => fireEvent.click(screen.getByRole("button", { name: "Сохранить профиль" }));
  jest.mocked(updateTeam)
    .mockRejectedValueOnce(new Error("Ошибка сохранения"))
    .mockResolvedValueOnce({ ...team, description: "Наша команда", avatarUrl: "/logo.jpg" });

  fireEvent.change(screen.getByPlaceholderText("Описание команды"), { target: { value: "Наша команда" } });
  expect(progress()).toHaveAttribute("aria-valuenow", "1");
  save();
  await screen.findByText("Ошибка сохранения");
  expect(progress()).toHaveAttribute("aria-valuenow", "1");
  save();
  await screen.findByText("Команда обновлена.");
  expect(progress()).toHaveAttribute("aria-valuenow", "3");
  expect(profile.getByText("✓ Аватар")).toBeInTheDocument();
});
