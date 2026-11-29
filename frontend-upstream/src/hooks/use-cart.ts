import { useSyncExternalStore } from "react";
import { addLine, setQty, type CartLine } from "@/lib/cart";

const KEY = "pawgangs-cart";
const EMPTY: CartLine[] = [];
let cache: CartLine[] | null = null;
const listeners = new Set<() => void>();

function read(): CartLine[] {
  if (cache) return cache;
  try {
    cache = JSON.parse(localStorage.getItem(KEY) ?? "[]") as CartLine[];
  } catch {
    cache = [];
  }
  return cache;
}

function write(lines: CartLine[]) {
  cache = lines;
  localStorage.setItem(KEY, JSON.stringify(lines));
  listeners.forEach((l) => l());
}

export const cartActions = {
  add: (line: CartLine) => write(addLine(read(), line)),
  setQty: (key: string, qty: number) => write(setQty(read(), key, qty)),
  clear: () => write([]),
};

export function useCart(): CartLine[] {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    read,
    () => EMPTY,
  );
}

