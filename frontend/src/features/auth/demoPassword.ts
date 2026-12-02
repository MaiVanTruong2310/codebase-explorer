/**
 * Băm mật khẩu của kho demo (authStore, lưu ở localStorage) để trình duyệt không giữ mật khẩu
 * dạng rõ.
 *
 * Dùng PBKDF2-SHA256 của WebCrypto (có sẵn trong trình duyệt, không thêm thư viện), salt
 * ngẫu nhiên 16 byte cho từng mật khẩu. Định dạng lưu:
 * `pbkdf2-sha256$<số vòng>$<salt base64>$<hash base64>`.
 *
 * Giới hạn: đây chỉ là kho mô phỏng trên trình duyệt. Ai đọc được localStorage vẫn có thể
 * dò mật khẩu yếu bằng cách thử nhiều lần; băm chỉ để mật khẩu không nằm sẵn dạng rõ. Mật khẩu
 * tài khoản thật chỉ nằm ở backend (argon2id). WebCrypto cần ngữ cảnh an toàn (HTTPS hoặc
 * localhost).
 */

const SCHEME = "pbkdf2-sha256";
const ITERATIONS = 210_000;
const SALT_BYTES = 16;
const HASH_BITS = 256;

function toBase64(bytes: Uint8Array): string {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s);
}

function fromBase64(text: string): Uint8Array<ArrayBuffer> | null {
  try {
    const raw = atob(text);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
    return out;
  } catch {
    return null;
  }
}

async function derive(
  password: string,
  salt: Uint8Array<ArrayBuffer>,
  iterations: number,
): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations },
    key,
    HASH_BITS,
  );
  return new Uint8Array(bits);
}

/** Bản băm để lưu thay cho mật khẩu. */
export async function hashDemoPassword(password: string): Promise<string> {
  const salt = crypto.getRandomValues(new Uint8Array(SALT_BYTES));
  const hash = await derive(password, salt, ITERATIONS);
  return `${SCHEME}$${ITERATIONS}$${toBase64(salt)}$${toBase64(hash)}`;
}

/** Mật khẩu khớp bản băm không. Bản băm rỗng hoặc sai định dạng: luôn false. */
export async function verifyDemoPassword(password: string, stored: string): Promise<boolean> {
  const [scheme, iter, saltText, hashText] = stored.split("$");
  const iterations = Number(iter);
  if (scheme !== SCHEME || !Number.isInteger(iterations) || iterations < 1) return false;
  const salt = fromBase64(saltText ?? "");
  const expected = fromBase64(hashText ?? "");
  if (!salt || !expected) return false;
  const actual = await derive(password, salt, iterations);
  if (actual.length !== expected.length) return false;
  // So hết mọi byte, không dừng sớm ở byte khác đầu tiên.
  let diff = 0;
  for (let i = 0; i < actual.length; i += 1) diff |= actual[i] ^ expected[i];
  return diff === 0;
}
