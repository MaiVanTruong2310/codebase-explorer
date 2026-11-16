import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { ExplorerPage } from "../pages/explorer/ExplorerPage";
import { ReposPage } from "../pages/repos/ReposPage";
import { syncWithHash, useExplorer } from "../state/explorer";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false } },
});

export default function App() {
  useEffect(() => syncWithHash(), []);
  return (
    <QueryClientProvider client={queryClient}>
      <Shell />
    </QueryClientProvider>
  );
}

function Shell() {
  const repoId = useExplorer((s) => s.repoId);
  return <div className="app">{repoId ? <ExplorerPage repoId={repoId} /> : <ReposPage />}</div>;
}
