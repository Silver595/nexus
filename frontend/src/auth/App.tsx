import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Route, Routes } from "react-router";
import { Readiness } from "../Readiness";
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
        path="/"
        element={
          session ? (
            <Workspace session={session} onEnd={endSession} />
          ) : (
            signInRoute
          )
        }
      />
      <Route
        path="/account/password"
        element={
          session ? (
            <ChangePassword session={session} onDone={endSession} />
          ) : (
            signInRoute
          )
        }
      />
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
      <nav className="auth-nav" aria-label="Account">
        <Link to="/account/password">Change password</Link>
        <button type="button" disabled={pending} onClick={() => void logout()}>
          Sign out
        </button>
        {error && <p role="alert">{error}</p>}
      </nav>
      <Readiness />
    </>
  );
}
