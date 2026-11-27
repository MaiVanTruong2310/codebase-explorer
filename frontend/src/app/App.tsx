import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { ScanBloomViewport } from "../components/ui/ScanBloom";
import { ToastViewport } from "../components/ui/Toast";
import { useAuthStore } from "../features/auth/authStore";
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

/** Gốc ứng dụng SPA gồm ErrorBoundary, QueryClient, Router, ToastViewport (không gọi /api/me hay syncWithHash toàn cục). */
export default function App() {
  useEffect(() => {
    initTheme();
  }, []);

  // Phiên mất hoặc đổi người dùng (đăng xuất, tự đăng xuất, đăng xuất ở tab khác): xoá bộ đệm
  // dữ liệu API trong bộ nhớ để người sau trên cùng máy không thấy dữ liệu của người trước.
  useEffect(
    () =>
      useAuthStore.subscribe((state, prev) => {
        if (prev.session && state.session?.userId !== prev.session.userId) {
          queryClient.clear();
        }
      }),
    [],
  );

  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <RouterProvider>
          <RouteSwitch routes={APP_ROUTES} />
          <ToastViewport />
          <ScanBloomViewport />
        </RouterProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
