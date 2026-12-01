import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { apiErrorMessage, authApi } from "../auth/remoteAuth";

/**
 * Chính sách bảo mật và domain của công ty Enterprise (backend api/routers/admin_access.py,
 * auth/policy.py, auth/dns_verify.py). Hiện trong trang "Nhóm & quyền repo".
 */

const POLICY_KEY = ["admin", "policy"] as const;
const DOMAINS_KEY = ["admin", "domains"] as const;
const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "long" });

const STATE_LABEL = {
  active: "Còn hạn",
  expiring: "Sắp hết hạn",
  grace: "Đã hết hạn, đang ân hạn",
  expired: "Hết hạn, khoá chờ gia hạn",
} as const;

export function PolicyCard() {
  const client = useQueryClient();
  const policy = useQuery({ queryKey: POLICY_KEY, queryFn: authApi.policy });
  const [requireMfa, setRequireMfa] = useState(false);
  const [hours, setHours] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (policy.data) {
      setRequireMfa(policy.data.require_mfa);
      setHours(policy.data.session_max_hours?.toString() ?? "");
    }
  }, [policy.data]);

  const save = useMutation({
    mutationFn: () =>
      authApi.setPolicy({
        require_mfa: requireMfa,
        session_max_hours: hours.trim() ? Number(hours) : null,
      }),
    onSuccess: () => {
      toast.success("Đã lưu chính sách");
      setError(null);
      void client.invalidateQueries({ queryKey: POLICY_KEY });
    },
    onError: (err) => setError(apiErrorMessage(err)),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const n = Number(hours);
    if (hours.trim() && (!Number.isInteger(n) || n < 1 || n > 720)) {
      setError("Thời gian phiên phải từ 1 tới 720 giờ.");
      return;
    }
    setError(null);
    save.mutate();
  }

  const p = policy.data;
  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Chính sách bảo mật</CardTitle>
        <CardDescription>
          Áp cho mọi thành viên của công ty, kể cả owner. Bật bắt buộc MFA thì ai chưa bật bị chặn dùng workspace
          cho tới khi thiết lập xong (vẫn vào được trang tài khoản để làm việc đó).
        </CardDescription>
      </CardHeader>
      <CardContent>
        {p ? (
          <p className="ce-text-sm" style={{ marginBottom: 12 }}>
            Hợp đồng: <Badge size="sm" variant={p.contract_state === "active" ? "success" : "warn"}>{STATE_LABEL[p.contract_state]}</Badge>
            {p.contract_ends_at ? ` · hết hạn ${DATE_FMT.format(new Date(p.contract_ends_at))}` : ""}
            {p.contract_state === "grace" && p.contract_locks_at
              ? ` · khoá chờ từ ${DATE_FMT.format(new Date(p.contract_locks_at))}`
              : ""}
            {" · "}
            {p.members_without_mfa} thành viên chưa bật MFA
          </p>
        ) : null}
        <form className="site-stack site-stack--sm" onSubmit={submit} noValidate>
          <label className="ce-checkbox-label" htmlFor="policy-mfa">
            <input
              id="policy-mfa"
              type="checkbox"
              checked={requireMfa}
              onChange={(e) => setRequireMfa(e.target.checked)}
            />
            <span>Bắt buộc xác thực 2 lớp (MFA) cho mọi thành viên</span>
          </label>
          <InputField
            id="policy-hours"
            label="Thời gian tối đa của một phiên đăng nhập (giờ)"
            type="number"
            min={1}
            max={720}
            placeholder="để trống: mặc định hệ thống (30 ngày)"
            value={hours}
            error={error}
            onChange={(e) => setHours(e.target.value)}
          />
          <div>
            <Button type="submit" variant="primary" disabled={save.isPending || !p}>
              Lưu chính sách
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

export function DomainsCard() {
  const client = useQueryClient();
  const domains = useQuery({ queryKey: DOMAINS_KEY, queryFn: authApi.domains });
  const [domain, setDomain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const refresh = () => void client.invalidateQueries({ queryKey: DOMAINS_KEY });

  const add = useMutation({
    mutationFn: () => authApi.addDomain(domain.trim()),
    onSuccess: () => {
      setDomain("");
      setError(null);
      refresh();
    },
    onError: (err) => setError(apiErrorMessage(err)),
  });
  const verify = useMutation({
    mutationFn: (d: string) => authApi.verifyDomain(d),
    onSuccess: (d) => {
      toast.success("Đã xác minh domain", d.domain);
      refresh();
    },
    onError: (err) => toast.error("Chưa xác minh được", apiErrorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: (d: string) => authApi.removeDomain(d),
    onSuccess: refresh,
    onError: (err) => toast.error("Không xoá được", apiErrorMessage(err)),
  });

  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Domain email của công ty</CardTitle>
        <CardDescription>
          Chỉ cấp được tài khoản cho email thuộc domain đã xác minh. Thêm bản ghi TXT vào DNS của domain rồi bấm
          xác minh; DNS có thể cần vài phút để cập nhật. Hệ thống tra DNS qua dịch vụ DNS-over-HTTPS; chỉ tên domain
          được gửi đi.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="ce-members-list">
          {(domains.data ?? []).map((d) => (
            <li key={d.domain} className="ce-members-row">
              <div className="ce-members-who">
                <strong>{d.domain}</strong>
                <span className="ce-text-muted-sm">
                  {d.verified
                    ? `Đã xác minh (${d.verified_by === "dns" ? "DNS" : "Operator"}) · ${d.accounts} tài khoản`
                    : "Chưa xác minh"}
                </span>
                {!d.verified && d.txt_name && d.txt_value ? (
                  <span className="ce-text-muted-sm">
                    Thêm bản ghi TXT: tên <code className="site-mono">{d.txt_name}</code>, giá trị{" "}
                    <code className="site-mono">{d.txt_value}</code>
                  </span>
                ) : null}
              </div>
              {!d.verified ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={verify.isPending}
                  onClick={() => verify.mutate(d.domain)}
                >
                  Xác minh
                </Button>
              ) : null}
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={remove.isPending || d.accounts > 0}
                title={d.accounts > 0 ? "Còn tài khoản dùng domain này" : undefined}
                onClick={() => {
                  if (window.confirm(`Xoá domain ${d.domain}?`)) remove.mutate(d.domain);
                }}
              >
                Xoá
              </Button>
            </li>
          ))}
        </ul>
        <form
          className="ce-members-invite"
          onSubmit={(e) => {
            e.preventDefault();
            if (domain.trim()) add.mutate();
          }}
          noValidate
        >
          <InputField
            id="domain-add"
            label="Thêm domain"
            placeholder="congty.vn"
            value={domain}
            error={error}
            onChange={(e) => {
              setDomain(e.target.value);
              setError(null);
            }}
          />
          <div className="ce-members-invite-submit">
            <Button type="submit" variant="primary" disabled={add.isPending || !domain.trim()}>
              Thêm
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
