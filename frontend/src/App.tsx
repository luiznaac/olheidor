import type { RouteObject } from "react-router-dom";
import { Layout } from "./components/Layout.tsx";
import { Dashboard } from "./pages/Dashboard.tsx";
import { Scans } from "./pages/Scans.tsx";
import { Subscriptions } from "./pages/Subscriptions.tsx";
import { EditWatchPage, NewWatchPage } from "./pages/WatchEditor.tsx";
import { Watches } from "./pages/Watches.tsx";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <Dashboard /> },
      { path: "watches", element: <Watches /> },
      { path: "watches/new", element: <NewWatchPage /> },
      { path: "watches/:watchId", element: <EditWatchPage /> },
      { path: "subscriptions", element: <Subscriptions /> },
      { path: "scans", element: <Scans /> },
    ],
  },
];
