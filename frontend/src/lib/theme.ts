export const THEME_KEY = "theme";

// Runs before first paint (see layout.tsx): saved choice, else the system setting.
// Storage is read in its own try/catch so blocked site data still falls back to the system setting.
export const themeInitScript = `(function(){var t=null;try{t=localStorage.getItem("${THEME_KEY}")}catch(e){}if(t!=="light"&&t!=="dark"){try{t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){t="light"}}document.documentElement.classList.toggle("dark",t==="dark")})()`;
