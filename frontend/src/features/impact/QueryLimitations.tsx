/**
 * Giới hạn chung của Impact và Trace. Hai API này (khác tests-for, dead-code, scan-changes)
 * không trả `limitations`, nên giao diện tự ghi các giới hạn đã biết của đồ thị, lấy theo
 * CLAUDE.md và các plan ngôn ngữ (`docs/design/*-plan.md`). Chỉ nêu điều đồ thị không thấy,
 * không chấm điểm rủi ro.
 */
const COMMON_LIMITATIONS = [
  "Chỉ đi theo cạnh gọi (CALLS, USES_FIXTURE, MCP_CALLS, DISPATCHES) và OVERRIDES khi bật “Qua ghi đè”. Hàm truyền như giá trị (REFERENCES), import và kế thừa không được tính.",
  "Lời gọi động (getattr, reflection, gọi qua biến hoặc callback) không thành cạnh gọi.",
  "Lời gọi mơ hồ có hơn 5 ứng viên không thành cạnh; chúng nằm ở mục lời gọi mơ hồ.",
  "Không nối lời gọi giữa các họ ngôn ngữ khác nhau (ví dụ Python gọi Java, frontend TS gọi API Go qua HTTP).",
  "Framework gọi hàm theo tên (route, task, MCP tool, đăng ký DI của C#) không có cạnh; xem số điểm vào.",
  "Cạnh tin cậy vừa và thấp là đoán theo tên, có thể sai.",
];

export function QueryLimitations({ extra = [] }: { extra?: string[] }) {
  return (
    <details className="callout callout-info core-limitations">
      <summary>
        <strong>Giới hạn của kết quả</strong>
      </summary>
      <ul className="core-limitations-list">
        {[...COMMON_LIMITATIONS, ...extra].map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </details>
  );
}
