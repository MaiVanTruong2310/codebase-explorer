import { useState } from "react";
import { AlertCircleIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../auth/authStore";
import { apiErrorMessage, authApi } from "../auth/remoteAuth";

/**
 * Nhắc xác minh email ở đầu console (phiên thật, email chưa xác minh). Chưa xác minh vẫn dùng
 * được workspace của mình, nhưng chưa nhận được lời mời vào workspace khác (backend
 * auth/email_flow.py), nên nhắc nhẹ thay vì chặn.
 */
export function EmailVerifyBanner({ hidden = false }: { hidden?: boolean }) {
  const session = useAuthStore((s) => s.session);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);

  // Tài khoản do công ty cấp không dùng lời mời nên không cần nhắc xác minh email.
  if (session?.source !== "api" || session.emailVerified !== false || hidden) return null;

  function resend() {
    setSending(true);
    authApi
      .resendVerification()
      .then(() => {
        setSent(true);
        toast.success("Đã gửi thư xác minh", session?.email);
      })
      .catch((e: unknown) => toast.error("Không gửi được thư", apiErrorMessage(e)))
      .finally(() => setSending(false));
  }

  return (
    <div className="ce-callout ce-callout--info ce-email-banner" role="status">
      <AlertCircleIcon size={17} />
      <div>
        Email <strong>{session.email}</strong> chưa được xác minh. Mở link trong thư chúng tôi đã
        gửi để nhận được lời mời vào workspace.{" "}
        {sent ? (
          <span>Đã gửi lại, kiểm tra hộp thư (cả mục Spam).</span>
        ) : (
          <button type="button" className="ce-link-button" disabled={sending} onClick={resend}>
            {sending ? "Đang gửi..." : "Gửi lại thư xác minh"}
          </button>
        )}
      </div>
    </div>
  );
}
