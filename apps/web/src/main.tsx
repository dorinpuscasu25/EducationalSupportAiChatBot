import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";

import { Core } from "./core";
import { registerServiceWorker } from "@utils/push";

registerServiceWorker();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Core />
  </StrictMode>,
);
