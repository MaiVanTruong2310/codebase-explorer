import { Button } from "../../components/ui/Button";
import { ShieldCheckIcon, UserIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "./authStore";
import type { AuthSession, UserRole } from "./authStore";

export interface DemoQuickLoginProps {
  onSuccess?: (session: AuthSession) => void;
  compact?: boolean;
}

/** Khối đăng nhập nhanh 1-click dùng tài khoản mẫu khi vận hành không có backend. */
export function DemoQuickLogin({ onSuccess, compact = false }: DemoQuickLoginProps) {
  const loginDemo = useAuthStore((s) => s.loginDemo);

  function handleDemo(role: UserRole) {
    const session = loginDemo(role);
    toast.success(
      `Đã đăng nhập chế độ ${role === "admin" ? "Admin" : "Developer"}`,
      `${session.email} — ${session.tenantName}`,
    );
    onSuccess?.(session);
  }

  return (
    <div className="ce-demo-login">
      <p className="ce-demo-login-title">
        Đăng nhập nhanh chế độ Demo (không cần backend):
      </p>
      <div className="ce-demo-login-actions">
        <Button
          variant="soft"
          size={compact ? "sm" : "md"}
          fullWidth={!compact}
          leftIcon={<ShieldCheckIcon size={16} />}
          onClick={() => handleDemo("admin")}
        >
          Admin (admin@acme.vn)
        </Button>
        <Button
          variant="secondary"
          size={compact ? "sm" : "md"}
          fullWidth={!compact}
          leftIcon={<UserIcon size={16} />}
          onClick={() => handleDemo("developer")}
        >
          Developer (dev@acme.vn)
        </Button>
      </div>
    </div>
  );
}
