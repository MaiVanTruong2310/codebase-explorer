import { useExplorer } from "../../state/explorer";

/**
 * Công tắc dùng chung cho Impact, Tests-for và Trace: có đi qua cạnh OVERRIDES hay không
 * (tham số `follow_overrides` của backend, mặc định bật). Bật thì sửa method cài đặt cũng thấy
 * nơi gọi qua interface hoặc lớp cha; tắt thì chỉ còn nơi gọi trực tiếp.
 */
export function FollowOverridesToggle() {
  const followOverrides = useExplorer((s) => s.followOverrides);
  const setImpact = useExplorer((s) => s.setImpact);
  return (
    <label
      className="check"
      title="Đi qua cạnh OVERRIDES (Java, TS, C#, Go): sửa method cài đặt thì tính cả nơi gọi method đó qua interface hoặc lớp cha. Tắt để chỉ xem nơi gọi trực tiếp."
    >
      <input
        type="checkbox"
        checked={followOverrides}
        onChange={(e) => setImpact({ followOverrides: e.target.checked })}
      />
      Qua ghi đè
    </label>
  );
}
