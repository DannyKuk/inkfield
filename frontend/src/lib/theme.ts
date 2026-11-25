export const THEME_KEY = "theme";

// Runs before first paint (see layout.tsx): saved choice, else the system setting.
export const themeInitScript = `try{var t=localStorage.getItem("${THEME_KEY}");if(t!=="light"&&t!=="dark"){t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}document.documentElement.classList.toggle("dark",t==="dark")}catch(e){}`;
