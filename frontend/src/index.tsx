import React from "react";
import ReactDOM from "react-dom/client";
import "@/index.css";
import App from "@/App";
import "@/styles/clarity.css";
import { BUILD_RUNTIME_MODE } from "@/config/app";

document.documentElement.dataset.teavpnRuntime = BUILD_RUNTIME_MODE;

const root = ReactDOM.createRoot(document.getElementById("root") as HTMLElement);
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
