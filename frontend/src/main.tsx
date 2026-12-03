import React from "react";
import ReactDOM from "react-dom/client";
import App from "./app/App";
import "./styles/tokens.css";
import "./styles/themes.css";
import "./styles/themes-extra.css";
import "./styles/app.css";
import "./styles/site.css";
import "./styles/scrollbars.css";
import "./styles/loader.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
