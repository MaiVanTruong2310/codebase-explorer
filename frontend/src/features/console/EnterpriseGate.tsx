import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { MfaSettingsCard } from "../auth/MfaSettingsCard";

/**
 * Màn thay cho nội dung console khi backend chặn workspace Enterprise (api/deps.py::get_principal,
 * auth/policy.py). Người dùng vẫn vào được các API cấp tài khoản nên tự khắc phục được.
 */

const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "long" });

/** Hợp đồng đã hết hạn và hết ân hạn: khoá chờ gia hạn. Dữ liệu vẫn còn nguyên. */
export function ContractExpiredScreen({ endsAt }: { endsAt: string | null }) {
  return (
    <div className="ce-console-page">
      <Card variant="elevated" padding="lg" className="ce-auth-card ce-auth-card--narrow">
        <CardHeader>
          <CardTitle as="h1">Hợp đồng đã hết hạn</CardTitle>
          <CardDescription>
            Hợp đồng Enterprise của công ty{endsAt ? ` hết hạn vào ${DATE_FMT.format(new Date(endsAt))}` : " đã hết hạn"}
            , và thời gian ân hạn đã qua. Truy cập workspace đang bị khoá chờ gia hạn.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="ce-text-sm">
            Dữ liệu của công ty được giữ nguyên và sẽ mở lại ngay khi hợp đồng được gia hạn. Hãy nhờ owner
            của công ty liên hệ đội ngũ Codebase Explorer để gia hạn.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}

/**
 * Công ty bắt buộc xác thực 2 lớp: thiết lập MFA trước khi dùng workspace. `onEnabled` báo vừa
 * bật xong (ConsoleLayout giữ màn này để bộ mã khôi phục không biến mất), `onDone` khi người
 * dùng bấm "Xong" sau khi đã lưu mã.
 */
export function MfaRequiredScreen({ onEnabled, onDone }: {
  onEnabled?: () => void;
  onDone?: () => void;
}) {
  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Cần bật xác thực 2 lớp</h1>
        <p className="ce-console-lead">
          Công ty yêu cầu mọi thành viên bật xác thực 2 lớp (MFA) bằng ứng dụng Authenticator. Hãy thiết lập
          bên dưới; xong là vào được workspace.
        </p>
      </header>
      <MfaSettingsCard onEnabled={onEnabled} onDone={onDone} />
    </div>
  );
}

/** Dải cảnh báo hợp đồng sắp hết hạn hoặc đang trong ân hạn. */
export function ContractBanner({
  state,
  endsAt,
}: {
  state: "expiring" | "grace";
  endsAt: string | null;
}) {
  const when = endsAt ? DATE_FMT.format(new Date(endsAt)) : "";
  return (
    <div className="ce-callout ce-callout--info ce-email-banner" role="status">
      <div>
        {state === "expiring"
          ? `Hợp đồng Enterprise của công ty sắp hết hạn${when ? ` (${when})` : ""}. Liên hệ để gia hạn, tránh gián đoạn truy cập.`
          : `Hợp đồng Enterprise đã hết hạn${when ? ` từ ${when}` : ""}. Công ty đang trong thời gian ân hạn; sau đó truy cập sẽ bị khoá chờ gia hạn.`}
      </div>
    </div>
  );
}
