import { CheckCircleIcon } from "../../components/ui/Icons";
import { SnowflakeStage } from "../../components/ui/SnowflakeStage";
import { evaluatePasswordStrength } from "../../features/auth/validation";

export interface PasswordStrengthMeterProps {
  password: string;
  id?: string;
}

/** Thanh đo độ mạnh mật khẩu 4 mức kèm danh sách 4 tiêu chí kiểm tra. */
export function PasswordStrengthMeter({ password, id }: PasswordStrengthMeterProps) {
  const strength = evaluatePasswordStrength(password);

  const criteria = [
    {
      key: "len",
      label: strength.checks.minLength ? "Đủ 8 ký tự trở lên" : "Tối thiểu 8 ký tự",
      met: strength.checks.minLength,
    },
    {
      key: "case",
      label: "Chữ hoa & chữ thường",
      met: strength.checks.upper && strength.checks.lower,
    },
    { key: "digit", label: "Ít nhất 1 chữ số", met: strength.checks.digit },
    { key: "symbol", label: "Ký tự đặc biệt (!@#$...)", met: strength.checks.symbol },
  ];

  return (
    <div id={id} className="ce-strength" aria-live="polite">
      <div className="ce-strength-head">
        <span className="ce-strength-title">
          {/* Bông tuyết mọc theo điểm 0..4: càng mạnh càng nhiều nhánh. */}
          <SnowflakeStage stage={strength.score} size={20} />
          Độ mạnh mật khẩu
        </span>
        <span className="ce-strength-label" data-level={strength.score}>
          {strength.label}
        </span>
      </div>

      <div className="ce-strength-bars" aria-hidden="true">
        {[1, 2, 3, 4].map((segment) => (
          <span
            key={segment}
            className="ce-strength-seg"
            data-active={strength.score >= segment ? "true" : "false"}
            data-level={strength.score}
          />
        ))}
      </div>

      <ul className="ce-strength-checks">
        {criteria.map((item) => (
          <li key={item.key} className="ce-strength-check" data-met={item.met ? "true" : "false"}>
            <span className="ce-strength-dot" aria-hidden="true">
              {item.met ? <CheckCircleIcon size={14} /> : <span className="ce-strength-dot-idle" />}
            </span>
            <span>{item.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default PasswordStrengthMeter;
