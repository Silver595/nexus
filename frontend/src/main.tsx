import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createRoot } from "react-dom/client";
import { Readiness } from "./Readiness";
import "./styles.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");

createRoot(root).render(
  <QueryClientProvider client={new QueryClient()}>
    <Readiness />
  </QueryClientProvider>,
);
