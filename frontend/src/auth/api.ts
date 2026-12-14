export type Session = {
  username: string;
  csrf_token: string;
  expires_at: string;
};

export const sessionKey = ["session"] as const;

export class AuthError extends Error {
  constructor(readonly status: number) {
    super("Authentication request failed");
  }
}

export async function getSession(signal: AbortSignal): Promise<Session | null> {
  const response = await fetch("/api/v1/auth/me", {
    signal,
    cache: "no-store",
  });
  if (response.status === 401) return null;
  if (!response.ok) throw new AuthError(response.status);
  return readSession(response);
}

async function readSession(response: Response): Promise<Session> {
  const session: Session | null = await response.json();
  if (
    typeof session?.username !== "string" ||
    typeof session.csrf_token !== "string" ||
    typeof session.expires_at !== "string" ||
    !Number.isFinite(Date.parse(session.expires_at))
  ) {
    throw new Error("Invalid session response");
  }
  return session;
}

async function post(
  action: string,
  payload?: Record<string, string>,
  csrf?: string,
): Promise<Response> {
  const headers = new Headers();
  if (payload) headers.set("Content-Type", "application/json");
  if (csrf) headers.set("X-CSRF-Token", csrf);
  const response = await fetch(`/api/v1/auth/${action}`, {
    method: "POST",
    cache: "no-store",
    headers,
    body: payload && JSON.stringify(payload),
  });
  if (!response.ok) throw new AuthError(response.status);
  return response;
}

export async function signIn(
  username: string,
  password: string,
): Promise<Session> {
  return readSession(await post("login", { username, password }));
}

export async function signOut(session: Session): Promise<void> {
  await post("logout", undefined, session.csrf_token);
}

export async function changePassword(
  session: Session,
  current: string,
  replacement: string,
): Promise<void> {
  await post(
    "change-password",
    { current_password: current, new_password: replacement },
    session.csrf_token,
  );
}
