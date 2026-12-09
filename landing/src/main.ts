import "./style.css";
import { mountReplay } from "./replay/index.ts";

const root = document.getElementById("replay-root");
if (root) mountReplay(root);
