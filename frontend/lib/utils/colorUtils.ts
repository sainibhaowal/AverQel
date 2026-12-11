const CSS_COLOR_NAMES: Record<string, [number, number, number]> = {
  black: [0, 0, 0],
  white: [255, 255, 255],
  red: [255, 0, 0],
  green: [0, 128, 0],
  blue: [0, 0, 255],
  yellow: [255, 255, 0],
  cyan: [0, 255, 255],
  magenta: [255, 0, 255],
  gray: [128, 128, 128],
  grey: [128, 128, 128],
  orange: [255, 165, 0],
  purple: [128, 0, 128],
  pink: [255, 192, 203],
  brown: [165, 42, 42],
  navy: [0, 0, 128],
  teal: [0, 128, 128],
  olive: [128, 128, 0],
  maroon: [128, 0, 0],
  silver: [192, 192, 192],
  lime: [0, 255, 0],
  aqua: [0, 255, 255],
  fuchsia: [255, 0, 255],
};

export function hexToRgb(
  hex: string,
): { r: number; g: number; b: number } | null {
  const normalizedHex = hex.charAt(0) === "#" ? hex.substring(1) : hex;

  if (normalizedHex.length === 3) {
    const r = Number.parseInt(
      normalizedHex.charAt(0) + normalizedHex.charAt(0),
      16,
    );
    const g = Number.parseInt(
      normalizedHex.charAt(1) + normalizedHex.charAt(1),
      16,
    );
    const b = Number.parseInt(
      normalizedHex.charAt(2) + normalizedHex.charAt(2),
      16,
    );
    if ([r, g, b].some(Number.isNaN)) return null;
    return { r, g, b };
  }

  if (normalizedHex.length === 6) {
    const r = Number.parseInt(normalizedHex.substring(0, 2), 16);
    const g = Number.parseInt(normalizedHex.substring(2, 4), 16);
    const b = Number.parseInt(normalizedHex.substring(4, 6), 16);
    if ([r, g, b].some(Number.isNaN)) return null;
    return { r, g, b };
  }

  return null;
}

export function getLuminance(rgb: { r: number; g: number; b: number }): number {
  const { r, g, b } = rgb;

  const sR = r / 255;
  const sG = g / 255;
  const sB = b / 255;

  const R = sR <= 0.03928 ? sR / 12.92 : ((sR + 0.055) / 1.055) ** 2.4;
  const G = sG <= 0.03928 ? sG / 12.92 : ((sG + 0.055) / 1.055) ** 2.4;
  const B = sB <= 0.03928 ? sB / 12.92 : ((sB + 0.055) / 1.055) ** 2.4;

  return 0.2126 * R + 0.7152 * G + 0.0722 * B;
}

export function getContrastColor(luminance: number): string {
  return luminance > 0.5 ? "#000000" : "#ffffff";
}

export function hslToRgb(
  h: number,
  s: number,
  l: number,
): { r: number; g: number; b: number } {
  let r: number;
  let g: number;
  let b: number;

  if (s === 0) {
    r = g = b = l * 255;
  } else {
    const hue2rgb = (p: number, q: number, t: number): number => {
      if (t < 0) t += 1;
      if (t > 1) t -= 1;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    };

    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;

    r = hue2rgb(p, q, h + 1 / 3) * 255;
    g = hue2rgb(p, q, h) * 255;
    b = hue2rgb(p, q, h - 1 / 3) * 255;
  }

  return {
    r: Math.round(r),
    g: Math.round(g),
    b: Math.round(b),
  };
}

export function parseColor(
  color: string,
): { r: number; g: number; b: number } | null {
  const hexResult = hexToRgb(color);
  if (hexResult) return hexResult;

  const normalizedColorName = color.toLowerCase().trim();
  const namedRgb = CSS_COLOR_NAMES[normalizedColorName];
  if (namedRgb) {
    return { r: namedRgb[0], g: namedRgb[1], b: namedRgb[2] };
  }

  const rgbDirectMatch = color.match(
    /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*[\d.]+)?\)/,
  );
  if (rgbDirectMatch) {
    return {
      r: Number.parseInt(rgbDirectMatch[1], 10),
      g: Number.parseInt(rgbDirectMatch[2], 10),
      b: Number.parseInt(rgbDirectMatch[3], 10),
    };
  }

  const hslMatch = color.match(
    /hsla?\((\d+),\s*(\d+)%,\s*(\d+)%(?:,\s*[\d.]+)?\)/,
  );
  if (hslMatch) {
    const h = Number.parseInt(hslMatch[1], 10) / 360;
    const s = Number.parseInt(hslMatch[2], 10) / 100;
    const l = Number.parseInt(hslMatch[3], 10) / 100;
    return hslToRgb(h, s, l);
  }

  if (typeof document !== "undefined") {
    try {
      const tempElement = document.createElement("div");
      tempElement.style.color = color;
      document.body.appendChild(tempElement);
      const computedColor = window.getComputedStyle(tempElement).color;
      document.body.removeChild(tempElement);

      const rgbMatch = computedColor.match(
        /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*[\d.]+)?\)/,
      );
      if (rgbMatch) {
        return {
          r: Number.parseInt(rgbMatch[1], 10),
          g: Number.parseInt(rgbMatch[2], 10),
          b: Number.parseInt(rgbMatch[3], 10),
        };
      }
    } catch {
      // Ignore DOM color resolution failures
    }
  }

  return null;
}
