import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { toast } from "../../components/ui/Toast";
import { useThemeStore } from "../auth/themeStore";
import { THEMES, type ThemeDef, type ThemeId } from "../auth/themes";
import "../../styles/theme-preview.css";

/**
 * Chọn giao diện (Console → Giao diện). Bấm một thẻ để xem trước trong khung mô phỏng
 * Console; chỉ khi bấm "Áp dụng" mới đổi giao diện thật. Lựa chọn lưu ở localStorage của
 * trình duyệt này (khoá `ce.theme`), không lên máy chủ.
 */

/** Khung mô phỏng một màn Console, tô theo đúng bộ biến màu của giao diện `def`. */
function ThemePreview({ def, large = false }: { def: ThemeDef; large?: boolean }) {
  return (
    <div
      className={`ce-tp${large ? " ce-tp--large" : ""}`}
      data-theme={def.base}
      data-palette={def.palette ?? undefined}
      aria-hidden="true"
    >
      <div className="ce-tp-top">
        <span className="ce-tp-dot" />
        <span className="ce-tp-title">Console</span>
        <span className="ce-tp-chip">workspace</span>
      </div>
      <div className="ce-tp-body">
        <div className="ce-tp-side">
          <span className="ce-tp-nav ce-tp-nav--active">Repo &amp; Explorer</span>
          <span className="ce-tp-nav">Tổng quan</span>
          <span className="ce-tp-nav">Hồ sơ</span>
        </div>
        <div className="ce-tp-main">
          <div className="ce-tp-row">
            <span className="ce-tp-kind ce-tp-kind--class">class</span>
            <span className="ce-tp-kind ce-tp-kind--function">function</span>
            <span className="ce-tp-kind ce-tp-kind--method">method</span>
            <span className="ce-tp-kind ce-tp-kind--mcp">mcp</span>
          </div>
          <pre className="ce-tp-code">
            <span className="ce-tp-c">{"# gọi tới 3 hàm"}</span>
            {"\n"}
            <span className="ce-tp-k">def</span> <span className="ce-tp-f">scan_repo</span>
            {"("}
            <span className="ce-tp-t">path</span>
            {"):"}
            {"\n    "}
            <span className="ce-tp-k">return</span> <span className="ce-tp-f">analyze</span>
            {"("}
            <span className="ce-tp-s">"main"</span>
            {", "}
            <span className="ce-tp-n">20000</span>
            {")"}
          </pre>
          <div className="ce-tp-row">
            <span className="ce-tp-btn">Quét lại</span>
            <span className="ce-tp-btn ce-tp-btn--ghost">Hủy</span>
            <span className="ce-tp-status ce-tp-status--ok">Thành công</span>
            <span className="ce-tp-status ce-tp-status--warn">Cảnh báo</span>
            <span className="ce-tp-status ce-tp-status--bad">Lỗi</span>
          </div>
          {large ? (
            <svg className="ce-tp-graph" viewBox="0 0 240 70" role="presentation">
              <line x1="48" y1="35" x2="120" y2="35" className="ce-tp-edge ce-tp-edge--in" />
              <line x1="120" y1="35" x2="192" y2="35" className="ce-tp-edge ce-tp-edge--out" />
              <rect x="10" y="22" width="76" height="26" rx="6" className="ce-tp-node ce-tp-node--a" />
              <rect x="82" y="22" width="76" height="26" rx="6" className="ce-tp-node ce-tp-node--sel" />
              <rect x="154" y="22" width="76" height="26" rx="6" className="ce-tp-node ce-tp-node--b" />
            </svg>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function ConsoleAppearancePage() {
  const theme = useThemeStore((s) => s.theme);
  const setTheme = useThemeStore((s) => s.setTheme);
  const resetTheme = useThemeStore((s) => s.resetTheme);
  // Giao diện đang xem trước (chưa chắc đã áp dụng). Ban đầu là giao diện hiện tại.
  const current: ThemeId | "system" = theme;
  const [candidateId, setCandidateId] = useState<ThemeId>(
    current === "system" ? "dark" : current,
  );
  const candidate = THEMES.find((t) => t.id === candidateId) ?? THEMES[0];
  const applied = current === candidate.id;

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Giao diện</h1>
        <p className="ce-console-lead">
          Chọn bộ màu cho Console, trang giới thiệu, đồ thị và phần xem code. Bấm một thẻ để xem
          trước, rồi bấm Áp dụng. Lựa chọn chỉ lưu trong trình duyệt này.
        </p>
      </header>

      <div className="site-stack site-stack--md">
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Bộ giao diện</CardTitle>
            <CardDescription>
              Đang dùng:{" "}
              <strong>
                {current === "system"
                  ? "Theo hệ thống"
                  : (THEMES.find((t) => t.id === current)?.label ?? "Tối")}
              </strong>
              .
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="ce-tp-grid" role="group" aria-label="Chọn giao diện để xem trước">
              {THEMES.map((def) => (
                <button
                  key={def.id}
                  type="button"
                  className="ce-tp-card"
                  aria-pressed={candidateId === def.id}
                  onClick={() => setCandidateId(def.id)}
                >
                  <ThemePreview def={def} />
                  <span className="ce-tp-card-label">
                    {def.label}
                    {current === def.id ? <em> · đang dùng</em> : null}
                  </span>
                  <span className="ce-tp-card-desc">{def.description}</span>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Xem trước: {candidate.label}</CardTitle>
            <CardDescription>
              Khung dưới đây mô phỏng một màn Console với màu của giao diện này.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ThemePreview def={candidate} large />
            <div className="ce-tp-actions">
              <Button
                type="button"
                disabled={applied}
                onClick={() => {
                  setTheme(candidate.id);
                  toast.info(`Đã áp dụng giao diện: ${candidate.label}`);
                }}
              >
                {applied ? "Đang áp dụng" : "Áp dụng giao diện này"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={current === "system"}
                onClick={() => {
                  setTheme("system");
                  toast.info("Đã chuyển sang theo hệ thống");
                }}
              >
                Theo hệ thống
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Dữ liệu giao diện</CardTitle>
            <CardDescription>
              Giao diện được lưu trong localStorage của trình duyệt này, khoá <code>ce.theme</code>
              . Không gửi lên máy chủ và không dùng cookie. Xoá để quay về mặc định (Tối); các
              dữ liệu khác của trang không bị đụng tới.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                resetTheme();
                setCandidateId("dark");
                toast.info("Đã xoá giao diện đã lưu, quay về mặc định");
              }}
            >
              Đặt lại giao diện
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
