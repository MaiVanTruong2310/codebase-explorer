import { type FormEvent, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { MailIcon } from "../../components/ui/Icons";
import { InputField, SelectField, TextareaField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { WORKSPACE_ROLE_LABEL } from "../auth/authStore";
import {
  type InviteRole,
  type MemberCreateInput,
  type MemberCredential,
  apiErrorMessage,
  authApi,
} from "../auth/remoteAuth";
import { validateEmail } from "../auth/validation";

/**
 * Workspace Enterprise: admin cấp tài khoản cho nhân viên bằng mật khẩu tạm (backend
 * auth/provisioning.py). Đây là cách duy nhất để nhân viên vào công ty; lời mời bị tắt.
 * Mật khẩu tạm chỉ hiện đúng một lần trong khung kết quả (backend chỉ lưu hash).
 */

const ROLES: InviteRole[] = ["developer", "read_only", "admin"];
const MAX_BULK = 100;
const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

function parseCsv(text: string): { rows: MemberCreateInput[]; error: string | null } {
  const rows: MemberCreateInput[] = [];
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  for (const [index, line] of lines.entries()) {
    const cells = line.split(/[,;\t]/).map((c) => c.trim());
    if (index === 0 && cells[0].toLowerCase() === "email") continue; // dòng tiêu đề
    const role = (cells[2] || "developer") as InviteRole;
    if (!ROLES.includes(role)) return { rows: [], error: `Dòng ${index + 1}: vai trò "${cells[2]}" không hợp lệ.` };
    const emailError = validateEmail(cells[0] ?? "");
    if (emailError) return { rows: [], error: `Dòng ${index + 1}: ${emailError}` };
    rows.push({ email: cells[0], name: cells[1] ?? "", role });
  }
  if (rows.length === 0) return { rows, error: "Chưa có dòng nào." };
  if (rows.length > MAX_BULK) return { rows: [], error: `Tối đa ${MAX_BULK} dòng mỗi lần.` };
  return { rows, error: null };
}

function downloadCsv(items: MemberCredential[]) {
  const header = "email,mat_khau_tam,het_han\n";
  const body = items.map((c) => `${c.user.email},${c.temp_password},${c.expires_at}`).join("\n");
  const url = URL.createObjectURL(new Blob([header + body + "\n"], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "mat-khau-tam.csv";
  a.click();
  URL.revokeObjectURL(url);
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Đã sao chép");
  } catch {
    toast.warn("Không sao chép tự động được", "Hãy chọn và sao chép thủ công.");
  }
}

/** Khung hiện mật khẩu tạm một lần (dùng cả khi cấp lại mật khẩu cho một người). */
export function CredentialList({
  items,
  failed = [],
  onClose,
}: {
  items: MemberCredential[];
  failed?: { email: string; error: string }[];
  onClose: () => void;
}) {
  return (
    <div className="ce-profile-secret-box" role="status">
      <p className="ce-text-sm">
        Mật khẩu tạm chỉ hiện lần này; đóng khung là mất. Giao cho từng người qua kênh an toàn; họ phải đổi
        mật khẩu ở lần đăng nhập đầu.
      </p>
      <ul className="ce-members-list">
        {items.map((c) => (
          <li key={c.user.id} className="ce-members-row">
            <div className="ce-members-who">
              <strong>{c.user.email}</strong>
              <span className="ce-text-muted-sm">
                {WORKSPACE_ROLE_LABEL[c.user.role]} · hết hạn {TIME_FMT.format(new Date(c.expires_at))}
              </span>
            </div>
            <div className="ce-members-actions">
              <code className="site-mono" style={{ fontSize: 15, fontWeight: 600 }}>
                {c.temp_password}
              </code>
              <Button type="button" variant="secondary" size="sm" onClick={() => void copy(c.temp_password)}>
                Sao chép
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {failed.length > 0 ? (
        <div>
          <strong className="ce-text-sm">Không tạo được:</strong>
          <ul>
            {failed.map((f) => (
              <li key={f.email} className="ce-text-muted-sm">
                {f.email}: {f.error}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="site-cluster site-cluster--sm">
        {items.length > 1 ? (
          <Button type="button" variant="secondary" size="sm" onClick={() => downloadCsv(items)}>
            Tải CSV mật khẩu
          </Button>
        ) : null}
        <Button type="button" variant="ghost" size="sm" onClick={onClose}>
          Đã giao xong, đóng
        </Button>
      </div>
    </div>
  );
}

export function ProvisionMembersCard({
  seatsFull,
  onChanged,
}: {
  seatsFull: boolean;
  onChanged: () => void;
}) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<InviteRole>("developer");
  const [ttl, setTtl] = useState("");
  const [emailError, setEmailError] = useState<string | null>(null);
  const [csv, setCsv] = useState("");
  const [csvError, setCsvError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [issued, setIssued] = useState<MemberCredential[]>([]);
  const [failed, setFailed] = useState<{ email: string; error: string }[]>([]);

  async function createOne(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const err = validateEmail(email);
    setEmailError(err);
    if (err) return;
    setBusy(true);
    try {
      const cred = await authApi.createManagedMember({
        email: email.trim(),
        name: name.trim(),
        role,
        ...(ttl.trim() ? { ttl_hours: Number(ttl) } : {}),
      });
      setIssued([cred]);
      setFailed([]);
      setEmail("");
      setName("");
      onChanged();
    } catch (e) {
      setEmailError(apiErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function createMany() {
    const parsed = parseCsv(csv);
    setCsvError(parsed.error);
    if (parsed.error) return;
    setBusy(true);
    try {
      const out = await authApi.createManagedMembers(parsed.rows);
      setIssued(out.results.flatMap((r) => (r.ok && r.credential ? [r.credential] : [])));
      setFailed(out.results.filter((r) => !r.ok).map((r) => ({ email: r.email, error: r.error ?? "Lỗi" })));
      setCsv("");
      onChanged();
    } catch (e) {
      setCsvError(apiErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Cấp tài khoản cho nhân viên</CardTitle>
        <CardDescription>
          Đây là cách duy nhất để nhân viên vào công ty. Email phải thuộc domain công ty. Hệ thống sinh mật khẩu
          tạm (chỉ hiện một lần); nhân viên phải đổi ở lần đăng nhập đầu và tài khoản chỉ dùng được trong công ty
          này.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form className="ce-members-invite" onSubmit={(e) => void createOne(e)} noValidate>
          <InputField
            id="prov-email"
            label="Email công ty"
            type="email"
            autoComplete="off"
            placeholder="ten@congty.vn"
            leftIcon={<MailIcon size={16} />}
            value={email}
            error={emailError}
            onChange={(e) => {
              setEmail(e.target.value);
              if (emailError) setEmailError(null);
            }}
          />
          <InputField id="prov-name" label="Họ tên" value={name} onChange={(e) => setName(e.target.value)} />
          <SelectField
            id="prov-role"
            label="Vai trò"
            value={role}
            onChange={(e) => setRole(e.target.value as InviteRole)}
            options={ROLES.map((r) => ({ value: r, label: WORKSPACE_ROLE_LABEL[r] }))}
          />
          <InputField
            id="prov-ttl"
            label="Hạn mật khẩu tạm (giờ)"
            type="number"
            min={1}
            max={168}
            placeholder="mặc định của hợp đồng"
            value={ttl}
            onChange={(e) => setTtl(e.target.value)}
          />
          <div className="ce-members-invite-submit">
            <Button type="submit" variant="primary" disabled={busy || seatsFull}>
              {busy ? "Đang tạo..." : "Cấp tài khoản"}
            </Button>
          </div>
        </form>

        <details style={{ marginTop: 16 }}>
          <summary>Nhập nhiều người từ CSV</summary>
          <div className="site-stack site-stack--sm" style={{ marginTop: 8 }}>
            <TextareaField
              id="prov-csv"
              label={`Mỗi dòng: email, họ tên, vai trò (developer, read_only, admin; bỏ trống là developer). Tối đa ${MAX_BULK} dòng.`}
              rows={6}
              placeholder={"an@congty.vn, Nguyễn An, developer\nbinh@congty.vn, Trần Bình"}
              value={csv}
              error={csvError}
              onChange={(e) => setCsv(e.target.value)}
            />
            <div>
              <Button type="button" variant="secondary" disabled={busy || seatsFull || !csv.trim()} onClick={() => void createMany()}>
                Cấp tài khoản hàng loạt
              </Button>
            </div>
          </div>
        </details>

        {issued.length > 0 || failed.length > 0 ? (
          <div style={{ marginTop: 16 }}>
            <CredentialList
              items={issued}
              failed={failed}
              onClose={() => {
                setIssued([]);
                setFailed([]);
              }}
            />
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
