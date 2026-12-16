import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Outlet, Route, Routes } from "react-router";
import { Categories } from "../assets/Categories";
import { AssetDetail } from "../assets/Detail";
import { AssetEditor } from "../assets/Editor";
import { AssetsList } from "../assets/List";
import { CredentialDetail, NewCredential } from "../credentials/Detail";
import { CredentialsList } from "../credentials/List";
import { AllocationReports } from "../people/Allocations";
import { Directory } from "../people/Directory";
import { PersonDetail, PersonEditor } from "../people/People";
import { References } from "../people/References";
import { AssetExport, TransferJob, Transfers } from "../spreadsheets/Transfers";
import { AuthError, getSession, sessionKey, signOut } from "./api";
import type { Session } from "./api";
import { ChangePassword, SignIn } from "./Forms";

export function App() {
  const queries = useQueryClient();
  const [notice, setNotice] = useState("");
  const auth = useQuery({
    queryKey: sessionKey,
    queryFn: ({ signal }) => getSession(signal),
    staleTime: 30_000,
    retry: false,
  });

  useEffect(() => {
    if (auth.data === null) queries.removeQueries({ queryKey: ["inventory"] });
  }, [auth.data, queries]);

  const expires = auth.data?.expires_at;
  useEffect(() => {
    if (!expires) return;
    const timer = window.setTimeout(
      () => {
        setNotice("Your session ended. Sign in again.");
        void queries.cancelQueries({ queryKey: sessionKey }, { revert: false });
        queries.setQueryData(sessionKey, null);
      },
      Math.max(0, Date.parse(expires) - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [expires, queries]);

  if (auth.data === undefined) {
    return (
      <main>
        <h1>NEXUS</h1>
        <p role="status">
          {auth.isError ? "Could not check your session." : "Checking session…"}
        </p>
        {auth.isError && (
          <button onClick={() => void auth.refetch()}>Try again</button>
        )}
      </main>
    );
  }

  function endSession(message: string) {
    setNotice(message);
    void queries.cancelQueries({ queryKey: sessionKey }, { revert: false });
    queries.setQueryData(sessionKey, null);
  }

  const session = auth.data;
  const signInRoute = <Navigate to="/sign-in" replace />;
  return (
    <Routes>
      <Route
        path="/sign-in"
        element={
          session ? (
            <Navigate to="/" replace />
          ) : (
            <SignIn
              notice={notice}
              onSuccess={(value) => {
                setNotice("");
                void queries.cancelQueries(
                  { queryKey: sessionKey },
                  { revert: false },
                );
                queries.setQueryData(sessionKey, value);
              }}
            />
          )
        }
      />
      <Route
        element={
          session ? (
            <Workspace session={session} onEnd={endSession} />
          ) : (
            signInRoute
          )
        }
      >
        <Route path="/" element={<Navigate to="/assets" replace />} />
        <Route path="/assets" element={<AssetsList />} />
        <Route path="/assets/new" element={<AssetEditor />} />
        <Route path="/assets/imports" element={<Transfers />} />
        <Route path="/assets/imports/:id" element={<TransferJob />} />
        <Route path="/assets/export" element={<AssetExport />} />
        <Route path="/assets/:id" element={<AssetDetail />} />
        <Route path="/assets/:id/edit" element={<AssetEditor />} />
        <Route path="/credentials" element={<CredentialsList />} />
        <Route path="/credentials/new" element={<NewCredential />} />
        <Route path="/credentials/:id" element={<CredentialDetail />} />
        <Route path="/people" element={<Directory />} />
        <Route path="/people/new" element={<PersonEditor />} />
        <Route path="/people/references" element={<References />} />
        <Route path="/people/reports" element={<AllocationReports />} />
        <Route path="/people/imports" element={<Transfers target="people" />} />
        <Route
          path="/people/imports/:id"
          element={<TransferJob target="people" />}
        />
        <Route path="/people/:id" element={<PersonDetail />} />
        <Route path="/people/:id/edit" element={<PersonEditor />} />
        <Route path="/categories" element={<Categories />} />
        <Route
          path="/account/password"
          element={
            session && <ChangePassword session={session} onDone={endSession} />
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function Workspace({
  session,
  onEnd,
}: {
  session: Session;
  onEnd: (message: string) => void;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const busy = useRef(false);

  async function logout() {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setError("");
    try {
      await signOut(session);
      onEnd("");
    } catch (failure) {
      if (failure instanceof AuthError && failure.status === 401) {
        onEnd("Your session ended. Sign in again.");
      } else {
        setError("Could not sign out. Try again.");
      }
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  return (
    <>
      <a className="skip-link" href="#workspace">
        Skip to content
      </a>
      <header className="workspace-header">
        <div className="workspace-bar">
          <Link className="brand" to="/assets">
            NEXUS
          </Link>
          <nav className="workspace-nav" aria-label="Inventory">
            <NavLink to="/assets">Assets</NavLink>
            <NavLink to="/categories">Categories</NavLink>
            <NavLink to="/people">People</NavLink>
            <NavLink to="/credentials">Credentials</NavLink>
          </nav>
          <nav className="workspace-nav account-nav" aria-label="Account">
            <NavLink to="/account/password">Change password</NavLink>
            <button
              className="secondary"
              type="button"
              disabled={pending}
              onClick={() => void logout()}
            >
              Sign out
            </button>
          </nav>
        </div>
      </header>
      <main className="inventory" id="workspace" tabIndex={-1}>
        {error && <p role="alert">{error}</p>}
        <Outlet context={{ session, onEnd }} />
      </main>
    </>
  );
}
