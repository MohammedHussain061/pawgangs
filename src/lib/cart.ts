import { getCollar } from "@/lib/catalog";

export type CartLine = { slug: string; size: string; qty: number };

export const MAX_QTY = 9;

export function lineKey(l: Pick<CartLine, "slug" | "size">) {
  return `${l.slug}:${l.size}`;
}

export function addLine(lines: CartLine[], add: CartLine): CartLine[] {
  const key = lineKey(add);
  const found = lines.find((l) => lineKey(l) === key);
  if (!found) return [...lines, { ...add, qty: Math.min(MAX_QTY, Math.max(1, add.qty)) }];
  return lines.map((l) => (lineKey(l) === key ? { ...l, qty: Math.min(MAX_QTY, l.qty + add.qty) } : l));
}

export function setQty(lines: CartLine[], key: string, qty: number): CartLine[] {
  if (qty <= 0) return lines.filter((l) => lineKey(l) !== key);
  return lines.map((l) => (lineKey(l) === key ? { ...l, qty: Math.min(MAX_QTY, qty) } : l));
}

export function cartTotals(lines: CartLine[]) {
  const subtotal = lines.reduce((sum, l) => sum + (getCollar(l.slug)?.price ?? 0) * l.qty, 0);
  const count = lines.reduce((n, l) => n + l.qty, 0);
  return { subtotal, shipping: 0, total: subtotal, count };
}
