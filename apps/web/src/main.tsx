import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { useTranslation } from "react-i18next";
import { BrowserRouter, Link, Route, Routes } from "react-router";
import { ApiError, queryClient, useGet } from "./api/client";
import { Shell } from "./components/Shell";
import { Problem } from "./components/ui";
import "./i18n";
import "./index.css";
import { Budget } from "./pages/Budget";
import { Categories } from "./pages/Categories";
import { Dashboard } from "./pages/Dashboard";
import { Documents } from "./pages/Documents";
import { Login } from "./pages/Login";
import { Plugins } from "./pages/Plugins";
import { Settings } from "./pages/Settings";
import { StatementPage } from "./pages/StatementPage";
import { Transactions } from "./pages/Transactions";

// The chart library is large, so it is loaded only when this page is opened.
const Analytics = lazy(() => import("./pages/Analytics"));
const Utilities = lazy(() => import("./pages/Utilities"));

function App() {
  const { t } = useTranslation();
  const me = useGet<{ username: string }>("/auth/me");
  if (me.isPending) return null;
  if (me.error instanceof ApiError && me.error.status === 401) return <Login />;
  if (me.error && !me.data) {
    return (
      <main className="mx-auto max-w-md space-y-4 p-6">
        <Problem error={me.error} />
        <button className="btn" onClick={() => void me.refetch()}>
          {t("common.retry")}
        </button>
      </main>
    );
  }
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="transactions" element={<Transactions />} />
        <Route path="budget" element={<Budget />} />
        <Route
          path="analytics"
          element={
            <Suspense fallback={<p className="text-soft">{t("common.loading")}</p>}>
              <Analytics />
            </Suspense>
          }
        />
        <Route
          path="utilities"
          element={
            <Suspense fallback={<p className="text-soft">{t("common.loading")}</p>}>
              <Utilities />
            </Suspense>
          }
        />
        <Route path="documents" element={<Documents />} />
        <Route path="documents/:id" element={<StatementPage />} />
        <Route path="categories" element={<Categories />} />
        <Route path="plugins" element={<Plugins />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Missing />} />
      </Route>
    </Routes>
  );
}

function Missing() {
  const { t } = useTranslation();
  return (
    <p>
      {t("common.notFound")}{" "}
      <Link className="link" to="/">
        {t("common.home")}
      </Link>
    </p>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
