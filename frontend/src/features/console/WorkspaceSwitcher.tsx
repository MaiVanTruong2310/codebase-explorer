import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "../../app/router";
import { BuildingIcon, CheckIcon, ChevronDownIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { WORKSPACE_ROLE_LABEL, useAuthStore } from "../auth/authStore";
import { apiErrorMessage, authApi } from "../auth/remoteAuth";
import { CONSOLE_PATHS } from "./consolePaths";

/**
 * Chọn workspace ở thanh trên console, giống bộ chọn tổ chức của Supabase: danh sách
 * workspace của tài khoản (vai trò ở từng nơi), dấu ở workspace đang chọn, và lối tạo
 * workspace mới. Chuyển workspace đổi `sessions.tenant_id` ở backend rồi nạp lại hồ sơ;
 * App xoá bộ đệm dữ liệu khi tenantId đổi. Tài khoản do công ty cấp không thấy lối tạo
 * workspace mới.
 */
export function WorkspaceSwitcher() {
  const session = useAuthStore((s) => s.session);
  const applyRemoteSession = useAuthStore((s) => s.applyRemoteSession);
  const { navigate } = useRouter();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [switching, setSwitching] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  const list = useQuery({
    queryKey: ["workspaces", session?.userId],
    queryFn: authApi.workspaces,
    enabled: open,
    staleTime: 10_000,
  });
  const flags = useQuery({
    queryKey: ["me", "flags", session?.userId, session?.tenantId],
    queryFn: authApi.meFlags,
    enabled: session !== null,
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
  // Tài khoản công ty cấp không tạo workspace riêng được (backend trả 400); chưa biết thì ẩn.
  // Mỗi tài khoản chỉ làm owner một workspace Starter (backend trả 400 khi tạo thêm): đã có thì
  // ẩn nút. Danh sách chỉ tải khi mở menu, nên lúc chưa biết thì vẫn hiện, backend chặn nếu sai.
  const ownsFreeWorkspace = (list.data ?? []).some((w) => w.role === "owner" && w.plan === "starter");
  const canCreate =
    flags.data !== undefined && flags.data.account_kind !== "managed" && !ownsFreeWorkspace;

  const label = (
    <>
      <BuildingIcon size={14} />
      <span className="ce-console-workspace-name">{session.tenantName}</span>
      <span className="ce-console-workspace-slug site-mono">@{session.tenantSlug}</span>
    </>
  );

  function choose(id: string, current: boolean) {
    if (current) {
      setOpen(false);
      return;
    }
    setSwitching(id);
    authApi
      .switchWorkspace(id)
      .then((me) => {
        const s = applyRemoteSession(me);
        void client.invalidateQueries({ queryKey: ["workspaces"] });
        toast.success("Đã chuyển workspace", s.tenantName);
        setOpen(false);
        navigate(CONSOLE_PATHS.home);
      })
      .catch((err: unknown) => toast.error("Không chuyển được workspace", apiErrorMessage(err)))
      .finally(() => setSwitching(null));
  }

  return (
    <div className="ce-ws-switcher" ref={rootRef}>
      <button
        type="button"
        className="ce-console-workspace ce-ws-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        title="Chọn workspace"
      >
        {label}
        <ChevronDownIcon size={14} />
      </button>

      {open ? (
        <div className="ce-ws-menu" role="listbox" aria-label="Workspace của bạn">
          <p className="ce-ws-menu-title">Workspace của bạn</p>
          {list.isLoading ? <p className="ce-ws-menu-note">Đang tải...</p> : null}
          {list.isError ? (
            <p className="ce-ws-menu-note">{apiErrorMessage(list.error)}</p>
          ) : null}
          {(list.data ?? []).map((ws) => (
            <button
              key={ws.id}
              type="button"
              role="option"
              aria-selected={ws.current}
              className="ce-ws-item"
              disabled={switching !== null}
              onClick={() => choose(ws.id, ws.current)}
            >
              <span className="ce-ws-item-main">
                <span className="ce-ws-item-name">{ws.name}</span>
                <span className="ce-ws-item-meta site-mono">
                  @{ws.slug} · {WORKSPACE_ROLE_LABEL[ws.role]}
                </span>
              </span>
              {ws.current ? <CheckIcon size={15} /> : null}
              {switching === ws.id ? <span className="ce-ws-menu-note">...</span> : null}
            </button>
          ))}
          <div className="ce-ws-menu-sep" />
          {canCreate ? (
            <button
              type="button"
              className="ce-ws-item ce-ws-item--action"
              onClick={() => {
                setOpen(false);
                navigate(CONSOLE_PATHS.newWorkspace);
              }}
            >
              + Tạo workspace mới
            </button>
          ) : null}
          <button
            type="button"
            className="ce-ws-item ce-ws-item--action"
            onClick={() => {
              setOpen(false);
              navigate(CONSOLE_PATHS.workspace);
            }}
          >
            Cài đặt workspace
          </button>
        </div>
      ) : null}
    </div>
  );
}
