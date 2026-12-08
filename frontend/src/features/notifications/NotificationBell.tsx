import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "../../app/router";
import { BellIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../auth/authStore";
import { type AppNotification, apiErrorMessage, authApi } from "../auth/remoteAuth";
import { describeNotification, relativeTime } from "./notificationText";
import "../../styles/notifications.css";

/**
 * Chuông thông báo ở thanh trên console. Số chưa đọc được hỏi lại mỗi phút khi tab đang
 * hiện (chưa có đẩy tức thời); danh sách chỉ tải khi mở. Thông báo của mọi workspace hiện
 * chung: bấm vào thông báo của workspace khác thì chuyển workspace rồi mới mở trang.
 */

const POLL_MS = 60_000;
const PAGE_SIZE = 20;

export function NotificationBell() {
  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const { navigate } = useRouter();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const userId = session?.userId;

  const unread = useQuery({
    queryKey: ["notifications", "unread", userId],
    queryFn: authApi.unreadNotifications,
    enabled: Boolean(userId),
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
    staleTime: 15_000,
  });

  const list = useInfiniteQuery({
    queryKey: ["notifications", "list", userId],
    queryFn: ({ pageParam }) => authApi.notifications({ before: pageParam, limit: PAGE_SIZE }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_before,
    enabled: open && Boolean(userId),
    staleTime: 0,
  });

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!session) return null;

  // Lấy số của kết quả mới hơn: lúc mở danh sách, trang đầu mới hơn số hỏi định kỳ; sau khi
  // đóng, danh sách còn nằm trong cache (gcTime) nhưng số hỏi định kỳ mới được cập nhật.
  const listCount = list.data?.pages[0]?.unread_count;
  const pollCount = unread.data?.unread_count;
  const count =
    listCount !== undefined && (pollCount === undefined || list.dataUpdatedAt >= unread.dataUpdatedAt)
      ? listCount
      : (pollCount ?? 0);
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const badge = count > 99 ? "99+" : String(count);

  function refresh() {
    void client.invalidateQueries({ queryKey: ["notifications"] });
  }

  async function openItem(n: AppNotification) {
    const view = describeNotification(n);
    setBusy(true);
    try {
      if (!n.read_at) await authApi.readNotification(n.id);
      if (view.link) {
        const other = view.workspaceLink && n.tenant_id && n.tenant_id !== session?.tenantId;
        if (other && n.tenant_id) {
          const me = await authApi.switchWorkspace(n.tenant_id);
          const s = applyRemoteSession(me);
          void client.invalidateQueries({ queryKey: ["workspaces"] });
          toast.success("Đã chuyển workspace", s.tenantName);
        }
        setOpen(false);
        navigate(view.link);
      }
    } catch (err: unknown) {
      toast.error("Không mở được thông báo", apiErrorMessage(err));
    } finally {
      setBusy(false);
      refresh();
    }
  }

  async function run(action: () => Promise<unknown>, failure: string) {
    setBusy(true);
    try {
      await action();
    } catch (err: unknown) {
      toast.error(failure, apiErrorMessage(err));
    } finally {
      setBusy(false);
      refresh();
    }
  }

  return (
    <div className="ce-notif" ref={rootRef}>
      <button
        type="button"
        className="ce-console-iconbtn ce-notif-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        title="Thông báo"
      >
        <BellIcon size={16} />
        {count > 0 ? (
          <span className="ce-notif-badge" aria-hidden="true">
            {badge}
          </span>
        ) : null}
        <span className="sr-only" aria-live="polite">
          {count > 0 ? `Thông báo, ${count} chưa đọc` : "Thông báo"}
        </span>
      </button>

      {open ? (
        <div className="ce-notif-panel" role="dialog" aria-label="Thông báo">
          <div className="ce-notif-head">
            <p className="ce-notif-title">Thông báo</p>
            <button
              type="button"
              className="ce-notif-link"
              disabled={busy || count === 0}
              onClick={() => void run(authApi.readAllNotifications, "Không đánh dấu được")}
            >
              Đánh dấu tất cả đã đọc
            </button>
          </div>

          {list.isLoading ? <p className="ce-notif-note">Đang tải...</p> : null}
          {list.isError ? <p className="ce-notif-note">{apiErrorMessage(list.error)}</p> : null}
          {list.isSuccess && items.length === 0 ? (
            <p className="ce-notif-note">Chưa có thông báo nào.</p>
          ) : null}

          <ul className="ce-notif-list">
            {items.map((n) => {
              const v = describeNotification(n);
              return (
                <li
                  key={n.id}
                  className={`ce-notif-item ce-notif-item--${v.tone}${n.read_at ? "" : " is-unread"}`}
                >
                  <button
                    type="button"
                    className="ce-notif-main"
                    disabled={busy}
                    onClick={() => void openItem(n)}
                  >
                    <span className="ce-notif-item-title">
                      {n.read_at ? null : <span className="ce-notif-dot" aria-label="Chưa đọc" />}
                      {v.title}
                    </span>
                    {v.detail ? <span className="ce-notif-item-detail">{v.detail}</span> : null}
                    <span className="ce-notif-item-meta">
                      {n.tenant_name ? `${n.tenant_name} · ` : "Tài khoản · "}
                      <time dateTime={n.created_at}>{relativeTime(n.created_at)}</time>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="ce-notif-remove"
                    disabled={busy}
                    title="Xoá thông báo"
                    onClick={() =>
                      void run(() => authApi.deleteNotification(n.id), "Không xoá được thông báo")
                    }
                  >
                    <span aria-hidden="true">×</span>
                    <span className="sr-only">Xoá thông báo</span>
                  </button>
                </li>
              );
            })}
          </ul>

          {list.hasNextPage ? (
            <button
              type="button"
              className="ce-notif-more"
              disabled={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              {list.isFetchingNextPage ? "Đang tải..." : "Xem thêm"}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
