import { useEffect, useRef, useState } from "react";
import { SnowflakeGrow } from "../../components/ui/SnowflakeGrow";
import demo from "./django-demo.json";

/**
 * Demo trên hero: phạm vi ảnh hưởng thật khi sửa một hàm của Django.
 *
 * Dữ liệu trong `django-demo.json` do `scripts/demo/build_home_demo.py` sinh ra từ các truy vấn
 * `impact` và `graph` của backend trên Django đã quét. Trang chủ không gọi API khi mở.
 */

type Confidence = "high" | "medium" | "low";

interface DemoCaller {
  name: string;
  path: string;
  confidence: Confidence;
  isTest: boolean;
}

interface DemoFunction {
  id: string;
  label: string;
  path: string;
  line: number;
  affectedTotal: number;
  testsTotal: number;
  byDepth: { depth: number; code: number; tests: number }[];
  callersTotal: number;
  callers: DemoCaller[];
}

const FUNCTIONS = demo.functions as DemoFunction[];
const SHORT_COMMIT = demo.commit.slice(0, 7);
const VISIBLE_CALLERS = 4; // giữ khung demo vừa màn hình đầu

const fmt = new Intl.NumberFormat("vi-VN");

/** Đếm từ giá trị cũ tới giá trị mới; tắt hiệu ứng khi người dùng chọn giảm chuyển động. */
function useCountUp(target: number, durationMs = 700): number {
  const [value, setValue] = useState(target);
  const fromRef = useRef(target);

  useEffect(() => {
    const from = fromRef.current;
    const reduce =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || from === target) {
      fromRef.current = target;
      setValue(target);
      return;
    }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - (1 - t) ** 3;
      setValue(Math.round(from + (target - from) * eased));
      if (t < 1) frame = requestAnimationFrame(tick);
      else fromRef.current = target;
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      fromRef.current = target;
    };
  }, [target, durationMs]);

  return value;
}

function Stat({ value, label }: { value: number; label: string }) {
  const shown = useCountUp(value);
  return (
    <div className="ce-dj-stat">
      <span className="ce-dj-stat-val">{fmt.format(shown)}</span>
      <span className="ce-dj-stat-label">{label}</span>
    </div>
  );
}

export function DjangoImpactDemo() {
  const [selectedId, setSelectedId] = useState(FUNCTIONS[0].id);
  const fn = FUNCTIONS.find((f) => f.id === selectedId) ?? FUNCTIONS[0];
  const maxPerDepth = Math.max(1, ...fn.byDepth.map((d) => d.code + d.tests));
  const shownCallers = fn.callers.slice(0, VISIBLE_CALLERS);
  const moreCallers = fn.callersTotal - shownCallers.length;

  return (
    <div className="ce-gp-shell ce-gp-shell--beam ce-dj" aria-label="Demo phạm vi ảnh hưởng trên Django">
      <div className="ce-gp-chrome" aria-hidden="true">
        <div className="ce-gp-dots">
          <span className="ce-gp-dot ce-gp-dot--close" />
          <span className="ce-gp-dot ce-gp-dot--min" />
          <span className="ce-gp-dot ce-gp-dot--max" />
        </div>
        <span className="ce-gp-addr site-mono">django @ {SHORT_COMMIT} · impact</span>
        <span className="ce-gp-live-pill site-mono">DỮ LIỆU THẬT</span>
      </div>

      <div className="ce-dj-body">
        <p className="ce-dj-question">Nếu bạn sửa hàm này trong Django…</p>
        <div className="ce-dj-picker" role="group" aria-label="Chọn hàm Django">
          {FUNCTIONS.map((f) => (
            <button
              key={f.id}
              type="button"
              className="ce-dj-fn"
              aria-pressed={f.id === fn.id}
              onClick={() => setSelectedId(f.id)}
            >
              <span className="ce-dj-fn-name site-mono">{f.label}()</span>
              <span className="ce-dj-fn-path site-mono">{f.path}</span>
            </button>
          ))}
        </div>

        <div className="ce-dj-stats" aria-live="polite">
          <Stat value={fn.affectedTotal} label="hàm bị ảnh hưởng, gồm cả test" />
          <Stat value={fn.testsTotal} label="test cần chạy lại" />
          <Stat value={fn.callersTotal} label="nơi gọi trực tiếp" />
        </div>

        <div className="ce-dj-section-label">
          <SnowflakeGrow key={fn.id} className="ce-dj-flake" />
          <span>Lan theo từng tầng gọi</span>
        </div>
        <ol className="ce-dj-depths">
          {fn.byDepth.map((d) => {
            const total = d.code + d.tests;
            return (
              <li key={`${fn.id}-${d.depth}`} className="ce-dj-depth">
                <span className="ce-dj-depth-label site-mono">tầng {d.depth}</span>
                <span
                  className="ce-dj-bar"
                  role="img"
                  aria-label={`Tầng ${d.depth}: ${d.code} hàm, ${d.tests} test`}
                >
                  <span
                    className="ce-dj-bar-code"
                    style={{
                      width: `${(d.code / maxPerDepth) * 100}%`,
                      animationDelay: `${(d.depth - 1) * 90}ms`,
                    }}
                  />
                  <span
                    className="ce-dj-bar-tests"
                    style={{
                      width: `${(d.tests / maxPerDepth) * 100}%`,
                      animationDelay: `${(d.depth - 1) * 90}ms`,
                    }}
                  />
                </span>
                <span className="ce-dj-depth-count site-mono">{fmt.format(total)}</span>
              </li>
            );
          })}
        </ol>
        <div className="ce-dj-legend">
          <span>
            <i className="ce-dj-swatch ce-dj-swatch--code" aria-hidden="true" /> hàm
          </span>
          <span>
            <i className="ce-dj-swatch ce-dj-swatch--tests" aria-hidden="true" /> test
          </span>
        </div>

        <div className="ce-dj-section-label">
          <span>Một vài nơi gọi trực tiếp</span>
        </div>
        <ul className="ce-dj-callers">
          {shownCallers.map((c) => (
            <li key={`${c.path}::${c.name}`} className="ce-dj-caller">
              <span
                className={`ce-conf-circle ce-conf-circle--${c.confidence}`}
                title={`Độ tin cậy: ${c.confidence}`}
                aria-hidden="true"
              />
              <span className="ce-dj-caller-name site-mono">{c.name}</span>
              {c.isTest ? <span className="ce-dj-tag">test</span> : null}
              <span className="ce-dj-caller-path site-mono">{c.path}</span>
            </li>
          ))}
          {moreCallers > 0 ? (
            <li className="ce-dj-more">và {fmt.format(moreCallers)} nơi khác</li>
          ) : null}
        </ul>
      </div>

      <p className="ce-dj-foot">
        Truy vấn <code>impact</code> độ sâu {demo.depth}, độ tin cậy từ vừa trở lên, trên Django
        commit {SHORT_COMMIT}. Phân tích tĩnh nên không thấy lời gọi qua template, signal hay{" "}
        <code>getattr</code>.
      </p>
    </div>
  );
}
