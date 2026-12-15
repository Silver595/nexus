import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router";
import { AuthError, changePassword, signIn } from "./api";
import type { Session } from "./api";

export function SignIn({
  onSuccess,
  notice,
}: {
  onSuccess: (session: Session) => void;
  notice: string;
}) {
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const busy = useRef(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current) return;
    const values = new FormData(event.currentTarget);
    const username = String(values.get("username")).trim();
    const password = String(values.get("password"));
    if (!username || !password) {
      setError("Enter your username and password.");
      return;
    }

    busy.current = true;
    setPending(true);
    setError("");
    try {
      onSuccess(await signIn(username, password));
    } catch (failure) {
      if (failure instanceof AuthError && failure.status === 401) {
        setError("Invalid username or password.");
      } else if (failure instanceof AuthError && failure.status === 429) {
        setError("Too many attempts. Try again shortly.");
      } else {
        setError("Could not sign in. Try again.");
      }
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  return (
    <main>
      <h1>NEXUS</h1>
      <h2>Sign in</h2>
      {notice && <p role="status">{notice}</p>}
      <form className="auth-form" onSubmit={(event) => void submit(event)}>
        <label htmlFor="username">Username</label>
        <input
          id="username"
          name="username"
          autoComplete="username"
          maxLength={64}
          required
        />
        <label htmlFor="password">Password</label>
        <div className="password-input">
          <input
            id="password"
            name="password"
            type={visible ? "text" : "password"}
            autoComplete="current-password"
            maxLength={128}
            required
          />
          <button
            type="button"
            aria-controls="password"
            aria-pressed={visible}
            onClick={() => setVisible(!visible)}
          >
            Show password
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={pending}>
          {pending ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}

export function ChangePassword({
  session,
  onDone,
}: {
  session: Session;
  onDone: (message: string) => void;
}) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const busy = useRef(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current) return;
    const values = new FormData(event.currentTarget);
    const current = String(values.get("current"));
    const replacement = String(values.get("replacement"));
    if (replacement !== values.get("confirmation")) {
      setError("The new passwords do not match.");
      return;
    }

    busy.current = true;
    setPending(true);
    setError("");
    try {
      await changePassword(session, current, replacement);
      onDone("Password changed. Sign in again.");
    } catch (failure) {
      if (failure instanceof AuthError && failure.status === 401) {
        onDone("Your session ended. Sign in again.");
      } else if (failure instanceof AuthError && failure.status === 400) {
        setError("Current password is incorrect.");
      } else if (failure instanceof AuthError && failure.status === 429) {
        setError("Too many attempts. Try again shortly.");
      } else {
        setError("Could not change your password. Try again.");
      }
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  return (
    <section className="password-section">
      <h1>Change password</h1>
      <form className="auth-form" onSubmit={(event) => void submit(event)}>
        <label htmlFor="current">Current password</label>
        <input
          id="current"
          name="current"
          type="password"
          autoComplete="current-password"
          maxLength={128}
          required
        />
        <label htmlFor="replacement">New password</label>
        <input
          id="replacement"
          name="replacement"
          type="password"
          autoComplete="new-password"
          minLength={15}
          maxLength={128}
          required
        />
        <label htmlFor="confirmation">Confirm new password</label>
        <input
          id="confirmation"
          name="confirmation"
          type="password"
          autoComplete="new-password"
          minLength={15}
          maxLength={128}
          required
        />
        {error && <p role="alert">{error}</p>}
        <div className="auth-actions">
          <button type="submit" disabled={pending}>
            Change password
          </button>
          <Link to="/">Cancel</Link>
        </div>
      </form>
    </section>
  );
}
