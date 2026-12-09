const fontLinks = /<link rel="preconnect" href="https:\/\/fonts\.googleapis\.com">\n<link rel="stylesheet" href="https:\/\/fonts\.googleapis\.com[^"]*">\n/;
const bodyStart = '<body>\n<header class="wrap">';
const styleEnd = "</style>\n</head>";

const backLink = '<nav class="wrap back"><a href="../">&larr; Inkfield</a></nav>\n<header class="wrap">';
const backStyle = ".back{padding-top:16px;font-size:14px}.back a{color:var(--pri)}\n</style>\n</head>";

// Turns the app's evals page into the landing's copy: own fonts instead of Google's, a way back to the landing.
export function evalsCopy(source: string): string {
  for (const [name, found] of [["font links", fontLinks.test(source)], ["body start", source.includes(bodyStart)], ["style end", source.includes(styleEnd)]] as const) {
    if (!found) throw new Error(`landing: docs/evals/index.html has changed shape, ${name} not found; update src/evals-copy.ts`);
  }
  return source
    .replace(fontLinks, '<link rel="stylesheet" href="../src/fonts.css">\n')
    .replace(bodyStart, `<body>\n${backLink}`)
    .replace(styleEnd, backStyle);
}
