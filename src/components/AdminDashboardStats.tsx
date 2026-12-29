import { Link } from "react-router-dom";
import type { AdminDashboardResponse } from "src/api/admin";
import "./AdminDashboardStats.css";

const numbers = new Intl.NumberFormat("ru-RU");
const isCount = (value: number) => Number.isSafeInteger(value) && value >= 0;
const count = (value: number) => isCount(value) ? numbers.format(value) : "—";

function UserPictogram({ users }: { users: number }) {
  if (!isCount(users) || users === 0) return null;

  // Keep the grid within two rows of ten. Show the remainder explicitly.
  const scale = 10 ** Math.max(0, Math.floor(Math.log10(users / 20)));
  const unit = [scale, 2 * scale, 5 * scale].find(step => 20 * step >= users) ?? 10 * scale;
  const remainder = users % unit;
  return (
    <div className="hp-stats-roster" aria-hidden="true">
      <div className="hp-stats-jerseys">
        {Array.from({ length: Math.floor(users / unit) }, (_, index) => (
          <svg key={index} viewBox="0 0 24 24" fill="currentColor">
            <path d="M8 2a4 4 0 0 0 8 0l5 2 3 8-4 1.5-1-3V22H5V10.5l-1 3L0 12l3-8Z" />
            <path d="M5 18h14" stroke="#2868b5" strokeWidth="2" />
          </svg>
        ))}
      </div>
      <span>1 значок = {count(unit)} чел.{remainder > 0 && ` · ещё ${count(remainder)} чел.`}</span>
    </div>
  );
}

function Breakdown({ title, total, part, label, tone }: {
  title: string;
  total: number;
  part: number;
  label: string;
  tone: "primary" | "success" | "purple";
}) {
  // The backend reads the counters separately. Don't invent a ratio if they disagree.
  const valid = isCount(part) && isCount(total) && total > 0 && part <= total;
  const percent = valid ? (part / total) * 100 : 0;
  const share = percent > 0 && percent < 1 ? "<1%" : percent > 99 && percent < 100 ? ">99%" : `${Math.round(percent)}%`;

  return (
    <section className="hp-stats-card hp-stats-breakdown" aria-label={title}>
      <h2>{title}</h2>
      <div className="hp-stats-detail">
        <div className="hp-stats-ring" style={{ color: `var(--hp-${tone})` }} role="img"
          aria-label={valid ? `${label} — ${share}` : "Доля недоступна"}>
          <svg viewBox="0 0 40 40" fill="none" strokeWidth="4" aria-hidden="true">
            <circle cx="20" cy="20" r="17" stroke="var(--hp-border)" />
            {valid && <circle cx="20" cy="20" r="17" stroke="currentColor" pathLength="100"
              transform="rotate(-90 20 20)" strokeDasharray={`${percent} 100`} />}
          </svg>
          <strong>{valid ? share : "—"}</strong>
        </div>
        <dl>
          <div><dt>Всего</dt><dd>{count(total)}</dd></div>
          <div><dt><span className="hp-stats-key" style={{ background: `var(--hp-${tone})` }} />{label}</dt><dd>{count(part)}</dd></div>
        </dl>
      </div>
    </section>
  );
}

export function AdminDashboardStats({ dashboard }: { dashboard: AdminDashboardResponse }) {
  const { totalUsers, totalTeams, activePushSubscriptions, inactivePushSubscriptions } = dashboard;
  const subscriptions = isCount(activePushSubscriptions) && isCount(inactivePushSubscriptions)
    ? activePushSubscriptions + inactivePushSubscriptions
    : NaN;

  return (
    <section className="hp-stats" aria-label="Статистика HockeyPlanner">
      <div className="hp-stats-card hp-stats-users">
        <div>
          <h2>Пользователи</h2>
          <strong className="hp-stats-total">{count(totalUsers)}</strong>
          <Link to="/admin/users">К списку пользователей <span aria-hidden="true">→</span></Link>
        </div>
        <UserPictogram users={totalUsers} />
      </div>
      <div className="hp-stats-card hp-stats-teams">
        <div>
          <h2>Команды</h2>
          <strong className="hp-stats-total">{count(totalTeams)}</strong>
        </div>
        <svg viewBox="0 0 72 80" fill="none" aria-hidden="true">
          <path d="M36 4 66 14v23c0 18-12 30-30 39C18 67 6 55 6 37V14Z" fill="var(--hp-primary-soft)" stroke="var(--hp-primary)" strokeWidth="3" />
          <path d="m23 24 22 28h8M49 24 27 52h-8" stroke="var(--hp-primary-text)" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M32 57h8" stroke="var(--hp-primary-text)" strokeWidth="5" strokeLinecap="round" />
        </svg>
      </div>
      <Breakdown title="Мероприятия" total={dashboard.totalEvents} part={dashboard.eventsLast7Days}
        label="Создано за 7 дней" tone="primary" />
      <Breakdown title="Push-подписки" total={subscriptions} part={activePushSubscriptions}
        label="Активные" tone="success" />
      <Breakdown title="Открытые обращения" total={dashboard.openReports} part={dashboard.unreadReports}
        label="Новые" tone="purple" />
    </section>
  );
}
