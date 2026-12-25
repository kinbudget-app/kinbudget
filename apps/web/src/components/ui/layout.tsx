import type { ReactNode } from "react";

/** A card with a title band. `main` makes the band the accent colour, for the key figure on a screen. */
export function Panel(props: { title: string; main?: boolean; children: ReactNode }) {
  return (
    <section className="card overflow-hidden">
      <h2 className={`px-4 py-3 text-sm ${props.main ? "bg-accent text-accent-ink" : "border-b border-line bg-tint/60"}`}>
        {props.title}
      </h2>
      <div className="p-4">{props.children}</div>
    </section>
  );
}

/** The top of a page: its title, and any controls for the whole page on the right. */
export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1>{title}</h1>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
