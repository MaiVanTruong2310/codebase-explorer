/* Đặt giao diện sáng/tối trước khi trình duyệt vẽ (tránh chớp). Là file tĩnh, không phải script
   inline, để CSP chỉ cần script-src 'self' và không phải cập nhật mã băm mỗi khi sửa. */
(function () {
  try {
    // Chưa chọn thì theo hệ điều hành; không xác định được thì dùng giao diện tối.
    var raw = localStorage.getItem("ce.theme");
    var t =
      raw === "light" || raw === "dark"
        ? raw
        : window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
          ? "light"
          : "dark";
    document.documentElement.setAttribute("data-theme", t);
  } catch (_) {}
})();
