import { useState } from "react";
import "../../styles/pages-marketing.css";
import { useRouter } from "../../app/router";
import { billingPath } from "../../features/console/consolePaths";
import { SiteLayout } from "../../components/layout/SiteLayout";
import { Accordion } from "../../components/ui/Accordion";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { ArrowRightIcon, CheckIcon, SparklesIcon } from "../../components/ui/Icons";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { type FlakeStage, SnowflakeStage } from "../../components/ui/SnowflakeStage";
import { toast } from "../../components/ui/Toast";
import { type BillingCycle, useAuthStore } from "../../features/auth/authStore";
import { planRank, useSetTenantPlan, useTenantPlan } from "../../features/plan/plan";
import { PricingComparisonTable } from "../../features/pricing/PricingComparisonTable";
import {
  PLAN_LIMITS_NOTE,
  PLAN_SUMMARY,
  PRICING_FAQS,
  PRICING_TIERS,
  type PricingTier,
  formatVnd,
} from "../../features/pricing/pricingData";
import { unitPriceOf, useLatestPriceState } from "../../features/pricing/priceBook";
import { SeatEstimator } from "../../features/pricing/SeatEstimator";

/** Bông tuyết trên thẻ gói: gói càng lớn càng nhiều nhánh (2, 4, 6, 6 có tách đôi). */
const TIER_FLAKE: Record<PricingTier["id"], FlakeStage> = {
  starter: 1,
  pro: 2,
  teams: 3,
  enterprise: 4,
};

/** Trang bảng giá 4 tầng SaaS (/pricing). */
export function PricingPage() {
  const session = useAuthStore((s) => s.session);
  const selectedPlan = useAuthStore((s) => s.selectedPlan);
  const storedCycle = useAuthStore((s) => s.billingCycle);
  const setPlan = useAuthStore((s) => s.setPlan);
  const setWorkspacePlan = useSetTenantPlan();
  const { navigate } = useRouter();
  // Gói đang dùng lấy từ backend, không lấy `selectedPlan` (lựa chọn lưu trên trình duyệt, cũ
  // khi gói hết hạn hay vừa được Operator duyệt). Chưa có workspace thì không có gói nào.
  const hasWorkspace = session !== null && session.tenantId !== "";
  const tenantPlan = useTenantPlan(hasWorkspace);
  const currentPlan = hasWorkspace ? tenantPlan.data?.plan : undefined;
  const isOwner = session?.workspaceRole === "owner";

  const [cycle, setCycle] = useState<BillingCycle>(storedCycle);
  const [seats, setSeats] = useState<number>(2);
  // Giá theo phiên bản bảng giá mới nhất do Operator phát hành.
  const { version: prices, ready: pricesReady } = useLatestPriceState();
  // Mức giảm khi trả năm tính riêng từng gói: Operator có thể đặt giá năm của Pro và Teams
  // khác nhau. Nút chuyển chu kỳ ghi mức cao nhất ("tới -X%") khi hai gói không bằng nhau.
  const discountOf = (id: "pro" | "teams") =>
    Math.round((1 - prices.prices[id].annual / Math.max(1, prices.prices[id].monthly)) * 100);
  const proDiscount = discountOf("pro");
  const teamsDiscount = discountOf("teams");
  const annualDiscount = Math.max(proDiscount, teamsDiscount);
  const discountBadge = proDiscount === teamsDiscount
    ? `-${annualDiscount}%` : `tới -${annualDiscount}%`;

  function handleCycleChange(nextCycle: BillingCycle) {
    setCycle(nextCycle);
    setPlan(selectedPlan, nextCycle);
  }

  function handleSignedInPlanSelect(tier: PricingTier) {
    if (!hasWorkspace) {
      toast.warn("Chưa có workspace", "Tạo workspace trước, rồi chọn gói cho workspace đó.");
      navigate("/welcome");
      return;
    }
    // Gói thuộc workspace và chỉ owner đổi được (backend dùng OwnerDep; admin cũng bị 403).
    if (!isOwner) {
      toast.warn("Chỉ owner được đổi gói",
        "Gói của workspace do owner quản lý. Liên hệ owner để nâng, gia hạn hoặc hạ gói.");
      return;
    }
    if (currentPlan === undefined) {
      toast.warn("Đang tải gói hiện tại", "Thử lại sau giây lát.");
      return;
    }
    // Nâng gói hoặc gia hạn phải trả tiền: tạo yêu cầu VietQR ở trang thanh toán, không gọi
    // PUT /tenant/plan (backend trả 402 với gói cao hơn, no-op với chính gói đang dùng).
    if (planRank(tier.id) >= planRank(currentPlan)) {
      navigate(billingPath(tier.id, cycle, tier.id === "teams" ? seats : undefined));
      return;
    }
    if (currentPlan === "enterprise") {
      toast.warn("Gói Enterprise đổi theo hợp đồng", "Liên hệ đội vận hành qua trang Liên hệ.");
      return;
    }
    // Hạ gói có hiệu lực ngay, nên hỏi lại trước (bấm nhầm thẻ là mất kỳ đã trả).
    const effects = [
      `Hạ gói ${PLAN_SUMMARY[currentPlan].name} xuống ${tier.name}? Việc này có hiệu lực ngay.`,
      tier.id === "starter"
        ? "Kỳ đã trả của gói hiện tại bị bỏ và không được hoàn tiền."
        : "Ngày hết hạn đã trả được giữ nguyên.",
      "Yêu cầu nâng gói hoặc gia hạn đang chờ duyệt (nếu có) sẽ bị huỷ.",
      "Repo và thành viên vẫn giữ nguyên, nhưng vượt hạn mức gói mới thì không thêm được.",
    ];
    if (!window.confirm(effects.join("\n\n"))) return;
    setWorkspacePlan.mutate(tier.id, {
      onSuccess: () => {
        setPlan(tier.id, cycle);
        // Hạ gói không đổi chu kỳ đã trả, nên không ghi chu kỳ trong thông báo.
        toast.success(
          "Đã cập nhật gói dịch vụ",
          `Workspace ${session?.tenantName ?? ""} đang dùng gói ${tier.name}.`,
        );
      },
      onError: (err) => toast.warn("Chưa đổi được gói", err.message),
    });
  }

  const faqAccordionItems = PRICING_FAQS.map((item) => ({
    id: item.id,
    title: item.question,
    content: <p className="ce-m-0">{item.answer}</p>,
  }));

  return (
    <SiteLayout className="site-shell--framed">
      {/* Header & Billing Toggle */}
      <section className="site-section site-hero-glow">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-head">
            <div className="ce-mkt-eyebrow">
              <span className="ce-dev-shiny-badge">
                <SparklesIcon size={13} />
                <span>Thanh toán bằng chuyển khoản VietQR</span>
              </span>
            </div>
            <h1 className="site-h1">
              Bảng giá <span className="ce-dev-gradient-text">đơn giản</span>, theo quy mô đội
              ngũ
            </h1>
            <p className="site-lead">
              Bắt đầu miễn phí với một repo. Nâng cấp khi cần phân tích ảnh hưởng trên nhiều repo,
              làm việc nhóm, hoặc tự giữ khóa mã hóa.
            </p>
          </div>

          <div className="ce-billing-bar">
            <div className="ce-billing-toggle" role="group" aria-label="Chu kỳ thanh toán">
              <button
                type="button"
                className="ce-billing-btn"
                aria-pressed={cycle === "monthly"}
                onClick={() => handleCycleChange("monthly")}
              >
                Thanh toán hàng tháng
              </button>
              <button
                type="button"
                className="ce-billing-btn"
                aria-pressed={cycle === "annual"}
                onClick={() => handleCycleChange("annual")}
              >
                <span>Thanh toán hàng năm</span>
                {pricesReady && annualDiscount > 0 ? (
                  <Badge variant="success" size="sm">
                    {discountBadge}
                  </Badge>
                ) : null}
              </button>
            </div>

            <div className="site-cluster">
              {session ? (
                <ButtonLink to="/console/settings?tab=billing" variant="secondary" size="md">
                  Quản lý gói trong console
                </ButtonLink>
              ) : null}
            </div>
          </div>

          {/* 4 Tier Cards */}
          <div className="ce-pricing-grid">
            {PRICING_TIERS.map((tier) => {
              const unitPrice = unitPriceOf(prices, tier.id, cycle);
              // Gói trả phí chưa có giá từ server: hiện "…" thay vì giá mặc định rồi nhảy số.
              const priceLoading = !pricesReady && (tier.id === "pro" || tier.id === "teams");
              const isCurrentUserPlan = currentPlan === tier.id;

              return (
                <Card
                  key={tier.id}
                  variant={tier.popular ? "accent" : "default"}
                  padding="md"
                  className="ce-pricing-card"
                >
                  <CardHeader>
                    <div className="ce-pricing-badges">
                      {tier.popular ? (
                        <Badge variant="accent" size="sm">
                          Phổ biến
                        </Badge>
                      ) : null}
                      {isCurrentUserPlan ? (
                        <Badge variant="success" size="sm" dot>
                          Gói đang dùng
                        </Badge>
                      ) : null}
                    </div>
                    <div className="ce-pricing-title-row">
                      <SnowflakeStage stage={TIER_FLAKE[tier.id]} size={30} />
                      <CardTitle as="h2">{tier.name}</CardTitle>
                    </div>
                    <CardDescription>{tier.tagline}</CardDescription>
                  </CardHeader>

                  <CardContent>
                    <div className="ce-pricing-price-wrap">
                      <span className="ce-pricing-price">
                        {priceLoading
                          ? "…"
                          : unitPrice === null
                            ? "Liên hệ"
                            : formatVnd(unitPrice)}
                      </span>
                      <span className="ce-pricing-period">
                        {unitPrice === null
                          ? tier.unitLabel
                          : tier.id === "starter"
                            ? tier.unitLabel
                            : `${tier.unitLabel}${cycle === "annual" ? " • thanh toán năm" : ""}`}
                      </span>
                      {tier.id === "pro" && cycle === "annual" && pricesReady ? (
                        <span className="ce-mkt-muted site-mono ce-text-xs">
                          {formatVnd(prices.prices.pro.annual * 12)}/năm (tiết kiệm{" "}
                          {proDiscount}%)
                        </span>
                      ) : null}
                    </div>

                    {tier.id === "teams" && !priceLoading ? (
                      <SeatEstimator seats={seats} cycle={cycle} onSeatsChange={setSeats} />
                    ) : null}

                    <ul className="ce-pricing-features">
                      {tier.features.map((feat) => (
                        <li
                          key={feat.text}
                          className={`ce-pricing-feature${feat.planned ? " ce-pricing-feature--planned" : ""}`}
                        >
                          <span className="ce-pricing-feature-icon" aria-hidden="true">
                            <CheckIcon size={15} />
                          </span>
                          <span>
                            {feat.text}
                            {feat.planned ? (
                              <>
                                {" "}
                                <PlannedTag />
                              </>
                            ) : null}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </CardContent>

                  <CardFooter>
                    {tier.id === "enterprise" ? (
                      <ButtonLink
                        to="/contact?plan=enterprise&topic=enterprise"
                        variant="secondary"
                        size="md"
                        fullWidth
                        rightIcon={<ArrowRightIcon size={15} />}
                      >
                        {tier.ctaLabel}
                      </ButtonLink>
                    ) : session !== null ? (
                      <Button
                        variant={tier.popular ? "primary" : "secondary"}
                        size="md"
                        fullWidth
                        disabled={isCurrentUserPlan}
                        onClick={() => handleSignedInPlanSelect(tier)}
                      >
                        {isCurrentUserPlan ? "Đang sử dụng gói này" : tier.ctaLabel}
                      </Button>
                    ) : (
                      <ButtonLink
                        to={`/register?plan=${tier.id}&cycle=${cycle}${tier.id === "teams" ? `&seats=${seats}` : ""}`}
                        variant={tier.popular ? "primary" : "secondary"}
                        size="md"
                        fullWidth
                        onClick={() => setPlan(tier.id, cycle)}
                        rightIcon={<ArrowRightIcon size={15} />}
                      >
                        {tier.ctaLabel}
                      </ButtonLink>
                    )}
                  </CardFooter>
                </Card>
              );
            })}
          </div>
        </div>
      </section>

      {/* Bảng so sánh chi tiết */}
      <section className="site-section ce-mkt-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">01 // SO SÁNH</span>
            <h2 className="site-h2">So sánh chi tiết các gói</h2>
            <p className="site-lead">
              Gói nào cũng không lưu mã nguồn trong database. Dòng có nhãn{" "}
              <PlannedTag /> là tính năng đang phát triển.
            </p>
            <p className="site-lead">{PLAN_LIMITS_NOTE}</p>
          </div>

          <PricingComparisonTable />
        </div>
      </section>

      {/* FAQ Accordion */}
      <section className="site-section ce-mkt-divider">
        <div className="site-container site-stack site-stack--lg">
          <div className="ce-mkt-section-head">
            <span className="ce-dev-kicker-num site-mono">02 // HỎI ĐÁP</span>
            <h2 className="site-h2">Câu hỏi thường gặp</h2>
          </div>

          <div className="ce-mkt-faq-wrap">
            <Accordion items={faqAccordionItems} allowMultiple />
          </div>

          <div className="site-cluster">
            <ButtonLink to="/security" variant="secondary" size="md">
              Xem kiến trúc bảo mật
            </ButtonLink>
            <ButtonLink to="/contact?plan=enterprise&topic=enterprise" variant="ghost" size="md">
              Liên hệ tư vấn doanh nghiệp
            </ButtonLink>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}

export default PricingPage;
