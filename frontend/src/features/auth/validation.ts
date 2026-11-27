/** Kết quả kiểm tra từng tiêu chí độ mạnh mật khẩu. */
export interface PasswordChecks {
  minLength: boolean;
  upper: boolean;
  lower: boolean;
  digit: boolean;
  symbol: boolean;
}

/** Điểm và nhãn độ mạnh mật khẩu (0..4). */
export interface PasswordStrength {
  score: 0 | 1 | 2 | 3 | 4;
  label: string;
  checks: PasswordChecks;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const OTP_PATTERN = /^\d{6}$/;

/** Kiểm tra định dạng email công việc phía client. */
export function validateEmail(email: string): string | null {
  const trimmed = email.trim();
  if (!trimmed) {
    return "Vui lòng nhập email.";
  }
  if (trimmed.includes("..") || !EMAIL_PATTERN.test(trimmed)) {
    return "Email không đúng định dạng (ví dụ: ten@congty.vn).";
  }
  const [local, domain] = trimmed.split("@");
  if (
    !local ||
    !domain ||
    local.startsWith(".") ||
    local.endsWith(".") ||
    domain.startsWith(".") ||
    domain.endsWith(".")
  ) {
    return "Email không đúng định dạng (ví dụ: ten@congty.vn).";
  }
  return null;
}

/** Đánh giá độ mạnh mật khẩu theo 5 tiêu chí kỹ thuật (trả về điểm 0..4). */
export function evaluatePasswordStrength(password: string): PasswordStrength {
  const checks: PasswordChecks = {
    minLength: password.length >= 8,
    upper: /[A-Z]/.test(password),
    lower: /[a-z]/.test(password),
    digit: /\d/.test(password),
    symbol: /[^A-Za-z0-9\s]/.test(password),
  };

  if (password.length === 0) {
    return { score: 0, label: "Chưa nhập", checks };
  }

  const passed = [
    checks.minLength,
    checks.upper,
    checks.lower,
    checks.digit,
    checks.symbol,
  ].filter(Boolean).length;

  if (!checks.minLength) {
    const capped: 1 | 2 = passed >= 3 ? 2 : 1;
    return {
      score: capped,
      label: capped === 2 ? "Trung bình" : "Yếu",
      checks,
    };
  }

  if (passed <= 2) {
    return { score: 1, label: "Yếu", checks };
  }
  if (passed === 3) {
    return { score: 2, label: "Trung bình", checks };
  }
  if (passed === 4) {
    return { score: 3, label: "Khá", checks };
  }
  return { score: 4, label: "Mạnh", checks };
}

/** Kiểm tra mật khẩu đạt chuẩn tạo tài khoản / đổi mật khẩu. */
export function validatePassword(password: string): string | null {
  if (!password) {
    return "Vui lòng nhập mật khẩu.";
  }
  const { checks } = evaluatePasswordStrength(password);
  if (!checks.minLength) {
    return "Mật khẩu cần tối thiểu 8 ký tự.";
  }
  if (!checks.upper || !checks.lower || !checks.digit || !checks.symbol) {
    return "Mật khẩu cần có chữ hoa, chữ thường, chữ số và ký tự đặc biệt.";
  }
  return null;
}

/** Kiểm tra mật khẩu xác nhận trùng khớp. */
export function validateConfirmPassword(password: string, confirm: string): string | null {
  if (!confirm) {
    return "Vui lòng xác nhận mật khẩu.";
  }
  if (confirm !== password) {
    return "Mật khẩu xác nhận không khớp.";
  }
  return null;
}

/** Kiểm tra trường văn bản bắt buộc không rỗng và đạt độ dài tối thiểu. */
export function validateRequiredText(value: string, label: string, minLen = 2): string | null {
  const trimmed = value.trim();
  if (!trimmed) {
    return `Vui lòng nhập ${label}.`;
  }
  if (trimmed.length < minLen) {
    return `${label} cần tối thiểu ${minLen} ký tự.`;
  }
  return null;
}

/** Chuyển tên công ty/workspace tiếng Việt thành slug định danh tenant hợp lệ. */
export function slugifyTenant(companyName: string): string {
  return companyName
    .trim()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[đĐ]/g, "d")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48)
    .replace(/-+$/g, "");
}

/** Kiểm tra mã OTP xác thực 6 chữ số. */
export function validateOtp(code: string): string | null {
  const trimmed = code.trim();
  if (!trimmed) {
    return "Vui lòng nhập mã xác thực 6 chữ số.";
  }
  if (!OTP_PATTERN.test(trimmed)) {
    return "Mã OTP phải gồm đúng 6 chữ số.";
  }
  return null;
}
