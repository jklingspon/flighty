const BASE_FONT_PX = 13;

export const display = $state({ scale: 1 });

function measure(): void {
  const rootFontPx = parseFloat(getComputedStyle(document.documentElement).fontSize);
  display.scale = rootFontPx / BASE_FONT_PX;
}

export function trackDisplayScale(): () => void {
  measure();
  window.addEventListener('resize', measure);
  return () => {
    window.removeEventListener('resize', measure);
  };
}

export function toPixels(chartUnits: number): number {
  return chartUnits * display.scale;
}
