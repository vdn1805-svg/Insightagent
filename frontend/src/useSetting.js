import { useEffect, useState } from "react";

/** Like useState, but the browser remembers the value. */
export function useSetting(name, initial) {
  const key = `insightagent-${name}`;
  const [value, setValue] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(key)) ?? initial;
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Some browsers block this in private windows. Then it is not remembered.
    }
  }, [key, value]);
  return [value, setValue];
}
