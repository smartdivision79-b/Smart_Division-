import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./theme.css";
import "./scene.css";
import { BackgroundScene } from "./BackgroundScene";
import { initMotion } from "./motion";
import App from "./App";

initMotion();

// Decorative background lives in its own root, fully separate from <App />.
const sceneHost = document.createElement("div");
sceneHost.id = "sd-scene-root";
document.body.prepend(sceneHost);
createRoot(sceneHost).render(<BackgroundScene />);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
