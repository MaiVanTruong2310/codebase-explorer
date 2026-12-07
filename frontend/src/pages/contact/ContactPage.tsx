import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import "../../styles/pages-marketing.css";
import { useSearchParams } from "../../app/router";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import {
  BuildingIcon,
  CheckCircleIcon,
  ClockIcon,
  KeyIcon,
  MailIcon,
  ShieldCheckIcon,
} from "../../components/ui/Icons";
import { InputField, SelectField, TextareaField } from "../../components/ui/InputField";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../../features/auth/authStore";
import { validateEmail, validateRequiredText } from "../../features/auth/validation";
import { PLAN_SUMMARY } from "../../features/pricing/pricingData";

type ContactTopic = "enterprise" | "teams" | "support" | "security";

interface ContactErrors {
  name?: string | null;
  email?: string | null;
  company?: string | null;
  message?: string | null;
}

interface SubmittedReceipt {
  refCode: string;
  topic: ContactTopic;
  name: string;
  email: string;
  company: string;
  repoScale: string;
  message: string;
}

const TOPIC_OPTIONS: { value: ContactTopic; label: string }[] = [
  { value: "enterprise", label: "Tư vấn Enterprise KMS BYOK & VPC" },
  { value: "teams", label: "Báo giá Teams theo seat (2 – 500)" },
  { value: "support", label: "Hỗ trợ kỹ thuật & Tích hợp MCP" },
  { value: "security", label: "Thẩm định bảo mật & Báo cáo lỗ hổng" },
];

const REPO_SCALE_OPTIONS = [
  { value: "< 5 repo", label: "< 5 kho mã Python" },
  { value: "5 - 20 repo", label: "5 – 20 kho mã Python" },
  { value: "> 20 repo", label: "> 20 kho mã hoặc monorepo lớn" },
];

function resolveContactTopic(raw: string | null): ContactTopic {
  if (raw === "enterprise" || raw === "teams" || raw === "support" || raw === "security") {
    return raw;
  }
  return "enterprise";
}

/** Trang liên hệ tư vấn Enterprise KMS BYOK & hỗ trợ kỹ thuật (/contact). */
export function ContactPage() {
  const [searchParams] = useSearchParams();
  const session = useAuthStore((s) => s.session);

  const rawTopic = searchParams.get("topic") ?? searchParams.get("plan");
  const initialTopic = resolveContactTopic(rawTopic);

  const [topic, setTopic] = useState<ContactTopic>(initialTopic);

  useEffect(() => {
    setTopic(resolveContactTopic(rawTopic));
  }, [rawTopic]);
  const [name, setName] = useState<string>(session?.name ?? "");
  const [email, setEmail] = useState<string>(session?.email ?? "");
  const [company, setCompany] = useState<string>(session?.tenantName ?? "");
  const [repoScale, setRepoScale] = useState<string>("5 - 20 repo");
  const [message, setMessage] = useState<string>("");
  const [errors, setErrors] = useState<ContactErrors>({});
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [receipt, setReceipt] = useState<SubmittedReceipt | null>(null);

  function validateForm(): { valid: boolean; nextErrors: ContactErrors } {
    const trimmedMessage = message.trim();
    const nextErrors: ContactErrors = {
      name: validateRequiredText(name, "Họ và tên", 2),
      email: validateEmail(email),
      company: validateRequiredText(company, "Tên công ty", 2),
      message:
        trimmedMessage.length > 0
          ? validateRequiredText(trimmedMessage, "Nội dung yêu cầu", 15)
          : null,
    };
    const valid =
      !nextErrors.name && !nextErrors.email && !nextErrors.company && !nextErrors.message;
    return { valid, nextErrors };
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (submitting) return;
    const { valid, nextErrors } = validateForm();
    setErrors(nextErrors);

    if (!valid) {
      const firstErrorFieldId = nextErrors.name
        ? "contact-name"
        : nextErrors.email
          ? "contact-email"
          : nextErrors.company
            ? "contact-company"
            : "contact-message";
      document.getElementById(firstErrorFieldId)?.focus();
      return;
    }

    setSubmitting(true);
    void sendContact();
  }

  /** Gửi yêu cầu tới backend (POST /api/contact); Operator xử lý ở khu Operator. */
  async function sendContact() {
    try {
      const res = await fetch("/api/contact", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          topic,
          name: name.trim(),
          email: email.trim(),
          company: company.trim(),
          size: repoScale,
          message: message.trim() || "Yêu cầu tư vấn (không ghi chú thêm)",
        }),
      });
      if (!res.ok) {
        let detail = "Không gửi được yêu cầu, thử lại sau.";
        try {
          const body = (await res.json()) as { detail?: unknown };
          if (typeof body.detail === "string") detail = body.detail;
        } catch {
          // giữ thông báo mặc định
        }
        toast.error("Chưa gửi được yêu cầu", detail);
        return;
      }
      const { reference } = (await res.json()) as { reference: string };
      setReceipt({
        refCode: reference,
        topic,
        name: name.trim(),
        email: email.trim(),
        company: company.trim(),
        repoScale,
        message: message.trim(),
      });
      toast.success("Đã ghi nhận yêu cầu tư vấn", `Mã tham chiếu: ${reference}`);
    } catch {
      toast.error("Chưa gửi được yêu cầu", "Không kết nối được máy chủ.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleReset() {
    setReceipt(null);
    setErrors({});
    setMessage("");
  }

  const activeTopicLabel =
    TOPIC_OPTIONS.find((opt) => opt.value === topic)?.label ?? TOPIC_OPTIONS[0].label;

  return (
    <SiteLayout>
      <section className="site-section site-hero-glow">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-head">
            <div className="ce-mkt-eyebrow">
              <Badge variant="accent" size="md" mono>
                Chủ đề: {topic}
              </Badge>
              <Badge variant="success" size="md" dot>
                Enterprise BYOK &amp; Teams
              </Badge>
            </div>
            <h1 className="site-h1">Liên hệ Tư vấn &amp; Hỗ trợ Kỹ thuật</h1>
            <p className="site-lead">
              Trao đổi với đội ngũ kỹ sư về triển khai Enterprise VPC, cấu hình AWS KMS BYOK hoặc
              báo giá gói Teams theo số seat.
            </p>
          </div>

          <div className="ce-contact-grid">
            {/* Cột trái: Thông tin kỹ thuật & SLA */}
            <div className="site-stack">
              <Card variant="default" padding="md">
                <CardHeader>
                  <CardTitle as="h2">Kênh tiếp nhận &amp; Thời gian phản hồi</CardTitle>
                  <CardDescription>
                    Hỗ trợ trực tiếp bởi kỹ sư triển khai AST &amp; hạ tầng bảo mật.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="site-stack site-stack--sm">
                    <div className="ce-compare-item">
                      <span className="ce-compare-icon ce-icon-accent">
                        <MailIcon size={16} />
                      </span>
                      <div>
                        <strong className="ce-block-title">
                          Enterprise &amp; Báo giá Teams
                        </strong>
                        <span className="ce-mkt-muted site-mono">
                          enterprise@codebase-explorer.vn
                        </span>
                      </div>
                    </div>

                    <div className="ce-compare-item">
                      <span className="ce-compare-icon ce-icon-success">
                        <ShieldCheckIcon size={16} />
                      </span>
                      <div>
                        <strong className="ce-block-title">
                          Bảo mật &amp; KMS BYOK
                        </strong>
                        <span className="ce-mkt-muted site-mono">
                          security@codebase-explorer.vn
                        </span>
                      </div>
                    </div>

                    <div className="ce-compare-item">
                      <span className="ce-compare-icon ce-icon-warn">
                        <ClockIcon size={16} />
                      </span>
                      <div>
                        <strong className="ce-block-title">
                          Thời gian phản hồi dự kiến
                        </strong>
                        <span className="ce-mkt-muted">
                          {PLAN_SUMMARY.enterprise.name}: {PLAN_SUMMARY.enterprise.support};{" "}
                          {PLAN_SUMMARY.teams.name}: {PLAN_SUMMARY.teams.support};{" "}
                          {PLAN_SUMMARY.pro.name}: {PLAN_SUMMARY.pro.support}.
                        </span>
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>

              <Card variant="muted" padding="md">
                <CardHeader>
                  <div className="site-cluster site-cluster--sm">
                    <KeyIcon size={17} />
                    <CardTitle as="h3">Triển khai Enterprise KMS BYOK</CardTitle>
                    <PlannedTag label="Đang phát triển" />
                  </div>
                  <CardDescription>
                    KMS BYOK và bản VPC/self-host chưa phát hành; có thể trao đổi trước về yêu cầu.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <ul className="ce-docs-list">
                    <li>Kiểm thử IAM Key Policy (GenerateDataKey / Decrypt theo tenant_id).</li>
                    <li>Đóng gói VPC / Self-host kèm PostgreSQL cách ly và worker riêng.</li>
                    <li>Ước tính kích thước hàng đợi SQS &amp; GitHub App cho kho mã &gt; 20 repo.</li>
                  </ul>
                  <div className="site-cluster">
                    <ButtonLink to="/security" variant="soft" size="sm">
                      Xem kiến trúc bảo mật
                    </ButtonLink>
                    <ButtonLink to="/pricing" variant="ghost" size="sm">
                      Quay lại Bảng giá
                    </ButtonLink>
                  </div>
                </CardContent>
              </Card>
            </div>

            {/* Cột phải: Form liên hệ hoặc Biên nhận xác nhận */}
            {receipt ? (
              <Card variant="accent" padding="lg">
                <CardHeader>
                  <div className="site-cluster site-cluster--sm ce-icon-success">
                    <CheckCircleIcon size={22} />
                    <Badge variant="success" size="md" mono>
                      {receipt.refCode}
                    </Badge>
                  </div>
                  <CardTitle as="h2">Đã nhận yêu cầu thành công</CardTitle>
                  <CardDescription>
                    Cảm ơn {receipt.name}. Yêu cầu đã được gửi tới máy chủ; chúng tôi sẽ liên hệ
                    lại qua {receipt.email}. Giữ mã tham chiếu để tra cứu.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="ce-callout ce-callout--success ce-callout--stack">
                    <div>
                      <strong>Chủ đề:</strong> {activeTopicLabel}
                    </div>
                    <div>
                      <strong>Người liên hệ:</strong> {receipt.name} ({receipt.email})
                    </div>
                    <div>
                      <strong>Công ty / Tổ chức:</strong> {receipt.company} &bull;{" "}
                      {receipt.repoScale}
                    </div>
                    {receipt.message ? (
                      <div className="site-break">
                        <strong>Nội dung:</strong> {receipt.message}
                      </div>
                    ) : null}
                  </div>
                  <div className="site-cluster">
                    <Button variant="secondary" size="md" onClick={handleReset}>
                      Gửi yêu cầu khác
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ) : (
              <Card variant="elevated" padding="lg">
                <CardHeader>
                  <CardTitle as="h2">Gửi yêu cầu tư vấn kỹ thuật</CardTitle>
                  <CardDescription>
                    Điền thông tin liên hệ bên dưới. Biểu mẫu kiểm tra hợp lệ trực tiếp trên trình
                    duyệt và cấp mã tham chiếu tức thì.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form className="site-stack" noValidate onSubmit={handleSubmit}>
                    <SelectField
                      id="contact-topic"
                      label="Chủ đề trao đổi"
                      value={topic}
                      onChange={(e) => setTopic(e.target.value as ContactTopic)}
                      options={TOPIC_OPTIONS}
                    />

                    <InputField
                      id="contact-name"
                      label="Họ và tên"
                      required
                      autoComplete="name"
                      placeholder="Nguyễn Minh Anh"
                      value={name}
                      error={errors.name}
                      onChange={(e) => {
                        setName(e.target.value);
                        if (errors.name) setErrors((prev) => ({ ...prev, name: null }));
                      }}
                    />

                    <InputField
                      id="contact-email"
                      type="email"
                      label="Email công việc"
                      required
                      autoComplete="email"
                      placeholder="cto@congty.vn"
                      value={email}
                      error={errors.email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (errors.email) setErrors((prev) => ({ ...prev, email: null }));
                      }}
                    />

                    <InputField
                      id="contact-company"
                      label="Tên công ty / Tổ chức"
                      required
                      autoComplete="organization"
                      leftIcon={<BuildingIcon size={15} />}
                      placeholder="Acme Tech Vietnam"
                      value={company}
                      error={errors.company}
                      onChange={(e) => {
                        setCompany(e.target.value);
                        if (errors.company) setErrors((prev) => ({ ...prev, company: null }));
                      }}
                    />

                    <SelectField
                      id="contact-scale"
                      label="Quy mô codebase Python"
                      value={repoScale}
                      onChange={(e) => setRepoScale(e.target.value)}
                      options={REPO_SCALE_OPTIONS}
                    />

                    <TextareaField
                      id="contact-message"
                      label="Nội dung chi tiết"
                      placeholder="Mô tả nhu cầu AWS KMS BYOK, số lượng seat Teams hoặc yêu cầu tích hợp GitHub App / MCP..."
                      hint="Tối thiểu 15 ký tự khi nhập nội dung chi tiết."
                      value={message}
                      error={errors.message}
                      onChange={(e) => {
                        setMessage(e.target.value);
                        if (errors.message) setErrors((prev) => ({ ...prev, message: null }));
                      }}
                    />

                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      fullWidth
                      loading={submitting}
                    >
                      {submitting ? "Đang gửi yêu cầu..." : "Gửi yêu cầu tư vấn"}
                    </Button>
                  </form>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default ContactPage;
