import { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { cx } from "./ui";

const NAV = [
  { to: "/", label: "Data", icon: "M4 7h16M4 12h16M4 17h10" },
  { to: "/validate", label: "Validate", icon: "M5 13l4 4L19 7" },
  { to: "/generate", label: "Generate", icon: "M13 2L3 14h7l-1 8 10-12h-7l1-8z" },
  { to: "/viewer", label: "Viewer", icon: "M4 5h16v14H4zM4 10h16M10 10v9" },
  { to: "/optimizer", label: "Optimizer", icon: "M4 19V5m0 14h16M8 16l3-5 3 3 4-7" },
  { to: "/absence", label: "Absence", icon: "M12 8v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" },
  { to: "/benchmark", label: "Benchmark", icon: "M5 20V10m7 10V4m7 16v-7" },
];

function Icon({ path }: { path: string }) {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d={path} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Layout({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const current = NAV.find((item) =>
    item.to === "/" ? location.pathname === "/" : location.pathname.startsWith(item.to),
  );

  return (
    <div className="min-h-screen bg-surface text-slate-800">
      <aside
        className={cx(
          "fixed inset-y-0 left-0 z-30 w-60 transform bg-ink text-slate-300 transition-transform lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex h-16 items-center gap-2.5 border-b border-white/10 px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500 text-sm font-bold text-white">
            TS
          </div>
          <div>
            <p className="text-sm font-semibold text-white">Timetable Studio</p>
            <p className="text-[10px] uppercase tracking-wider text-slate-400">CSP scheduler</p>
          </div>
        </div>
        <nav className="space-y-1 px-3 py-4">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                cx(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                  isActive
                    ? "bg-white/10 font-medium text-white"
                    : "text-slate-400 hover:bg-white/5 hover:text-slate-200",
                )
              }
            >
              <Icon path={item.icon} />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="absolute inset-x-0 bottom-0 border-t border-white/10 p-4 text-[11px] leading-relaxed text-slate-500">
          <p className="font-medium text-slate-400">Hard constraints never traded</p>
          <p className="mt-1">Supabase · FastAPI · CSP backtracking · GA</p>
          <a href="/api/docs" className="mt-2 inline-block text-indigo-400 hover:text-indigo-300">
            API docs →
          </a>
        </div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-20 bg-slate-900/40 lg:hidden" onClick={() => setOpen(false)} />
      )}

      <div className="lg:pl-60">
        <header className="sticky top-0 z-10 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur lg:px-8">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setOpen(true)}
              className="rounded-lg border border-slate-200 p-2 text-slate-600 lg:hidden"
              aria-label="Open navigation"
            >
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
              </svg>
            </button>
            <div>
              <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Automated Timetable & Classroom Allocation
              </p>
              <p className="text-sm font-semibold text-slate-800">{current?.label ?? "Overview"}</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 sm:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              CSP engine online
            </span>
            <a
              href="/login"
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              Sign in
            </a>
          </div>
        </header>
        <main className="mx-auto max-w-[1500px] px-4 py-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
