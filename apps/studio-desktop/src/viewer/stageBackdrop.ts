// Neutral cyclorama sampled from the reference stage. The viewport and PNG
// capture share stops so a saved frame includes the same horizon.
const light = [[0, '#c0c0c0'], [0.4, '#d9d9d9'], [0.83, '#eeeeee'], [0.88, '#cbcccc'], [0.93, '#b0b2b1'], [1, '#a9aaa9']] as const;
const dark = [[0, '#13161f'], [0.58, '#1d222e'], [1, '#10131a']] as const;

export function studioBackdrop(lightMode: boolean) {
  const stops = lightMode ? light : dark;
  return 'linear-gradient(180deg, ' + stops.map(([at, color]) => color + ' ' + Math.round(at * 100) + '%').join(', ') + ')';
}

export function captureBackdrop(ctx: CanvasRenderingContext2D, background: string, height: number) {
  for (const lightMode of [true, false]) {
    if (background !== studioBackdrop(lightMode)) {
      continue;
    }
    const gradient = ctx.createLinearGradient(0, 0, 0, height);
    for (const [at, color] of lightMode ? light : dark) {
      gradient.addColorStop(at, color);
    }
    return gradient;
  }
  return background;
}
