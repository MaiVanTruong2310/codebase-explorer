import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { FetchChip } from "../components/ui/FetchChip";
import { ScanBloomViewport } from "../components/ui/ScanBloom";
import { useExplorer } from "../state/explorer";
import { PageLoader } from "../components/ui/SnowflakeLoader";
import { ToastViewport } from "../components/ui/Toast";
import { useAuthStore } from "../features/auth/authStore";
import { useRemoteSessionSync } from "../features/auth/remoteAuth";
import { initTheme } from "../features/auth/themeStore";
import { ErrorBoundary, RouterProvider, RouteSwitch } from "./router";
import { APP_ROUTES } from "./routes";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

/**
 * Gốc ứng dụng SPA gồm ErrorBoundary, QueryClient, Router, ToastViewport. Chỉ gọi /api/me khi
 * đang có phiên đăng nhập thật hoặc vừa quay về từ OAuth (xem useRemoteSessionSync).
 */
export default function App() {
  useEffect(() => {
    initTheme();
  }, []);
  const syncing = useRemoteSessionSync();

  // Phiên mất hoặc đổi người dùng (đăng xuất, tự đăng xuất, đăng xuất ở tab khác): xoá bộ đệm
  // dữ liệu API trong bộ nhớ để người sau trên cùng máy không thấy dữ liệu của người trước.
  useEffect(
    () =>
      useAuthStore.subscribe((state, prev) => {
        // Chuyển workspace cũng xoá: dữ liệu (repo, đồ thị) thuộc về workspace cũ.
        if (
          prev.session &&
          (state.session?.userId !== prev.session.userId ||
            state.session?.tenantId !== prev.session.tenantId)
        ) {
          queryClient.clear();
          // Repo đang mở, node chọn, cây mở rộng, lịch sử điều hướng thuộc phiên cũ.
          useExplorer.getState().reset();
        }
      }),
    [],
  );

  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <RouterProvider>
          {syncing ? (
            <PageLoader boot label="Đang mở phiên làm việc…" />
          ) : (
            <RouteSwitch routes={APP_ROUTES} />
          )}
          <FetchChip />
          <ToastViewport />
          <ScanBloomViewport />
        </RouterProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
