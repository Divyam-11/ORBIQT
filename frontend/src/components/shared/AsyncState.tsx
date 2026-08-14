import type { ReactNode } from "react";

type AsyncStateProps = {
  title: string;
  body: string;
  icon?: ReactNode;
  action?: ReactNode;
  tone?: "neutral" | "error" | "loading";
};

export default function AsyncState({ title, body, icon, action, tone = "neutral" }: AsyncStateProps) {
  return (
    <section className={`analytics-state analytics-state-${tone}`} aria-live={tone === "loading" ? "polite" : undefined}>
      {icon && <div className="analytics-state-icon" aria-hidden="true">{icon}</div>}
      <div>
        <h2>{title}</h2>
        <p>{body}</p>
        {action && <div className="analytics-state-action">{action}</div>}
      </div>
    </section>
  );
}
