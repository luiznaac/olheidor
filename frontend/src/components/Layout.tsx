import { NavLink, Outlet } from "react-router-dom";

const NAV = [
  { to: "/", label: "Health", end: true },
  { to: "/watches", label: "Watches", end: false },
  { to: "/subscriptions", label: "Subscriptions", end: false },
  { to: "/scans", label: "Scans", end: false },
];

export function Layout() {
  return (
    <div className="mx-auto min-h-screen max-w-6xl px-4 py-8 pb-20">
      <header className="mb-6 flex items-center justify-between gap-4">
        <h1 className="text-lg font-semibold">olheidor</h1>
        <nav className="flex gap-4 text-sm">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                isActive ? "text-slate-100" : "text-slate-500 hover:text-slate-300"
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <Outlet />
    </div>
  );
}
