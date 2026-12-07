import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField, TextareaField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { OpsApiError, opsFetch } from "../maintenance/maintenance";
import { useOpsAuth } from "./opsAuth";

/**
 * Công ty Enterprise do Operator cấp (backend api/routers/ops_companies.py). Tạo công ty cùng
 * owner đầu tiên là tài khoản do công ty quản lý, đăng nhập bằng mật khẩu tạm. Mật khẩu tạm chỉ
 * hiện đúng một lần ở đây; backend chỉ lưu hash nên không xem lại được. Muốn có mật khẩu mới thì
 * cấp lại owner (cần ghi lý do, ghi vào nhật ký của công ty).
 */

interface Company {
  id: string;
  name: string;
  slug: string;
  domains: string[];
  owners: string[];
  seats_used: number;
  seat_limit: number | null;
  repo_limit: number | null;
  max_files: number | null;
  ends_at: string | null;
  contract_state: "active" | "expiring" | "grace" | "expired";
  days_left: number | null;
  locks_at: string | null;
  temp_password_ttl_hours: number;
  note: string;
}

const STATE_BADGE = {
  active: { label: "Còn hạn", variant: "success" },
  expiring: { label: "Sắp hết hạn", variant: "warn" },
  grace: { label: "Ân hạn", variant: "warn" },
  expired: { label: "Khoá chờ gia hạn", variant: "danger" },
} as const;

interface Credential {
  email: string;
  temp_password: string;
  expires_at: string;
}

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

/** Dữ liệu Operator nhập sai: báo ngay, không gửi lên máy chủ. */
class InputError extends Error {}

function errorText(error: unknown): string {
  if (error instanceof OpsApiError || error instanceof InputError) return error.message;
  return "Không kết nối được máy chủ.";
}

/**
 * Ô số để trống nghĩa là dùng mặc định của gói (null). Chỉ nhận số nguyên dương viết liền
 * ("1000"); "1,000" hay "50 seat" báo lỗi. Trước đây `Number(...)` ra NaN, JSON biến NaN thành
 * null và hợp đồng âm thầm thành không giới hạn.
 */
function optionalInt(value: string, label: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  if (!/^\d+$/.test(trimmed) || Number(trimmed) < 1) {
    throw new InputError(
      `${label} phải là số nguyên dương, viết liền không dấu phẩy (ví dụ 1000).`,
    );
  }
  return Number(trimmed);
}

/**
 * Ngày hết hạn hợp đồng theo ngày UTC: hiện bằng phần ngày UTC của `ends_at` và lưu là
 * 23:59:59 UTC của ngày đó, nên mở rồi lưu lại không làm lệch ngày ở mọi múi giờ. Ngày không
 * có thật (2026-02-31) báo lỗi thay vì tràn sang tháng sau.
 */
function contractEnd(value: string): string | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed);
  const date = match ? new Date(`${trimmed}T23:59:59Z`) : null;
  if (
    !match || date === null || Number.isNaN(date.getTime())
    || date.getUTCFullYear() !== Number(match[1])
    || date.getUTCMonth() + 1 !== Number(match[2])
    || date.getUTCDate() !== Number(match[3])
  ) {
    throw new InputError("Ngày hết hạn không hợp lệ, cần dạng YYYY-MM-DD và là ngày có thật.");
  }
  return date.toISOString();
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Đã sao chép");
  } catch {
    toast.warn("Không sao chép tự động được", "Hãy chọn và sao chép thủ công.");
  }
}

function CredentialBox({ cred, onClose }: { cred: Credential; onClose: () => void }) {
  return (
    <div className="ce-profile-secret-box" role="status">
      <p className="ce-text-sm">
        Tài khoản <strong>{cred.email}</strong>. Mật khẩu tạm (chỉ hiện lần này, đóng khung này là
        mất; hết hạn {TIME_FMT.format(new Date(cred.expires_at))}). Giao cho người dùng qua kênh an
        toàn; họ phải đổi mật khẩu ở lần đăng nhập đầu.
      </p>
      <div className="ce-profile-secret-value site-mono">{cred.temp_password}</div>
      <div className="site-cluster site-cluster--sm">
        <Button type="button" variant="secondary" size="sm" onClick={() => void copy(cred.temp_password)}>
          Sao chép mật khẩu
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onClose}>
          Đã giao xong, đóng
        </Button>
      </div>
    </div>
  );
}

export function OpsCompaniesPage() {
  const expire = useOpsAuth((s) => s.expire);
  const [rows, setRows] = useState<Company[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [cred, setCred] = useState<Credential | null>(null);

  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [seats, setSeats] = useState("");
  const [repos, setRepos] = useState("");
  const [files, setFiles] = useState("");
  const [ttl, setTtl] = useState("72");
  const [note, setNote] = useState("");

  const handle = useCallback(
    (err: unknown) => {
      setError(errorText(err));
      if (err instanceof OpsApiError && err.status === 401) expire();
    },
    [expire],
  );

  const load = useCallback(async () => {
    try {
      setRows(await opsFetch<Company[]>("/companies"));
      setError(null);
    } catch (err) {
      setRows(null);
      handle(err);
    }
  }, [handle]);

  useEffect(() => {
    void load();
  }, [load]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await opsFetch<{ company: Company; owner: Credential }>("/companies", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          domain: domain.trim(),
          owner_email: ownerEmail.trim(),
          owner_name: ownerName.trim(),
          seat_limit: optionalInt(seats, "Số seat"),
          repo_limit: optionalInt(repos, "Số repo"),
          max_files: optionalInt(files, "Số file tối đa"),
          temp_password_ttl_hours: optionalInt(ttl, "Hạn mật khẩu tạm") ?? 72,
          note: note.trim(),
        }),
      });
      setCred(res.owner);
      toast.success("Đã tạo công ty", res.company.name);
      setName("");
      setDomain("");
      setOwnerEmail("");
      setOwnerName("");
      await load();
    } catch (err) {
      handle(err);
    } finally {
      setBusy(false);
    }
  }

  async function reissue(company: Company) {
    const email = window.prompt(`Cấp lại owner cho ${company.name}.\nEmail owner (thuộc domain công ty):`, company.owners[0] ?? "");
    if (!email) return;
    const reason = window.prompt("Lý do và đã xác minh với ai (ít nhất 10 ký tự, ghi vào nhật ký):", "");
    if (!reason) return;
    setBusy(true);
    try {
      const out = await opsFetch<Credential>(`/companies/${company.id}/owners`, {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), reason: reason.trim() }),
      });
      setCred(out);
      await load();
    } catch (err) {
      handle(err);
    } finally {
      setBusy(false);
    }
  }

  async function remove(company: Company) {
    const typed = window.prompt(
      `Xoá công ty ${company.name} cùng mọi dữ liệu và TẤT CẢ tài khoản nhân viên. Không hoàn tác được.\nGõ đúng tên công ty để xác nhận:`,
      "",
    );
    if (typed === null) return;
    setBusy(true);
    try {
      await opsFetch<void>(`/companies/${company.id}`, {
        method: "DELETE",
        body: JSON.stringify({ confirm_name: typed.trim() }),
      });
      toast.success("Đã xoá công ty", company.name);
      await load();
    } catch (err) {
      handle(err);
    } finally {
      setBusy(false);
    }
  }

  async function editContract(company: Company) {
    const seatInput = window.prompt(`Số seat tối đa của ${company.name} (để trống: mặc định gói):`, company.seat_limit?.toString() ?? "");
    if (seatInput === null) return;
    const repoInput = window.prompt("Số repo tối đa (để trống: không giới hạn):", company.repo_limit?.toString() ?? "");
    if (repoInput === null) return;
    const endInput = window.prompt(
      "Ngày hết hạn hợp đồng (UTC), dạng YYYY-MM-DD (để trống: không có hạn). "
        + "Gia hạn là nhập ngày mới:",
      company.ends_at ? new Date(company.ends_at).toISOString().slice(0, 10) : "",
    );
    if (endInput === null) return;
    let body: string;
    try {
      body = JSON.stringify({
        seat_limit: optionalInt(seatInput, "Số seat"),
        repo_limit: optionalInt(repoInput, "Số repo"),
        max_files: company.max_files,
        ends_at: contractEnd(endInput),
        temp_password_ttl_hours: company.temp_password_ttl_hours,
        note: company.note,
      });
    } catch (err) {
      handle(err);
      return;
    }
    setBusy(true);
    try {
      await opsFetch<Company>(`/companies/${company.id}/contract`, {
        method: "PUT",
        body,
      });
      toast.success("Đã cập nhật hợp đồng", company.name);
      await load();
    } catch (err) {
      handle(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Công ty Enterprise</h1>
        <p className="ce-console-lead">
          Tạo công ty sau khi đã ký hợp đồng ngoài hệ thống. Nhân viên chỉ vào công ty bằng tài khoản do
          công ty cấp; không tự đăng ký và không dùng được workspace khác.
        </p>
      </header>

      {error ? (
        <p role="alert" className="ce-text-sm">
          {error}
        </p>
      ) : null}
      {cred ? <CredentialBox cred={cred} onClose={() => setCred(null)} /> : null}

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Tạo công ty</CardTitle>
          <CardDescription>
            Email owner phải thuộc domain công ty, và không dùng email miễn phí (gmail, outlook...). Số để trống là
            dùng mặc định của gói Enterprise.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <details open={rows !== null && rows.length === 0}>
            <summary style={{ cursor: "pointer", marginBottom: 12 }}>Nhập thông tin công ty mới</summary>
          <form
            className="ce-auth-form"
            style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12 }}
            onSubmit={(e) => void create(e)}
          >
            <InputField id="co-name" label="Tên công ty" value={name} onChange={(e) => setName(e.target.value)} required />
            <InputField id="co-domain" label="Domain email" placeholder="congty.vn" value={domain} onChange={(e) => setDomain(e.target.value)} required />
            <InputField id="co-owner" label="Email owner" type="email" placeholder="admin@congty.vn" value={ownerEmail} onChange={(e) => setOwnerEmail(e.target.value)} required />
            <InputField id="co-owner-name" label="Họ tên owner" value={ownerName} onChange={(e) => setOwnerName(e.target.value)} />
            <InputField id="co-seats" label="Số seat tối đa" type="number" min={1} value={seats} onChange={(e) => setSeats(e.target.value)} />
            <InputField id="co-repos" label="Số repo tối đa" type="number" min={1} value={repos} onChange={(e) => setRepos(e.target.value)} />
            <InputField id="co-files" label="Số file mỗi repo" type="number" min={1} max={20000} value={files} onChange={(e) => setFiles(e.target.value)} />
            <InputField id="co-ttl" label="Hạn mật khẩu tạm (giờ, 1–168)" type="number" min={1} max={168} value={ttl} onChange={(e) => setTtl(e.target.value)} />
            <div style={{ gridColumn: "1 / -1" }}>
              <TextareaField id="co-note" label="Ghi chú hợp đồng" value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            <div style={{ gridColumn: "1 / -1" }}>
              <Button type="submit" variant="primary" disabled={busy}>
                {busy ? "Đang tạo..." : "Tạo công ty và owner"}
              </Button>
            </div>
          </form>
          </details>
        </CardContent>
      </Card>

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Danh sách công ty</CardTitle>
        </CardHeader>
        <CardContent>
          {rows && rows.length === 0 ? <p className="ce-text-muted-sm">Chưa có công ty Enterprise nào.</p> : null}
          {rows && rows.length > 0 ? (
            <table className="ce-ops-table">
              <thead>
                <tr>
                  <th>Công ty</th>
                  <th>Owner</th>
                  <th>Seat</th>
                  <th>Hợp đồng</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <strong>{c.name}</strong> <span className="ce-text-muted-sm">@{c.slug}</span>
                      <div className="ce-text-muted-sm">{c.domains.join(", ")}</div>
                    </td>
                    <td>
                      {c.owners.length > 0 ? c.owners.join(", ") : <Badge size="sm" variant="danger">Mất owner</Badge>}
                    </td>
                    <td>
                      {c.seats_used} / {c.seat_limit ?? "không giới hạn"}
                    </td>
                    <td>
                      <div className="ce-text-muted-sm">
                        Repo: {c.repo_limit ?? "không giới hạn"} · File: {c.max_files ?? "mặc định"}
                      </div>
                      <Badge size="sm" variant={STATE_BADGE[c.contract_state].variant}>
                        {STATE_BADGE[c.contract_state].label}
                      </Badge>
                      {c.ends_at ? (
                        <div className="ce-text-muted-sm">
                          Hết hạn {TIME_FMT.format(new Date(c.ends_at))}
                          {c.days_left !== null ? ` (còn ${c.days_left} ngày)` : ""}
                          {c.locks_at && c.contract_state === "grace" ? ` · khoá từ ${TIME_FMT.format(new Date(c.locks_at))}` : ""}
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <div className="site-cluster site-cluster--sm">
                        <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={() => void editContract(c)}>
                          Sửa hạn mức
                        </Button>
                        <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => void reissue(c)}>
                          Cấp lại owner
                        </Button>
                        <Button type="button" variant="danger" size="sm" disabled={busy} onClick={() => void remove(c)}>
                          Xoá
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
