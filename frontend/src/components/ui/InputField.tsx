import { useId, useState } from "react";
import type {
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from "react";
import { EyeIcon, EyeOffIcon } from "./Icons";

export interface InputFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "size"> {
  label: string;
  error?: string | null;
  hint?: string;
  leftIcon?: ReactNode;
  rightSlot?: ReactNode;
  showPasswordToggle?: boolean;
  containerClassName?: string;
}

/** Trường nhập liệu có label, gợi ý, thông báo lỗi truy cập (aria-invalid/role=alert) và nút ẩn/hiện mật khẩu. */
export function InputField({
  label,
  error,
  hint,
  leftIcon,
  rightSlot,
  showPasswordToggle,
  containerClassName = "",
  className = "",
  id,
  type = "text",
  required,
  ...rest
}: InputFieldProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const errorId = error ? `${inputId}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  const isPassword = type === "password";
  const allowToggle = isPassword && showPasswordToggle !== false;
  const [revealed, setRevealed] = useState(false);
  const effectiveType = allowToggle && revealed ? "text" : type;

  const inputClasses = [
    "ce-input",
    leftIcon ? "ce-input--has-left" : "",
    allowToggle || rightSlot ? "ce-input--has-right" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={`ce-field ${containerClassName}`.trim()}>
      <label htmlFor={inputId} className="ce-label">
        <span>{label}</span>
        {required ? (
          <span className="ce-required" aria-hidden="true">
            *
          </span>
        ) : null}
      </label>

      <div className="ce-input-wrap">
        {leftIcon ? <span className="ce-input-icon">{leftIcon}</span> : null}
        <input
          id={inputId}
          type={effectiveType}
          required={required}
          className={inputClasses}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          {...rest}
        />
        {allowToggle ? (
          <button
            type="button"
            className="ce-input-toggle"
            aria-label={revealed ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
            aria-pressed={revealed}
            onClick={() => setRevealed((prev) => !prev)}
          >
            {revealed ? <EyeOffIcon size={16} /> : <EyeIcon size={16} />}
          </button>
        ) : (
          rightSlot
        )}
      </div>

      {hint ? (
        <p id={hintId} className="ce-field-hint">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="ce-field-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export interface TextareaFieldProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label: string;
  error?: string | null;
  hint?: string;
  containerClassName?: string;
}

/** Trường nhập văn bản nhiều dòng kèm label và thông báo lỗi. */
export function TextareaField({
  label,
  error,
  hint,
  containerClassName = "",
  className = "",
  id,
  required,
  ...rest
}: TextareaFieldProps) {
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const hintId = hint ? `${fieldId}-hint` : undefined;
  const errorId = error ? `${fieldId}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={`ce-field ${containerClassName}`.trim()}>
      <label htmlFor={fieldId} className="ce-label">
        <span>{label}</span>
        {required ? (
          <span className="ce-required" aria-hidden="true">
            *
          </span>
        ) : null}
      </label>

      <textarea
        id={fieldId}
        required={required}
        className={`ce-textarea ${className}`.trim()}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...rest}
      />

      {hint ? (
        <p id={hintId} className="ce-field-hint">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="ce-field-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  options: SelectOption[];
  error?: string | null;
  hint?: string;
  containerClassName?: string;
}

/** Trường chọn danh sách thả xuống đồng bộ style InputField. */
export function SelectField({
  label,
  options,
  error,
  hint,
  containerClassName = "",
  className = "",
  id,
  required,
  ...rest
}: SelectFieldProps) {
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const hintId = hint ? `${fieldId}-hint` : undefined;
  const errorId = error ? `${fieldId}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={`ce-field ${containerClassName}`.trim()}>
      <label htmlFor={fieldId} className="ce-label">
        <span>{label}</span>
        {required ? (
          <span className="ce-required" aria-hidden="true">
            *
          </span>
        ) : null}
      </label>

      <select
        id={fieldId}
        required={required}
        className={`ce-select ${className}`.trim()}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...rest}
      >
        {options.map((opt) => (
          <option key={opt.value} value={opt.value} disabled={opt.disabled}>
            {opt.label}
          </option>
        ))}
      </select>

      {hint ? (
        <p id={hintId} className="ce-field-hint">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="ce-field-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
