import { type FormEvent, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { LockIcon } from "../../components/ui/Icons";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { apiErrorMessage, authApi } from "../auth/remoteAuth";
import { validateConfirmPassword, validatePassword } from "../auth/validation";

/**
 * Tài khoản do công ty Enterprise cấp đăng nhập lần đầu bằng mật khẩu tạm: phải đặt mật khẩu mới
 * trước khi dùng workspace (backend chặn mọi API workspace bằng 403 `password_change_required`
 * cho tới lúc đó, api/deps.py::get_principal). Màn này thay cho nội dung console.
 */
export function ForcedPasswordChange({ onDone }: { onDone: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<Record<string, string | null>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = {
      current: current ? null : "Nhập mật khẩu tạm đã được cấp.",
      next: validatePassword(next),
      confirm: validateConfirmPassword(next, confirm),
    };
    setErrors(found);
    if (Object.values(found).some(Boolean)) return;
    setBusy(true);
    setFormError(null);
    authApi
      .changePassword(current, next)
      .then(() => {
        toast.success("Đã đổi mật khẩu", "Bạn có thể dùng workspace.");
        onDone();
      })
      .catch((e: unknown) => setFormError(apiErrorMessage(e)))
      .finally(() => setBusy(false));
  }

  return (
    <div className="ce-console-page">
      <Card variant="elevated" padding="lg" className="ce-auth-card ce-auth-card--narrow">
        <CardHeader>
          <CardTitle as="h1">Đặt mật khẩu mới</CardTitle>
          <CardDescription>
            Tài khoản này do công ty cấp bằng mật khẩu tạm. Hãy đặt mật khẩu của riêng bạn trước khi
            vào workspace. Mật khẩu mới phải khác mật khẩu tạm.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="ce-auth-form" onSubmit={submit} noValidate>
            {formError ? (
              <p className="ce-field-error" role="alert">
                {formError}
              </p>
            ) : null}
            <InputField
              id="force-current"
              label="Mật khẩu tạm"
              type="password"
              autoComplete="current-password"
              leftIcon={<LockIcon size={16} />}
              value={current}
              error={errors.current}
              onChange={(e) => setCurrent(e.target.value)}
            />
            <InputField
              id="force-new"
              label="Mật khẩu mới"
              type="password"
              autoComplete="new-password"
              leftIcon={<LockIcon size={16} />}
              value={next}
              error={errors.next}
              onChange={(e) => setNext(e.target.value)}
            />
            <InputField
              id="force-confirm"
              label="Xác nhận mật khẩu mới"
              type="password"
              autoComplete="new-password"
              leftIcon={<LockIcon size={16} />}
              value={confirm}
              error={errors.confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
            <Button type="submit" variant="primary" size="lg" disabled={busy}>
              {busy ? "Đang lưu..." : "Đổi mật khẩu và tiếp tục"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
