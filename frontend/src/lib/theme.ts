export const THEME_KEY = "theme";

// Runs before first paint (see layout.tsx): saved choice, else the system setting.
// Storage is read in its own try/catch so blocked site data still falls back to the system setting.
// The click listener serves the toggle until the page has loaded its code (the toggle marks itself data-ready then);
// it flags the event so a click React replays after loading does not toggle twice.
export const themeInitScript = `(function(){var t=null;try{t=localStorage.getItem("${THEME_KEY}")}catch(e){}if(t!=="light"&&t!=="dark"){try{t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){t="light"}}document.documentElement.classList.toggle("dark",t==="dark");document.addEventListener("click",function(e){var b=e.target&&e.target.closest&&e.target.closest("[data-theme-toggle]");if(!b||b.hasAttribute("data-ready"))return;e.themeDone=1;var d=document.documentElement.classList.toggle("dark");try{localStorage.setItem("${THEME_KEY}",d?"dark":"light")}catch(x){}},true)})()`;
