import { afterEach, describe, expect, it } from 'vitest';
import { display, toPixels, trackDisplayScale } from './display.svelte';

function setRootFontSize(pixels: number): void {
  document.documentElement.style.fontSize = `${pixels}px`;
}

describe('display scale', () => {
  let stopTracking: () => void = () => undefined;

  afterEach(() => {
    stopTracking();
    document.documentElement.style.fontSize = '';
  });

  it('is one at the base font size', () => {
    setRootFontSize(13);
    stopTracking = trackDisplayScale();
    expect(display.scale).toBe(1);
    expect(toPixels(190)).toBe(190);
  });

  it('grows chart units with the root font size', () => {
    setRootFontSize(19.5);
    stopTracking = trackDisplayScale();
    expect(toPixels(190)).toBe(285);
  });

  it('measures again when the window is resized, until stopped', () => {
    setRootFontSize(13);
    stopTracking = trackDisplayScale();
    setRootFontSize(26);
    window.dispatchEvent(new Event('resize'));
    expect(display.scale).toBe(2);
    stopTracking();
    setRootFontSize(13);
    window.dispatchEvent(new Event('resize'));
    expect(display.scale).toBe(2);
  });
});
