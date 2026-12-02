/* Đặt giao diện sáng/tối trước khi trình duyệt vẽ (tránh chớp). Là file tĩnh, không phải script
   inline, để CSP chỉ cần script-src 'self' và không phải cập nhật mã băm mỗi khi sửa. */
(function () {
  try {
    // Mặc định luôn là giao diện tối, không theo hệ điều hành. Chỉ đổi khi người dùng tự bấm
    // nút chuyển (đã lưu "light" trong localStorage).
    var raw = localStorage.getItem("ce.theme");
    var t = raw === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
  } catch (_) {}
})();
