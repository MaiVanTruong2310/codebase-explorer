/* Đặt giao diện trước khi trình duyệt vẽ (tránh chớp). Là file tĩnh, không phải script
   inline, để CSP chỉ cần script-src 'self' và không phải cập nhật mã băm mỗi khi sửa.
   Bảng giao diện này phải khớp features/auth/themes.ts. */
(function () {
  try {
    var themes = {
      dark: ["dark", null],
      light: ["light", null],
      dracula: ["dark", "dracula"],
      nord: ["dark", "nord"],
      solarized: ["light", "solarized"],
      tokyo: ["dark", "tokyo"],
      onedark: ["dark", "onedark"],
      gruvbox: ["dark", "gruvbox"],
      catppuccin: ["dark", "catppuccin"],
      rosepine: ["dark", "rosepine"],
      github: ["light", "github"],
      contrast: ["dark", "contrast"],
    };
    // Mặc định luôn là giao diện tối, không theo hệ điều hành. Chỉ đổi khi người dùng tự chọn
    // (đã lưu trong localStorage); "system" là một lựa chọn rõ ràng nên mới theo hệ điều hành.
    var raw = localStorage.getItem("ce.theme");
    var pick = themes.hasOwnProperty(raw) ? themes[raw] : ["dark", null];
    if (raw === "system") {
      var light = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
      pick = [light ? "light" : "dark", null];
    }
    var root = document.documentElement;
    root.setAttribute("data-theme", pick[0]);
    if (pick[1]) root.setAttribute("data-palette", pick[1]);
  } catch (_) {}
})();
