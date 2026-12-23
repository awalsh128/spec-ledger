export type Line = { sku: string; count: number };

/** The number of items in a cart. */
export function countItems(lines: Line[]): number {
  return lines.reduce((sum, line) => sum + line.count, 0);
}
