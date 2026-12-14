import { useQuery } from "@tanstack/react-query";

const messages = {
  pending: "Checking connection…",
  error: "Service unavailable.",
  success: "Service ready.",
};

export function Readiness() {
  const health = useQuery({
    queryKey: ["readiness"],
    async queryFn({ signal }) {
      const response = await fetch("/health/ready", { signal });
      if (!response.ok) throw new Error("Service unavailable");
      const status: { status?: string } | null = await response.json();
      if (status?.status !== "ok")
        throw new Error("Unexpected readiness response");
      return true;
    },
    retry: false,
  });

  return (
    <main>
      <h1>NEXUS</h1>
      <p role="status">{messages[health.status]}</p>
      {health.isError && (
        <button
          type="button"
          disabled={health.isFetching}
          onClick={() => void health.refetch()}
        >
          Check again
        </button>
      )}
    </main>
  );
}
