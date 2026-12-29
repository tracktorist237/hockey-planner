import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AdminDashboardResponse, getAdminDashboard, getAdminUsers } from "src/api/admin";
import { AdminPage } from "src/pages/AdminPage";
import { AdminDashboardStats } from "./AdminDashboardStats";

jest.mock("src/api/admin");
jest.mock("src/hooks/useAuth", () => ({ useAuth: () => ({ currentUser: null }) }));

const dashboard: AdminDashboardResponse = {
  totalUsers: 127, totalTeams: 16, totalEvents: 124, eventsLast7Days: 18,
  activePushSubscriptions: 73, inactivePushSubscriptions: 14,
  openReports: 12, unreadReports: 3, totalNotifications: 500, failedDeliveries: 7,
  backendVersion: "1.0", environment: "Local", emailConfigured: true,
  pushConfigured: true, imageKitConfigured: true,
};

const stats = (changes: Partial<AdminDashboardResponse> = {}) => (
  <MemoryRouter><AdminDashboardStats dashboard={{ ...dashboard, ...changes }} /></MemoryRouter>
);

test("admin overview uses only the dashboard request and links to the existing user list", async () => {
  const request = getAdminDashboard as jest.MockedFunction<typeof getAdminDashboard>;
  request.mockResolvedValueOnce(dashboard);
  render(
    <MemoryRouter initialEntries={["/admin"]}>
      <Routes>
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/admin/users" element={<h1>Список пользователей</h1>} />
      </Routes>
    </MemoryRouter>
  );
  const summary = await screen.findByRole("region", { name: "Статистика HockeyPlanner" });
  expect(within(summary).getByText("127")).toBeVisible();
  expect(within(summary).getByText("16")).toBeVisible();
  expect(within(summary).getByText("1 значок = 10 чел. · ещё 7 чел.")).toBeVisible();
  expect(screen.getByRole("heading", { name: "Состояние сервиса" })).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
  expect(getAdminUsers).not.toHaveBeenCalled();
  fireEvent.click(within(summary).getByRole("link", { name: "К списку пользователей" }));
  expect(screen.getByRole("heading", { name: "Список пользователей" })).toBeVisible();
});

test("each share has its own population and accessible counts", () => {
  render(stats());
  const events = within(screen.getByRole("region", { name: "Мероприятия" }));
  expect(events.getByRole("img", { name: "Создано за 7 дней — 15%" })).toBeVisible();
  expect(events.getByText("124")).toBeVisible();
  expect(events.getByText("18")).toBeVisible();
  const push = within(screen.getByRole("region", { name: "Push-подписки" }));
  expect(push.getByRole("img", { name: "Активные — 84%" })).toBeVisible();
  expect(push.getByText("87")).toBeVisible();
  expect(push.getByText("73")).toBeVisible();
  const reports = within(screen.getByRole("region", { name: "Открытые обращения" }));
  expect(reports.getByRole("img", { name: "Новые — 25%" })).toBeVisible();
  expect(reports.getByText("12")).toBeVisible();
  expect(reports.getByText("3")).toBeVisible();
});

test("a half percentage point rounds up even when the fraction is not exactly representable", () => {
  render(stats({ totalEvents: 200, eventsLast7Days: 29 }));
  expect(screen.getByRole("img", { name: "Создано за 7 дней — 15%" })).toBeVisible();
});

test("an empty dashboard shows zero counts but no fictitious percentages", () => {
  render(stats({
    totalUsers: 0, totalTeams: 0, totalEvents: 0, eventsLast7Days: 0,
    activePushSubscriptions: 0, inactivePushSubscriptions: 0, openReports: 0, unreadReports: 0,
  }));
  expect(screen.getAllByText("0")).toHaveLength(8);
  expect(screen.queryByText(/значок|%|NaN|Infinity/)).not.toBeInTheDocument();
  expect(screen.getAllByRole("img", { name: "Доля недоступна" })).toHaveLength(3);
});

test("inconsistent snapshots do not produce invalid percentages or hide valid counts", () => {
  render(stats({ openReports: 2, unreadReports: 3, inactivePushSubscriptions: -1 }));
  expect(screen.getAllByRole("img", { name: "Доля недоступна" })).toHaveLength(2);
  expect(screen.getByText("73")).toBeVisible();
  expect(screen.getByText("3")).toBeVisible();
  expect(screen.getByText("15%")).toBeVisible();
  expect(screen.queryByText(/150%|NaN|Infinity/)).not.toBeInTheDocument();
});

test("new data replaces old counts and distinguishes small shares from zero and full coverage", () => {
  const { rerender } = render(stats({ totalUsers: 1, totalEvents: 1000, eventsLast7Days: 1, openReports: 1000, unreadReports: 999 }));
  expect(screen.getByText("1 значок = 1 чел.")).toBeVisible();
  expect(screen.getByText("<1%")).toBeVisible();
  expect(screen.getByText(">99%")).toBeVisible();
  rerender(stats({ totalUsers: 2147483647, eventsLast7Days: 0, unreadReports: 12 }));
  expect(screen.getByText("2 147 483 647")).toBeVisible();
  expect(screen.getByText("1 значок = 200 000 000 чел. · ещё 147 483 647 чел.")).toBeVisible();
  expect(screen.getByRole("img", { name: "Создано за 7 дней — 0%" })).toBeVisible();
  expect(screen.getByRole("img", { name: "Новые — 100%" })).toBeVisible();
  expect(screen.queryByText("1 значок = 1 чел.")).not.toBeInTheDocument();
});
