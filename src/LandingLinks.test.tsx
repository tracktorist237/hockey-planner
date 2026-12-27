import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { SettingsPage } from "src/SettingsPage";
import { AuthPage } from "src/pages/AuthPage";
import { ThemeProvider } from "src/context/ThemeContext";
import { HOCKEY_PLANNER_LANDING_URL } from "src/constants/links";

const mockUseAuth = jest.fn();

jest.mock("src/hooks/useAuth", () => ({
  useAuth: () => mockUseAuth(),
}));

jest.mock("src/api/version", () => ({
  getVersionInfo: jest.fn().mockResolvedValue({ version: "0.5.0" }),
}));

jest.mock("src/components/MainPageHeader", () => ({
  MainPageHeader: () => null,
}));

jest.mock("src/components/BottomNav", () => ({
  BottomNav: () => null,
}));

const renderWithAppShell = (ui: React.ReactElement) =>
  render(
    <ThemeProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </ThemeProvider>,
  );

beforeEach(() => {
  mockUseAuth.mockReturnValue({
    authLoading: false,
    isAuthenticated: false,
    currentUser: null,
    loginWithPassword: jest.fn(),
    registerWithPassword: jest.fn(),
    forgotPassword: jest.fn(),
    resetPassword: jest.fn(),
  });
});

const expectCanonicalLandingLink = () => {
  const link = screen.getByRole("link", { name: "Сайт Hockey Planner" });
  expect(link).toHaveAttribute("href", HOCKEY_PLANNER_LANDING_URL);
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noreferrer");
};

test("shows the canonical Hockey Planner landing link on login", async () => {
  renderWithAppShell(<AuthPage />);

  expect(await screen.findByRole("status", { name: "Сервер доступен" })).toBeInTheDocument();
  expectCanonicalLandingLink();
});

test("shows the canonical Hockey Planner landing link in authenticated settings", () => {
  mockUseAuth.mockReturnValue({
    currentUser: { id: "user-1", appRole: 0 },
  });

  renderWithAppShell(<SettingsPage />);

  expectCanonicalLandingLink();
});
