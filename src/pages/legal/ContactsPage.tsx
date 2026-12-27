import { LegalLayout, headingStyle, linkStyle, paragraphStyle, sectionStyle, SupportEmail } from "./LegalLayout";

const socialLinks = [
  { name: "Telegram", href: "https://t.me/hockeyplanner" },
  { name: "ВКонтакте", href: "https://vk.ru/hockeyplanner" },
];

export function ContactsPage() {
  return (
    <LegalLayout title="Контакты">
      <section style={sectionStyle}>
        <h2 style={headingStyle}>Служба поддержки</h2>
        <p style={paragraphStyle}>
          Email для обращений пользователей, вопросов по работе сервиса и персональным данным: <SupportEmail />.
        </p>
      </section>

      <section style={sectionStyle} aria-labelledby="social-heading">
        <h2 style={headingStyle} id="social-heading">Hockey Planner в соцсетях</h2>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
          {socialLinks.map(({ name, href }) => (
            <a
              key={href}
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              title={`${name} откроется в новой вкладке`}
              style={{
                ...linkStyle,
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                minHeight: 44,
                padding: "0 12px",
                borderRadius: 999,
                color: "var(--hp-primary-text)",
                background: "var(--hp-primary-soft)",
                textDecoration: "none",
              }}
            >
              {name} <span aria-hidden="true">↗</span>
            </a>
          ))}
        </div>
      </section>

      <section style={sectionStyle}>
        <h2 style={headingStyle}>Форма обратной связи</h2>
        <p style={paragraphStyle}>
          Авторизованные пользователи могут отправить обращение через форму "Сообщить о проблеме" в настройках приложения или на странице входа.
          Такие обращения попадают в административный раздел Hockey Planner.
        </p>
      </section>

      <section style={sectionStyle}>
        <h2 style={headingStyle}>Телефон</h2>
        <p style={paragraphStyle}>
          Телефон службы поддержки будет опубликован на этой странице после утверждения канала телефонной связи.
        </p>
      </section>
    </LegalLayout>
  );
}
