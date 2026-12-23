import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { getCurrentAuthUser } from "src/api/auth";
import { getEvents } from "src/api/events";
import { getMyTeams } from "src/api/teams";
import { getUserById, updateUser, User as ProfileUser } from "src/api/users";
import { UserRole } from "src/constants/roles";
import { AuthProvider, useAuthContext } from "src/context/AuthContext";
import { User } from "src/types/user";
import { UpdateUserPage } from "src/UpdateUserPage";
import { EventsListPage } from "./EventsListPage";

jest.mock("src/api/auth", () => ({
  ...jest.requireActual("src/api/auth"),
  getCurrentAuthUser: jest.fn(),
}));
jest.mock("src/api/events", () => ({ getEvents: jest.fn() }));
jest.mock("src/api/teams", () => ({ getMyTeams: jest.fn() }));
jest.mock("src/api/users", () => ({ getUserById: jest.fn(), updateUser: jest.fn() }));
jest.mock("src/components/MainPageHeader", () => ({ MainPageHeader: () => null }));

const placeholderUser: User = {
  id: "current-player",
  firstName: "Новый",
  lastName: "Игрок",
  jerseyNumber: null,
  role: UserRole.Player,
};

const ownProfile: ProfileUser = {
  id: placeholderUser.id,
  firstName: "Новый",
  lastName: "Игрок",
  fullName: "Игрок Новый",
  primaryPosition: 3,
  handedness: 2,
  role: 3,
  createdAt: "2026-01-01T00:00:00Z",
  updatedAt: null,
};

const reminderButton = { name: "Заполнить профиль" };
const reminderText = "Укажите своё имя и фамилию в профиле.";
const emptyList = { name: "Нет предстоящих мероприятий" };

function EventsPage({ currentUser }: { currentUser: User | null }) {
  return (
    <EventsListPage
      currentUser={currentUser}
      currentTeamId={null}
      currentTeamName={null}
      onTeamChange={() => {}}
    />
  );
}

function EventsFromAuth() {
  const { currentUser, authLoading } = useAuthContext();
  return authLoading ? null : <EventsPage currentUser={currentUser} />;
}

function CurrentPath() {
  const { pathname, search } = useLocation();
  return <output aria-label="Текущий маршрут">{pathname}{search}</output>;
}

function renderProfileFlow() {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={["/events"]}>
        <CurrentPath />
        <Routes>
          <Route path="/events" element={<EventsFromAuth />} />
          <Route path="/users/:id/edit" element={<UpdateUserPage />} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>,
  );
}

beforeEach(() => {
  jest.clearAllMocks();
  (getEvents as jest.MockedFunction<typeof getEvents>).mockResolvedValue({ events: [] });
  (getMyTeams as jest.MockedFunction<typeof getMyTeams>).mockResolvedValue([]);
  (getCurrentAuthUser as jest.MockedFunction<typeof getCurrentAuthUser>).mockResolvedValue(placeholderUser);
  (getUserById as jest.MockedFunction<typeof getUserById>).mockResolvedValue(ownProfile);
});

afterEach(() => {
  localStorage.clear();
  jest.useRealTimers();
});

test("shows one reminder after normalizing both fields and keeps both event views available", async () => {
  render(
    <MemoryRouter>
      <EventsPage currentUser={{ ...placeholderUser, firstName: "  нОвЫй ", lastName: "\tИгрОК  " }} />
    </MemoryRouter>,
  );

  expect(await screen.findByRole("heading", emptyList)).toBeVisible();
  expect(screen.getByText(reminderText)).toBeVisible();
  expect(screen.getByRole("button", reminderButton)).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: "Календарём" }));
  expect(screen.getByText("Нет событий")).toBeVisible();
  expect(screen.getByRole("button", reminderButton)).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: "Списком" }));
  expect(screen.getByRole("heading", emptyList)).toBeVisible();
});

test.each<[string, User | null]>([
  ["the current user is missing", null],
  ["the user ID is empty", { ...placeholderUser, id: "" }],
  ["the first name is missing", { ...placeholderUser, firstName: null }],
  ["the last name is missing", { ...placeholderUser, lastName: null }],
  ["the names are reversed", { ...placeholderUser, firstName: "Игрок", lastName: "Новый" }],
  ["only the first name matches", { ...placeholderUser, lastName: "Петров" }],
  ["only the last name matches", { ...placeholderUser, firstName: "Иван" }],
  ["a longer name contains the placeholder", { ...placeholderUser, lastName: "Игроков" }],
  ["only the full name matches", { ...placeholderUser, firstName: "Иван", lastName: "Петров", fullName: "Новый Игрок" }],
])("hides the reminder when %s", async (_case, currentUser) => {
  render(<MemoryRouter><EventsPage currentUser={currentUser} /></MemoryRouter>);

  expect(await screen.findByRole("heading", emptyList)).toBeVisible();
  expect(screen.queryByText(reminderText)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", reminderButton)).not.toBeInTheDocument();
});

test("opens the current user's edit form by keyboard and shows the reminder again after cancellation", async () => {
  renderProfileFlow();

  const button = await screen.findByRole("button", reminderButton);
  screen.getByRole("button", { name: "Календарём" }).focus();
  userEvent.tab();
  expect(button).toHaveFocus();
  await act(async () => {
    await userEvent.keyboard("{Enter}");
  });

  const cancel = await screen.findByRole("button", { name: "Отмена" });
  expect(screen.getByLabelText("Текущий маршрут").textContent).toBe("/users/current-player/edit?next=%2Fevents");
  expect(getUserById).toHaveBeenCalledWith(placeholderUser.id);
  fireEvent.click(cancel);

  expect(await screen.findByRole("heading", emptyList)).toBeVisible();
  expect(screen.getByLabelText("Текущий маршрут")).toHaveTextContent(/^\/events$/);
  expect(screen.getByRole("button", reminderButton)).toBeVisible();
  expect(updateUser).not.toHaveBeenCalled();
});

test("hides the reminder on return after saving the updated current user", async () => {
  jest.useFakeTimers();
  (updateUser as jest.MockedFunction<typeof updateUser>).mockResolvedValue({
    ...ownProfile,
    firstName: "Иван",
    lastName: "Петров",
    fullName: "Петров Иван",
  });
  renderProfileFlow();

  fireEvent.click(await screen.findByRole("button", reminderButton));
  fireEvent.change(await screen.findByPlaceholderText("Введите имя"), { target: { value: "Иван" } });
  fireEvent.change(screen.getByPlaceholderText("Введите фамилию"), { target: { value: "Петров" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));

  expect(await screen.findByText(/Профиль обновлён/)).toBeVisible();
  expect(updateUser).toHaveBeenCalledWith(
    placeholderUser.id,
    expect.objectContaining({ firstName: "Иван", lastName: "Петров" }),
  );
  act(() => {
    jest.advanceTimersByTime(700);
  });

  expect(await screen.findByRole("heading", emptyList)).toBeVisible();
  expect(screen.getByLabelText("Текущий маршрут")).toHaveTextContent(/^\/events$/);
  expect(screen.queryByText(reminderText)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", reminderButton)).not.toBeInTheDocument();
});

test("reacts to updated currentUser fields while the events page stays mounted", async () => {
  const { rerender } = render(<MemoryRouter><EventsPage currentUser={placeholderUser} /></MemoryRouter>);
  expect(await screen.findByRole("heading", emptyList)).toBeVisible();
  expect(screen.getByRole("button", reminderButton)).toBeVisible();

  rerender(<MemoryRouter><EventsPage currentUser={{ ...placeholderUser, firstName: "Иван" }} /></MemoryRouter>);

  expect(screen.queryByText(reminderText)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", reminderButton)).not.toBeInTheDocument();
  expect(getEvents).toHaveBeenCalledTimes(1);
  expect(getMyTeams).toHaveBeenCalledTimes(1);
});
